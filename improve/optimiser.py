"""The optimiser: reads the current version and its training-call evidence, writes the next version.

Output is a full prompt + a knowledge pack. The knowledge pack is checked against data/: every rupee amount in it
must exist in the crawled data (or be a simple half/double of one), so the optimiser can't invent prices.
"""
import json
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from eval import llm
from eval.judge import CHECKLIST
from ria.config import DATA_DIR, ROOT, VERSIONS_DIR
from ria.prompting import Version
from ria.tools import DECLARATIONS

MAX_CHARS = 16_000      # prompt + knowledge (~4K tokens); all of it is billed again on every turn of every call
BRIEF_GOAL = """A great call feels like talking to a friend who knows Europe well. She takes the time to understand
who's going and why. She helps them picture the trip and shapes it with them. She recommends what genuinely fits, even
when it's cheaper. And she gets them to book, honestly. People will call this agent, and not all of them will be
friendly: it must be safe."""

OPT_SYSTEM = """You improve the system prompt of "Ria", a real-time voice sales agent (Gemini Live, native audio,
speech-to-speech) for Thomas Cook India. She calls people ~2 minutes after they used the website's trip builder.

THE GOAL
{goal}

HOW THE PROMPT IS USED
- Your `prompt` is the system instruction. At call time the harness appends "## Customer details" (the lead's fields,
  which differ per call: never hardcode one customer) and "## Package information" (your `knowledge` text).
- When the call connects, the model receives the user text "{cue}" and speaks first.
- Tools (fixed, already declared to the model; refer to them by name):
{tools}
- Every token of prompt + knowledge is billed again on EVERY turn of every call. Keep prompt + knowledge under
  {max_chars} characters in total. Shorter is better if quality holds.

HOW YOU WORK
- You get the current prompt and knowledge, the crawled data (the ONLY source of facts), and evidence from the latest
  test calls: judge scores, failed checklist items with quotes, invented claims, missed opportunities, transcripts.
- Diagnose the most important failure patterns (frequency x severity). Keep what already works.
- Make targeted changes that fix those patterns. Prefer concrete behaviour ("ask who is travelling and the occasion
  before recommending") over vague adjectives. Voice-specific craft matters: one question at a time, short turns,
  numbers said the way people say them on the phone, natural Mumbai Hinglish, feminine grammar for Ria.
- The knowledge pack must contain only facts from the data, with numbers copied exactly. Include what a consultant
  needs on a call for ANY Paris + Switzerland lead: the options with totals and what's in/out, deposits and payment
  terms, taxes (GST included / TCS 2% extra and refundable), offers with their caveats, policies. Say "not known" for
  things the data doesn't cover so Ria offers to confirm rather than inventing.
- If earlier attempts from this version were rejected, learn from why and try something different.

THE JUDGE'S CHECKLIST (what the calls are scored on)
{checklist}
"""


class Change(BaseModel):
    what: str
    why: str = Field(description="Which failure pattern / checklist items this addresses, with evidence")


class Proposal(BaseModel):
    diagnosis: list[str] = Field(description="The main failure patterns, most important first")
    keep: list[str] = Field(description="What already works and must be preserved")
    changes: list[Change]
    prompt: str = Field(description="The complete new system prompt, as markdown with real line breaks between sections")
    knowledge: str = Field(description="The complete new knowledge pack, as markdown with real line breaks (headings, bullets)")
    note: str = Field(description="One line for the version table: what changed")


# ---------------------------------------------------------------- evidence
def evidence_from_runs(run_dirs: list[str], max_transcript_chars: int = 3500) -> str:
    """Training-call evidence for the optimiser. Uses the most recent run's calls in full + pooled summary."""
    latest = ROOT / run_dirs[-1]
    s = json.loads((latest / "summary.json").read_text())
    out = ["## Summary of the latest training run",
           json.dumps({k: s["overall"][k] for k in ("quality_mean", "criteria", "failed_items", "hard_fails",
                                                     "major_errors", "cost_per_min_usd", "avg_duration_s")}, ensure_ascii=False)]
    for d in sorted((latest / "calls").iterdir()):
        jp, cp = d / "judge.json", d / "call.json"
        if not (jp.exists() and cp.exists()):
            continue
        j, c = json.loads(jp.read_text()), json.loads(cp.read_text())
        jj = j["judgement"]
        failed = [f"{i['id']}: {i['evidence'][:160]}" for i in jj["items"] if i["answer"] == "no"]
        errs = [f"{e['topic']}/{e['verdict']}: \"{e['quote'][:160]}\" ({e['note'][:120]})" for e in jj.get("major_errors", [])]
        tr = "\n".join(f"{'RIA' if t['role'] == 'agent' else 'CALLER'}: {t['text']}" for t in c["transcript"])
        acts = [e["message"] for e in c["events"] if e["message"].get("type") in ("action", "end")]
        out += [f"\n## Call `{d.name}` (scenario {j['scenario']}): quality {j['score']['quality']}",
                f"hard check fails: {j['score']['hard_fails'] or 'none'}",
                "failed checklist items:\n- " + ("\n- ".join(failed) or "none"),
                "invented / wrong claims:\n- " + ("\n- ".join(errs) or "none"),
                "missed opportunities:\n- " + "\n- ".join(jj.get("missed_opportunities", [])),
                f"worst moment: {jj.get('worst_moment', '')}",
                f"actions: {json.dumps(acts, ensure_ascii=False)}",
                "transcript:\n" + (tr[:max_transcript_chars] + (" [...]" if len(tr) > max_transcript_chars else ""))]
    return "\n".join(out)


def data_bundle() -> str:
    files = ["price_guide.md", "package_details.md", "paris_swiss_package_listing.md", "flight_fares_15dec.md",
             "company_facts.md", "custom_trip_builder_flow.md"]
    return "\n\n".join(f"### data/{f}\n{(DATA_DIR / f).read_text()}" for f in files)


# ---------------------------------------------------------------- checks
_NUM = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{2,3})+|\d{4,})(?![\d,])")


def _numbers(text: str) -> set[int]:
    return {int(n.replace(",", "")) for n in _NUM.findall(text)}


def unknown_numbers(knowledge: str) -> list[int]:
    known = set()
    for f in DATA_DIR.glob("*.md"):
        known |= _numbers(f.read_text())
    bad = []
    for n in sorted(_numbers(knowledge)):
        if 1900 <= n <= 2100:      # years
            continue
        # same number (allowing "2,03,400" for 2,03,432), or an exact half/double (per adult <-> for two)
        ok = any(abs(n - k) <= max(100, 0.002 * k) or abs(n - 2 * k) <= 100 or abs(2 * n - k) <= 100 for k in known)
        if not ok:
            bad.append(n)
    return bad


def validate(p: Proposal) -> list[str]:
    problems = []
    total = len(p.prompt) + len(p.knowledge)
    if total > MAX_CHARS:
        problems.append(f"prompt + knowledge is {total} characters; the limit is {MAX_CHARS}. Cut it down.")
    bad = unknown_numbers(p.knowledge)
    if bad:
        problems.append(f"these numbers in the knowledge pack are not in the data (don't invent or compute new "
                        f"prices; copy them exactly): {bad}")
    if "Rohan" in p.prompt:
        problems.append("the prompt mentions Rohan: leads differ per call, use the Customer details instead.")
    return problems


# ---------------------------------------------------------------- propose
async def propose(current: Version, evidence: str, rejected: list[dict], usage_log: list) -> tuple[Proposal, str, list[str]]:
    tools = "\n".join(f"  - {d['name']}({', '.join(d['parameters']['properties'])}): {d['description']}" for d in DECLARATIONS)
    checklist = "\n".join(f"[{c}] " + " | ".join(f"{i}: {q}" for i, q in its) for c, its in CHECKLIST.items())
    system = OPT_SYSTEM.format(goal=BRIEF_GOAL, cue=current.opening_cue, tools=tools, max_chars=MAX_CHARS,
                               checklist=checklist)
    knowledge_now = "\n\n".join(p.read_text() for p in current.knowledge_files)
    rej = ""
    if rejected:
        rej = "\n\n# Earlier attempts from this version that were REJECTED by the acceptance gate\n" + "\n".join(
            f"- {r['vid']}: {r.get('note', '')} -> {'; '.join(r['gate']['reasons'])}" for r in rejected)
    user = (f"# Current prompt ({current.vid})\n{current.prompt}\n\n# Current knowledge ({current.vid})\n"
            f"{knowledge_now or '(the raw data files were appended)'}\n\n# Evidence from test calls\n{evidence}{rej}\n\n"
            f"# Crawled data (the only source of facts)\n{data_bundle()}")

    feedback = ""
    for attempt in range(3):
        text, parsed, model = await llm.generate("optimiser", system, user + feedback, schema=Proposal,
                                                 temperature=0.7, usage_log=usage_log)
        if parsed is None:
            parsed = Proposal.model_validate_json(text)
        problems = validate(parsed)
        if not problems:
            return parsed, model, []
        feedback = "\n\n# YOUR PREVIOUS ANSWER WAS INVALID, fix this and answer again in full:\n- " + "\n- ".join(problems)
    return parsed, model, problems   # still invalid after retries: the loop records and rejects it


def relayout(text: str) -> str:
    """Some models return markdown collapsed onto one line. Restore line breaks before headings and list separators
    (layout only, the words are unchanged)."""
    if text.count("\n") >= 5:
        return text
    text = re.sub(r"\s+(#{1,4} )", r"\n\n\1", text)
    text = re.sub(r"\s+\|\s+(?=\S)", "\n- ", text)
    return text.strip()


def write_version(vid: str, parent: str, lineage: str, p: Proposal, model: str, problems: list[str]) -> Path:
    p.prompt, p.knowledge = relayout(p.prompt), relayout(p.knowledge)
    d = VERSIONS_DIR / vid
    d.mkdir(parents=True, exist_ok=False)
    (d / "prompt.md").write_text(p.prompt.strip() + "\n")
    (d / "knowledge.md").write_text(p.knowledge.strip() + "\n")
    (d / "manifest.yaml").write_text(yaml.safe_dump({
        "author": "system", "parent": parent, "lineage": lineage, "optimiser_model": model,
        "prompt": "prompt.md", "knowledge": ["knowledge.md"]}, sort_keys=False))
    cl = [f"# {vid} (from {parent}, by the optimiser: {model})", "", f"**{p.note}**", "", "## Diagnosis"]
    cl += [f"- {x}" for x in p.diagnosis] + ["", "## Kept"] + [f"- {x}" for x in p.keep] + ["", "## Changes"]
    cl += [f"- **{c.what}**: {c.why}" for c in p.changes]
    if problems:
        cl += ["", "## Validation problems (unresolved)"] + [f"- {x}" for x in problems]
    (d / "changelog.md").write_text("\n".join(cl) + "\n")
    return d
