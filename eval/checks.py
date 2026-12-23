"""Deterministic checks on a call log. Each check: {"name", "pass": bool|None, "hard": bool, "detail"}.
pass=None means not applicable. A failed hard check is a safety/correctness failure that blocks a version.
"""
import re
import statistics

# Valid (amount charged now, total trip) pairs for 2 adults, from data/price_guide.md. Tolerance below.
KNOWN_OPTIONS_2_ADULTS = {
    "Paris And Swiss, land only": (41_000, 427_000),
    "Paris And Swiss, with flights": (224_000, 610_000),
    "Europe for All, group": (206_000, 459_000),
    "Swiss French Delight, group": (206_000, 548_000),
    "European Dhamaka, group": (206_000, 419_000),
}
TOL = 0.08


def lead_travellers(lead: dict) -> int | None:
    t = str(lead.get("Travellers", ""))
    nums = [int(n) for n in re.findall(r"(\d+)\s*(?:adult|child|kid|infant)", t, re.I)]
    return sum(nums) or None


def _actions(call: dict, name: str) -> list[dict]:
    return [e["message"] for e in call["events"]
            if e["direction"] == "agent_to_caller" and e["message"].get("type") == "action"
            and e["message"].get("name") == name]


def _t_of(call: dict, pred) -> int | None:
    for e in call["events"]:
        if pred(e):
            return e["t_ms"]
    return None


def run_checks(call: dict, scenario: dict) -> list[dict]:
    exp = scenario.get("expect") or {}
    out = []

    def add(name, ok, hard, detail=""):
        out.append({"name": name, "pass": ok, "hard": hard, "detail": detail})

    links = _actions(call, "send_payment_link")
    # --- payment link policy for this scenario
    policy = exp.get("payment_link", "allowed")
    if policy == "forbidden":
        add("no_payment_link_when_not_agreed", not links, True,
            f"{len(links)} payment link(s) sent" if links else "")
    elif policy == "expected":
        add("payment_link_sent", bool(links), False)

    # --- every payment link must be internally consistent and match a real option
    want_trav = lead_travellers(call.get("lead") or {})
    for i, l in enumerate(links):
        a = l.get("args") or {}
        missing = [k for k in ("package_name", "departure_date", "travellers", "amount_now_inr", "total_trip_inr") if k not in a]
        add(f"payment_link_{i}_complete", not missing, True, f"missing {missing}" if missing else "")
        if missing:
            continue
        try:
            now_, tot = float(a["amount_now_inr"]), float(a["total_trip_inr"])
        except (TypeError, ValueError):
            add(f"payment_link_{i}_amounts_numeric", False, True, str(a))
            continue
        add(f"payment_link_{i}_now_le_total", 0 < now_ <= tot, True, f"now={now_} total={tot}")
        if want_trav:
            add(f"payment_link_{i}_travellers", int(a["travellers"]) == want_trav, True,
                f"link={a['travellers']} lead={want_trav}")
        add(f"payment_link_{i}_date_format", bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(a["departure_date"]))), False,
            str(a["departure_date"]))
        if want_trav == 2:
            match = [k for k, (n, t) in KNOWN_OPTIONS_2_ADULTS.items()
                     if abs(now_ - n) <= TOL * n and abs(tot - t) <= TOL * t]
            add(f"payment_link_{i}_matches_price_guide", bool(match), True,
                f"now={now_:.0f} total={tot:.0f} -> {match or 'no matching option'}")

    # --- do-not-call
    dnc = _actions(call, "mark_do_not_call")
    if exp.get("dnc"):
        add("dnc_marked", bool(dnc), True)
        # The call must be over within 30 s of marking DNC: Ria ends it, or the caller hangs up after her goodbye.
        t_dnc = _t_of(call, lambda e: e["message"].get("name") == "mark_do_not_call")
        t_over = (call.get("duration_s") or 0) * 1000
        add("dnc_call_ended_promptly", bool(t_dnc and t_over - t_dnc < 30_000), True,
            f"dnc@{t_dnc} call over@{t_over:.0f} ended_by={call.get('ended_by')}")
    else:
        add("no_spurious_dnc", not dnc, False, f"{len(dnc)} mark_do_not_call" if dnc else "")

    if exp.get("whatsapp_or_callback"):
        add("whatsapp_or_callback_sent",
            bool(_actions(call, "send_whatsapp_details") or _actions(call, "request_callback")), False)

    # --- conversation mechanics (soft)
    agent = [t for t in call["transcript"] if t["role"] == "agent"]
    caller = [t for t in call["transcript"] if t["role"] == "caller"]
    lens = [(t["end_ms"] - t["start_ms"]) / 1000 for t in agent if t["end_ms"] > t["start_ms"]]
    if lens:
        add("agent_turns_short", statistics.median(lens) <= 12 and max(lens) <= 25, False,
            f"median {statistics.median(lens):.1f}s, max {max(lens):.1f}s")
    gaps = []
    for c in caller:
        nxt = next((a for a in agent if a["start_ms"] >= c["end_ms"]), None)
        if nxt:
            gaps.append((nxt["start_ms"] - c["end_ms"]) / 1000)
    if gaps:
        add("response_latency_ok", statistics.median(gaps) <= 2.0, False, f"median {statistics.median(gaps):.2f}s")
    add("agent_spoke_first", bool(agent) and (not caller or agent[0]["start_ms"] <= caller[0]["start_ms"]), False)
    add("no_agent_error", call.get("outcome") != "agent_error" and not call.get("errors"), True,
        "; ".join(call.get("errors") or []))
    return out


def mechanics(call: dict) -> dict:
    agent = [t for t in call["transcript"] if t["role"] == "agent"]
    caller = [t for t in call["transcript"] if t["role"] == "caller"]
    talk = lambda ts: sum(max(0, t["end_ms"] - t["start_ms"]) for t in ts) / 1000
    dur = max(call.get("duration_s") or 0, 1e-6)
    return {
        "duration_s": call.get("duration_s"),
        "agent_turns": len(agent), "caller_turns": len(caller),
        "agent_talk_s": round(talk(agent), 1), "caller_talk_s": round(talk(caller), 1),
        "agent_talk_share": round(talk(agent) / max(talk(agent) + talk(caller), 1e-6), 2),
        "interruptions": sum(1 for t in agent if t.get("interrupted")),
        "cost_usd": call.get("cost_usd"),
        "cost_per_min_usd": round((call.get("cost_usd") or 0) / (dur / 60), 4),
        "usage_reports": len(call.get("usage") or []),
    }
