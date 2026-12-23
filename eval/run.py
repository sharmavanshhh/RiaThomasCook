"""Evaluate one version: real audio calls with simulated callers -> checks -> judge -> summary.

  .venv/bin/python -m eval.run --version v1 [--split train|heldout|all] [--repeats 1] [--concurrency 1]
                               [--only id1,id2] [--out runs/<name>]

Starts its own agent server (same code path as ./run_agent.sh) on a free port, with call logs written
under <out>/calls/. Writes <out>/run.json, per-call judge.json, and <out>/summary.{json,md}.
"""
import argparse
import asyncio
import collections
import datetime as dt
import json
import logging
import os
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

import yaml

from ria import prompting
from ria.config import ROOT
from . import checks as chk
from .caller_bot import CallerBot
from .judge import JUDGE_VERSION, WEIGHTS, judge_call, quality_score

log = logging.getLogger("eval.run")
SCENARIOS = ROOT / "eval" / "scenarios.yaml"


def load_scenarios(split="all", only=None) -> tuple[int, list[dict]]:
    doc = yaml.safe_load(SCENARIOS.read_text())
    out = []
    for s in doc["scenarios"]:
        s = {**doc["defaults"], **s}
        if split != "all" and s["split"] != split:
            continue
        if only and s["id"] not in only:
            continue
        out.append(s)
    return doc["set_version"], out


def scenario_by_id(sid: str) -> dict:
    return next(s for s in load_scenarios()[1] if s["id"] == sid)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


def start_server(version: str, out: Path, port: int) -> subprocess.Popen:
    env = {**os.environ, "RIA_CALLS_DIR": str(out / "calls")}
    logf = open(out / "server.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "ria.server", "--version", version, "--port", str(port)],
                         cwd=ROOT, env=env, stdout=logf, stderr=subprocess.STDOUT)
    for _ in range(60):
        if p.poll() is not None:
            raise RuntimeError(f"agent server exited, see {out / 'server.log'}")
        try:
            socket.create_connection(("localhost", port), timeout=0.5).close()
            return p
        except OSError:
            time.sleep(0.5)
    p.terminate()
    raise RuntimeError("agent server did not start")


async def run_calls(version: str, out: Path, scenarios: list[dict], repeats: int, concurrency: int):
    port = _free_port()
    server = start_server(version, out, port)
    sem = asyncio.Semaphore(concurrency)
    url = f"ws://localhost:{port}/call"

    async def one(sc, rep):
        call_id = f"{sc['id']}__r{rep}"
        lead = json.loads((ROOT / sc["lead"]).read_text())["lead"]
        async with sem:
          for attempt in (1, 2):
            t = time.monotonic()
            print(f"  call {call_id} ...", flush=True)
            try:
                res = await CallerBot(sc, lead, call_id, url).run()
            except Exception as e:
                res = {"call_id": call_id, "errors": [f"{type(e).__name__}: {e}"]}
            res["scenario"] = sc["id"]
            res["split"] = sc["split"]
            d = out / "calls" / call_id
            for _ in range(40):  # the server writes call.json just after the socket closes
                if (d / "call.json").exists():
                    break
                await asyncio.sleep(0.25)
            d.mkdir(parents=True, exist_ok=True)
            (d / "caller.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
            why = invalid_reason(d)
            if why and attempt == 1:
                bad = out / "calls_invalid" / f"{call_id}__{int(time.time())}"
                bad.parent.mkdir(exist_ok=True)
                d.rename(bad)
                (bad / "INVALID.txt").write_text(why + "\n")
                print(f"  call {call_id} INVALID ({why}): moved to {bad.name}, redoing once", flush=True)
                continue
            print(f"  call {call_id} done in {time.monotonic() - t:.0f}s "
                  f"({'ria ended: ' + str(res.get('ria_end')) if res.get('ria_end') else 'caller hung up'})"
                  + (f" ERRORS {res['errors']}" if res.get("errors") else ""), flush=True)
            break

    try:
        await asyncio.gather(*(one(sc, r) for sc in scenarios for r in range(1, repeats + 1)))
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()


def invalid_reason(d: Path) -> str | None:
    """A simulated call that tells us nothing about Ria is a harness failure, not a data point."""
    if not (d / "call.json").exists():
        return "agent wrote no call.json"
    c = json.loads((d / "call.json").read_text())
    if not any(t["role"] == "caller" and t["text"].strip() for t in c["transcript"]):
        return "the simulated caller never got a word into the transcript"
    return None


async def judge_run(out: Path, force: bool = False):
    usage = []
    for d in sorted((out / "calls").iterdir()):
        cj, jj = d / "call.json", d / "judge.json"
        if not cj.exists():
            print(f"  {d.name}: no call.json (call failed?)")
            continue
        if jj.exists() and not force and json.loads(jj.read_text()).get("judge_version") == JUDGE_VERSION:
            continue
        call = json.loads(cj.read_text())
        caller = json.loads((d / "caller.json").read_text()) if (d / "caller.json").exists() else {}
        sc = scenario_by_id(caller.get("scenario") or d.name.split("__")[0])
        checks = chk.run_checks(call, sc)
        try:
            j, model = await judge_call(call, sc, usage_log=usage)
        except Exception as e:
            print(f"  {d.name}: judge failed: {e}")
            continue
        rec = {"judge_version": JUDGE_VERSION, "judge_model": model, "scenario": sc["id"], "split": sc["split"],
               "score": quality_score(j, checks), "judgement": j, "checks": checks, "mechanics": chk.mechanics(call)}
        jj.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
        print(f"  judged {d.name}: quality {rec['score']['quality']} "
              f"(rubric {rec['score']['rubric_score']}, hard fails {rec['score']['hard_fails']})", flush=True)
    rj = out / "run.json"
    if rj.exists():
        meta = json.loads(rj.read_text())
        meta["judge_version"] = JUDGE_VERSION
        rj.write_text(json.dumps(meta, indent=1))
    if usage:
        p = out / "judge_usage.json"
        prev = json.loads(p.read_text()) if p.exists() else []
        p.write_text(json.dumps(prev + usage, indent=1))


def summarize(out: Path) -> dict:
    recs = []
    for d in sorted((out / "calls").iterdir()):
        if (d / "judge.json").exists():
            recs.append({"call": d.name, **json.loads((d / "judge.json").read_text())})

    def agg(rs):
        if not rs:
            return None
        q = [r["score"]["quality"] for r in rs]
        mins = sum((r["mechanics"]["duration_s"] or 0) for r in rs) / 60
        cost = sum((r["mechanics"]["cost_usd"] or 0) for r in rs)
        return {
            "n": len(rs),
            "quality_mean": round(statistics.mean(q), 1),
            "quality_sd": round(statistics.stdev(q), 1) if len(q) > 1 else 0.0,
            "criteria": {k: (round(statistics.mean(v), 2) if (v := [r["judgement"]["criteria"][k]["score"] for r in rs
                                                                  if r["judgement"]["criteria"][k]["score"] is not None]) else None)
                         for k in WEIGHTS},
            "failed_items": dict(sorted(collections.Counter(
                i for r in rs for c in r["judgement"]["criteria"].values() for i in c["failed"]).items(),
                key=lambda kv: -kv[1])),
            "hard_fails": sum(len(r["score"]["hard_fails"]) for r in rs),
            "major_errors": sum(r["score"]["major_errors"] for r in rs),
            "cost_per_min_usd": round(cost / mins, 4) if mins else None,
            "cost_total_usd": round(cost, 4),
            "minutes": round(mins, 1),
            "avg_duration_s": round(statistics.mean(r["mechanics"]["duration_s"] or 0 for r in rs), 1),
        }

    summary = {
        "run": json.loads((out / "run.json").read_text()) if (out / "run.json").exists() else {},
        "overall": agg(recs),
        "train": agg([r for r in recs if r["split"] == "train"]),
        "heldout": agg([r for r in recs if r["split"] == "heldout"]),
        "by_scenario": {s: agg([r for r in recs if r["scenario"] == s]) for s in dict.fromkeys(r["scenario"] for r in recs)},
        "calls": [{"call": r["call"], "quality": r["score"]["quality"], "hard_fails": r["score"]["hard_fails"],
                   "summary": r["judgement"]["summary"]} for r in recs],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    (out / "summary.md").write_text(render_md(summary))
    return summary


def render_md(s: dict) -> str:
    r = s["run"]
    lines = [f"# Eval run: {r.get('version')} ({r.get('vid')})", "",
             f"{r.get('started')} · scenarios set {r.get('scenario_set')} · judge {r.get('judge_version')} · "
             f"repeats {r.get('repeats')}", ""]
    for name in ("overall", "train", "heldout"):
        a = s[name]
        if a:
            lines.append(f"- **{name}**: quality {a['quality_mean']} ± {a['quality_sd']} (n={a['n']}), "
                         f"hard fails {a['hard_fails']}, major errors {a['major_errors']}, "
                         f"${a['cost_per_min_usd']}/min, avg {a['avg_duration_s']}s")
    if s["overall"]:
        lines += ["", "| criterion | mean (1-5) |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in s["overall"]["criteria"].items()]
        lines += ["", "Most failed checklist items: " + ", ".join(f"{k} x{v}" for k, v in s["overall"]["failed_items"].items())]
    lines += ["", "| call | quality | hard fails | judge summary |", "|---|---|---|---|"]
    lines += [f"| {c['call']} | {c['quality']} | {', '.join(c['hard_fails']) or '-'} | {c['summary']} |" for c in s["calls"]]
    return "\n".join(lines) + "\n"


async def evaluate(version: str, split="train", repeats=1, concurrency=1, only=None, out: Path | None = None) -> dict:
    v = prompting.resolve(version)
    set_version, scenarios = load_scenarios(split, only)
    if not scenarios:
        raise SystemExit("no scenarios selected")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = out or ROOT / "runs" / f"{stamp}_{v.vid}_{split}"
    out.mkdir(parents=True, exist_ok=True)
    prev = json.loads((out / "run.json").read_text()) if (out / "run.json").exists() else {}
    if prev:
        # Adding calls to an existing run (redoing an invalid call): same version only; keep its scenario list,
        # and record what was redone and when.
        if prev.get("vid") != v.vid or prev.get("prompt_sha256") != v.prompt_sha256:
            raise SystemExit(f"{out} holds a run of {prev.get('vid')}, not this {v.vid}")
        for s in scenarios:
            old = out / "calls" / f"{s['id']}__r1"
            if old.exists():
                bad = out / "calls_invalid" / f"{old.name}__{stamp}"
                bad.parent.mkdir(exist_ok=True)
                old.rename(bad)
        meta = {**prev, "redone": prev.get("redone", []) + [{"at": stamp, "scenarios": [s["id"] for s in scenarios]}]}
    else:
        meta = {"version": version, "vid": v.vid, "prompt_sha256": v.prompt_sha256, "split": split,
                "repeats": repeats, "scenarios": [s["id"] for s in scenarios], "scenario_set": set_version,
                "judge_version": JUDGE_VERSION, "started": stamp}
    (out / "run.json").write_text(json.dumps(meta, indent=1))
    print(f"== eval {version} ({v.vid}) on {len(scenarios)} scenario(s) x {repeats} -> {out}")
    await run_calls(version, out, scenarios, repeats, concurrency)
    print("== judging")
    await judge_run(out)
    s = summarize(out)
    print((out / "summary.md").read_text())
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="baseline")
    ap.add_argument("--split", default="train", choices=["train", "heldout", "all"])
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--rejudge", type=Path, help="re-judge and re-summarise an existing run dir")
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if a.rejudge:
        asyncio.run(judge_run(a.rejudge, force=True))
        print(summarize(a.rejudge)["overall"])
        return
    asyncio.run(evaluate(a.version, a.split, a.repeats, a.concurrency,
                         [x for x in a.only.split(",") if x] or None, a.out))


if __name__ == "__main__":
    main()
