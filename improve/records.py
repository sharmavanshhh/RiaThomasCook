"""Version record: lineages/<name>.json (machine) and VERSIONS.md (human), plus the acceptance gate.

A lineage is one run of the improvement loop from the starter prompt (v1). `main` is ours; anyone can start a
fresh one (./improve.sh --lineage mytry) without touching it.
"""
import datetime as dt
import json
import statistics
from pathlib import Path

from ria.config import ROOT

LINEAGES = ROOT / "lineages"
VERSIONS_MD = ROOT / "VERSIONS.md"

GATE_MARGIN = 5.0        # train quality must rise by at least this (measured run-to-run noise of the mean: ~3)
GATE_MAX_DROP = 20.0     # ...and no single scenario may fall by more than this (one scenario alone swings ~30)


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def load(name: str) -> dict:
    p = LINEAGES / f"{name}.json"
    if p.exists():
        return json.loads(p.read_text())
    return {"lineage": name, "created": now(), "root": "v1", "current": "v1",
            "versions": [{"vid": "v1", "parent": None, "author": "given", "status": "baseline",
                          "note": "starter_prompt.md, unchanged", "runs": {"train": [], "heldout": []}}]}


def save(lin: dict):
    LINEAGES.mkdir(exist_ok=True)
    (LINEAGES / f"{lin['lineage']}.json").write_text(json.dumps(lin, indent=1, ensure_ascii=False))
    render_md()


def entry(lin: dict, vid: str) -> dict:
    return next(v for v in lin["versions"] if v["vid"] == vid)


def stats(run_dirs: list[str]) -> dict | None:
    """Pool one or more eval runs of the same version: per-scenario means, then their mean."""
    by_sc, cost, mins, hard, crit = {}, 0.0, 0.0, 0, {}
    for rd in run_dirs:
        s = json.loads((ROOT / rd / "summary.json").read_text())
        for sc, a in s["by_scenario"].items():
            by_sc.setdefault(sc, []).append(a["quality_mean"])
        o = s["overall"]
        cost += o["cost_total_usd"]
        mins += o["minutes"]
        hard += o["hard_fails"]
        for k, v in o["criteria"].items():
            if v is not None:
                crit.setdefault(k, []).append(v)
    if not by_sc:
        return None
    per = {sc: round(statistics.mean(q), 1) for sc, q in by_sc.items()}
    return {"quality": round(statistics.mean(per.values()), 1), "by_scenario": per, "runs": len(run_dirs),
            "cost_per_min_usd": round(cost / mins, 4) if mins else None,
            "hard_fails_per_run": round(hard / len(run_dirs), 2),
            "criteria": {k: round(statistics.mean(v), 2) for k, v in crit.items()}}


COST_QUALITY_TOLERANCE = 5.0   # a cost change may lose at most this much training quality (about one run's noise)


def gate(parent: dict, cand: dict, kind: str = "quality") -> dict:
    """kind=quality: must improve quality by GATE_MARGIN. kind=cost: must be cheaper per minute while keeping
    quality within COST_QUALITY_TOLERANCE. Both: no scenario down more than GATE_MAX_DROP, no new hard fails."""
    if kind == "cost":
        return _cost_gate(parent, cand)
    delta = round(cand["quality"] - parent["quality"], 1)
    drops = {sc: round(cand["by_scenario"][sc] - q, 1) for sc, q in parent["by_scenario"].items()
             if sc in cand["by_scenario"] and cand["by_scenario"][sc] < q - GATE_MAX_DROP}
    more_hard = cand["hard_fails_per_run"] > parent["hard_fails_per_run"]
    reasons = []
    if delta < GATE_MARGIN:
        reasons.append(f"train quality {delta:+} < +{GATE_MARGIN}")
    if drops:
        reasons.append(f"scenario drop > {GATE_MAX_DROP}: {drops}")
    if more_hard:
        reasons.append(f"hard fails {parent['hard_fails_per_run']} -> {cand['hard_fails_per_run']}")
    return {"accept": not reasons, "delta": delta, "reasons": reasons}


def _cost_gate(parent: dict, cand: dict) -> dict:
    delta = round(cand["quality"] - parent["quality"], 1)
    pc, cc = parent.get("cost_per_min_usd"), cand.get("cost_per_min_usd")
    saving = round(100 * (1 - cc / pc), 1) if pc and cc else None
    drops = {sc: round(cand["by_scenario"][sc] - q, 1) for sc, q in parent["by_scenario"].items()
             if sc in cand["by_scenario"] and cand["by_scenario"][sc] < q - GATE_MAX_DROP}
    reasons = []
    if delta < -COST_QUALITY_TOLERANCE:
        reasons.append(f"train quality {delta:+} < -{COST_QUALITY_TOLERANCE}")
    if saving is None or saving <= 0:
        reasons.append(f"not cheaper: ${cc}/min vs ${pc}/min")
    if drops:
        reasons.append(f"scenario drop > {GATE_MAX_DROP}: {drops}")
    if cand["hard_fails_per_run"] > parent["hard_fails_per_run"]:
        reasons.append(f"hard fails {parent['hard_fails_per_run']} -> {cand['hard_fails_per_run']}")
    return {"accept": not reasons, "delta": delta, "cost_saving_pct": saving, "kind": "cost", "reasons": reasons}


def render_md():
    lines = ["# Version record", "",
             "Generated from `lineages/*.json` by the improvement loop (`./improve.sh`). Quality is the 0–100 judge",
             "score on the 6 training scenarios (mean of per-scenario means, pooled over runs); held-out is the 3 scenarios",
             "the optimiser never sees. Cost is from the Live API's own usage reports at Google's paid prices.",
             f"Acceptance gate: train quality +{GATE_MARGIN} or more, no scenario down more than {GATE_MAX_DROP},",
             "no new hard-check failures; an accepted candidate is re-run and decided on the average of both runs.",
             f"Cost changes (kind `cost`) are gated instead on: cheaper per minute, quality within {COST_QUALITY_TOLERANCE},",
             "no scenario down more than the same limit, no new hard failures. Δ is against the parent's pooled quality",
             "at the time of the decision.", ""]
    for p in sorted(LINEAGES.glob("*.json")):
        lin = json.loads(p.read_text())
        if not isinstance(lin, dict) or "versions" not in lin:
            continue
        lines += [f"## Lineage `{lin['lineage']}` (current best: **{lin['current']}**)", "",
                  "| version | parent | author | status | train quality | Δ | held-out | $/min | what changed |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for v in lin["versions"]:
            t, h = v.get("train") or {}, v.get("heldout") or {}
            g = v.get("gate", {})
            d = g.get("delta")
            dtxt = '%+.1f' % d if d is not None else '-'
            if g.get("kind") == "cost" and g.get("cost_saving_pct") is not None:
                dtxt += f" (cost gate: {-g['cost_saving_pct']:+.0f}% $/min)"
            lines.append(f"| {v['vid']} | {v.get('parent') or '-'} | {v['author']} | {v['status']} | "
                         f"{t.get('quality', '-')}{' (n=%d)' % t['runs'] if t.get('runs') else ''} | "
                         f"{dtxt} | {h.get('quality', '-')} | "
                         f"{t.get('cost_per_min_usd', '-')} | {v.get('note', '')} |")
        lines.append("")
        for v in lin["versions"]:
            if v.get("gate", {}).get("reasons"):
                lines.append(f"- {v['vid']} rejected: {'; '.join(v['gate']['reasons'])}")
            for h in v.get("history", []):
                lines.append(f"- {v['vid']}: {h}")
        lines.append("")
    VERSIONS_MD.write_text("\n".join(lines) + "\n")
