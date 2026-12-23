"""The improvement loop. Starts from v1 (starter_prompt.md, unchanged).

  ./improve.sh --rounds 3                      # continue lineage `main`
  ./improve.sh --rounds 3 --lineage mytry      # a fresh lineage from v1 (evaluates v1 first)
  ./improve.sh --register-baseline runs/a,runs/b --heldout runs/h   # attach existing v1 eval runs to a lineage

Each round: evidence from the current best version's training calls -> optimiser writes a candidate ->
candidate is called on the 6 training scenarios (real audio) -> judged -> acceptance gate -> recorded.
Stops after --rounds, or after --patience rejected rounds in a row. Finally the best version is called on the
held-out scenarios. Everything lands in versions/<vid>/, lineages/<name>.json and VERSIONS.md.
"""
import argparse
import asyncio
import json
import logging
import re
from pathlib import Path

import yaml

from eval.run import evaluate
from ria import prompting
from ria.config import ROOT, VERSIONS_DIR
from . import optimiser, records


def next_vid(lineage: str) -> str:
    prefix = "v" if lineage == "main" else f"{lineage}-v"
    nums = [int(m.group(1)) for d in VERSIONS_DIR.iterdir()
            if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", d.name))]
    return f"{prefix}{max(nums + [1]) + 1}"


def rel(p: Path) -> str:
    return str(Path(p).resolve().relative_to(ROOT))


async def eval_version(vid: str, split: str, tag: str) -> str:
    out = ROOT / "runs" / f"{tag}_{vid}_{split}"
    n = 2
    while out.exists():
        out = ROOT / "runs" / f"{tag}_{vid}_{split}_{n}"
        n += 1
    await evaluate(vid, split=split, out=out)
    return rel(out)


async def main_async(a):
    lin = records.load(a.lineage)
    root = records.entry(lin, "v1")

    if a.register_baseline:
        root["runs"]["train"] += [r.strip() for r in a.register_baseline.split(",") if r.strip()]
        if a.heldout:
            root["runs"]["heldout"].append(a.heldout)
        root["train"] = records.stats(root["runs"]["train"])
        if root["runs"]["heldout"]:
            root["heldout"] = records.stats(root["runs"]["heldout"])
        records.save(lin)
        print(f"registered baseline runs on lineage {a.lineage}: {root['train']}")
        return

    if a.redo:
        # Redo specific calls of a version's latest training run (e.g. after a harness failure), then re-gate.
        vid, scen = a.redo.split(":", 1)
        e = records.entry(lin, vid)
        run = e["runs"]["train"][-1]
        await evaluate(vid, split="train", only=[s for s in scen.split(",") if s], out=ROOT / run)
        e["train"] = records.stats(e["runs"]["train"])
        if e.get("parent"):
            e["gate"] = records.gate(records.entry(lin, e["parent"])["train"], e["train"], e.get("kind", "quality"))
            e["status"] = "accepted" if e["gate"]["accept"] else "rejected"
            e.setdefault("history", []).append(f"{records.now()}: redid {scen} in {run}")
            if e["status"] == "accepted" and lin["current"] == e["parent"]:
                lin["current"] = vid
                if a.set_final:
                    set_alias("final", vid)
        records.save(lin)
        print(f"== {vid}: {e['status']} (Δ {e.get('gate', {}).get('delta')}) {'; '.join(e.get('gate', {}).get('reasons', []))}")
        return

    if a.candidate:
        # A version written outside the loop (e.g. by a human): same test, same two-stage gate, recorded with its
        # author from manifest.yaml.
        vid = a.candidate
        m = yaml.safe_load((VERSIONS_DIR / vid / "manifest.yaml").read_text())
        parent = m["parent"]
        prompting.resolve(vid)  # validates the folder
        note = ""
        cl = VERSIONS_DIR / vid / "changelog.md"
        if cl.exists():
            bold = re.search(r"\*\*(.+?)\*\*", cl.read_text(), re.S)
            note = " ".join(bold.group(1).split()) if bold else ""
        e = {"vid": vid, "parent": parent, "author": m.get("author", "human"), "note": note,
             "kind": m.get("kind", "quality"),
             "status": "evaluating", "runs": {"train": [], "heldout": []}, "created": records.now()}
        lin["versions"] = [v for v in lin["versions"] if v["vid"] != vid] + [e]
        records.save(lin)
        if a.use_run:   # a run of this version that was interrupted after its calls (e.g. a hung judge request)
            e["runs"]["train"].append(a.use_run)
        else:
            e["runs"]["train"].append(await eval_version(vid, "train", a.lineage))
        e["train"] = records.stats(e["runs"]["train"])
        e["gate"] = records.gate(records.entry(lin, parent)["train"], e["train"], e.get("kind", "quality"))
        e["status"] = "accepted" if e["gate"]["accept"] else "rejected"
        if e["status"] == "accepted":
            print(f"   {vid} passed the screen (Δ {e['gate']['delta']}); confirmation run ...")
            await confirm(lin, e)
        if e["status"] == "accepted" and lin["current"] == parent:
            lin["current"] = vid
            if a.set_final:
                set_alias("final", vid)
        records.save(lin)
        print(f"== {vid} ({e['author']}): {e['status']} (Δ {e['gate']['delta']}) {'; '.join(e['gate']['reasons'])}")
        return

    if a.confirm:
        e = records.entry(lin, a.confirm)
        await confirm(lin, e)
        if e["status"] != "accepted" and lin["current"] == e["vid"]:
            lin["current"] = e["parent"]
            if a.set_final:
                set_alias("final", e["parent"])
        records.save(lin)
        print(f"== {e['vid']}: {e['status']} on {e['train']['runs']} runs: {e['train']['quality']} (Δ {e['gate']['delta']})")
        return

    if not root["runs"]["train"]:
        print("== evaluating the baseline v1 (starter prompt) on the training scenarios")
        root["runs"]["train"].append(await eval_version("v1", "train", a.lineage))
        root["train"] = records.stats(root["runs"]["train"])
        records.save(lin)

    usage: list = []
    rejected_in_row = 0
    for rnd in range(1, a.rounds + 1):
        cur = records.entry(lin, lin["current"])
        cur_v = prompting.resolve(cur["vid"])
        rejected = [v for v in lin["versions"] if v.get("parent") == cur["vid"] and v["status"] == "rejected"]
        print(f"\n== round {rnd}/{a.rounds}: improving {cur['vid']} (train quality {cur['train']['quality']})")

        evidence = optimiser.evidence_from_runs(cur["runs"]["train"])
        prop, model, problems = await optimiser.propose(cur_v, evidence, rejected, usage)
        vid = next_vid(a.lineage)
        optimiser.write_version(vid, cur["vid"], a.lineage, prop, model, problems)
        e = {"vid": vid, "parent": cur["vid"], "author": "system", "optimiser_model": model, "note": prop.note,
             "status": "evaluating", "runs": {"train": [], "heldout": []}, "created": records.now()}
        lin["versions"].append(e)
        records.save(lin)
        print(f"   {vid} written by {model}: {prop.note}")

        if problems:
            e["status"], e["gate"] = "rejected", {"accept": False, "delta": None, "reasons": ["invalid: " + "; ".join(problems)]}
        else:
            e["runs"]["train"].append(await eval_version(vid, "train", a.lineage))
            e["train"] = records.stats(e["runs"]["train"])
            e["gate"] = records.gate(cur["train"], e["train"], e.get("kind", "quality"))
            e["status"] = "accepted" if e["gate"]["accept"] else "rejected"
        if e["status"] == "accepted":
            # Stage 2: one run can be a lucky high (we saw single scenarios swing 30 points), and an inflated score
            # becomes an unfair bar for every later version. Confirm with a second run; decide on the average.
            print(f"   {vid} passed the screen (Δ {e['gate']['delta']}); confirmation run ...")
            await confirm(lin, e)
        print(f"   {vid}: {e['status']} (Δ {e['gate'].get('delta')}) {'; '.join(e['gate']['reasons'])}")

        if e["status"] == "accepted":
            lin["current"] = vid
            rejected_in_row = 0
            if a.set_final:
                set_alias("final", vid)
        else:
            rejected_in_row += 1
        records.save(lin)
        if rejected_in_row >= a.patience:
            print(f"== stopping: {rejected_in_row} rejected rounds in a row")
            break

    best = records.entry(lin, lin["current"])
    if a.heldout_final and best["vid"] != "v1" and not best["runs"]["heldout"]:
        print(f"\n== held-out check of the best version {best['vid']}")
        best["runs"]["heldout"].append(await eval_version(best["vid"], "heldout", a.lineage))
        best["heldout"] = records.stats(best["runs"]["heldout"])
        records.save(lin)
    if usage:
        p = ROOT / "lineages" / "usage" / f"{a.lineage}_optimiser.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        prev = json.loads(p.read_text()) if p.exists() else []
        p.write_text(json.dumps(prev + usage, indent=1))
    print(f"\n== done. best version on lineage {a.lineage}: {best['vid']} "
          f"(train {best.get('train', {}).get('quality')}, held-out {best.get('heldout', {}).get('quality', '-')}). "
          f"See VERSIONS.md")


async def confirm(lin: dict, e: dict):
    """Second training run for a version; re-gate on the average of its runs."""
    e["runs"]["train"].append(await eval_version(e["vid"], "train", lin["lineage"]))
    e["train"] = records.stats(e["runs"]["train"])
    e["gate"] = records.gate(records.entry(lin, e["parent"])["train"], e["train"], e.get("kind", "quality"))
    e["status"] = "accepted" if e["gate"]["accept"] else "rejected"
    e.setdefault("history", []).append(f"{records.now()}: confirmation run -> {e['train']['quality']} "
                                       f"(n={e['train']['runs']}), {e['status']}")


def set_alias(name: str, vid: str):
    p = VERSIONS_DIR / "aliases.yaml"
    al = yaml.safe_load(p.read_text()) or {}
    al[name] = vid
    p.write_text("# Names accepted by ./run_agent.sh --version <name>. Any version folder id also works directly.\n"
                 + yaml.safe_dump(al, sort_keys=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--lineage", default="main")
    ap.add_argument("--patience", type=int, default=2, help="stop after this many rejected rounds in a row")
    ap.add_argument("--set-final", action=argparse.BooleanOptionalAction, default=None,
                    help="point the `final` alias at each accepted version (default: only on lineage main)")
    ap.add_argument("--no-heldout", dest="heldout_final", action="store_false")
    ap.add_argument("--register-baseline", help="comma-separated existing eval runs of v1 to attach")
    ap.add_argument("--heldout", help="with --register-baseline: an existing held-out run of v1")
    ap.add_argument("--candidate", help="VID: evaluate and gate a version written outside the loop (e.g. by a human)")
    ap.add_argument("--use-run", help="with --candidate: an existing, fully judged training run of that version")
    ap.add_argument("--confirm", help="VID: one more training run for an accepted version, re-gate on the average")
    ap.add_argument("--redo", help="VID:scenario[,scenario]: redo those calls in VID's latest training run, re-gate")
    a = ap.parse_args()
    if a.set_final is None:
        a.set_final = a.lineage == "main"
    if not re.fullmatch(r"[a-z0-9_]+", a.lineage):
        raise SystemExit("lineage name: lowercase letters, digits, underscore")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(main_async(a))


if __name__ == "__main__":
    main()
