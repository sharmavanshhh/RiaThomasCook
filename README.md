# Ria: voice sales agent + the system that improves her

Ria calls a customer two minutes after they used the thomascook.in trip builder. This repo has:

- **the agent** (`ria/`): an INTERFACE.md server on Gemini Live (`gemini-4-live`), with a safety layer in code;
- **the improvement system** (`eval/`, `improve/`): real speech-to-speech test calls against simulated customers,
  an LLM judge plus deterministic checks, an optimiser that writes the next version, and a gate that keeps only
  real improvements;
- **the record**: every version in `versions/`, the history in [`VERSIONS.md`](VERSIONS.md), every test call
  (stereo audio + log) in `runs/`.

Notes on how and why: [`NOTES.md`](NOTES.md). What every number means and how to run each part: [`GUIDE.md`](GUIDE.md). Recorded calls of the final agent: [`recorded_calls/`](recorded_calls/).

## Results

Quality is 0–100 from the judge + checks on real audio calls; cost is per minute of call from the Live API's usage
reports at Google's paid prices. Full record, including the rejected versions: [`VERSIONS.md`](VERSIONS.md).

| version | written by | training quality (6 scenarios) | held-out (3 unseen) | $/min |
|---|---|---|---|---|
| v1 baseline (`starter_prompt.md`) | given | 66.1 | 53.8 | $0.0631 |
| v2 | improvement system | 82.5 | 75.6 | $0.0774 |
| **v7 final** | me (cost change on v2) | **84.8** | **81.7** | **$0.0630** |

v3, v4 (system) and v5, v6 (me) were tested the same way and rejected by the gate.

**What was automatic and what wasn't.** The quality gain (66.1 → 82.5) came from the automatic loop: one command
took the starter prompt to v2 with no human edits. The loop then proposed v3 and v4, the gate rejected both, and it
stopped. Everything after that was me: v5 and v6 (my prompt rewrites after listening to calls, rejected) and v7 (my
cost change: v2's prompt unchanged, knowledge pack cut by 57%). My versions went through exactly the same test and
gate as the system's (`./improve.sh --candidate`), and the record marks each version's author. The loop optimises
quality only; it never proposes a cost change by itself.

## Setup

Python ≥ 3.10, macOS or Linux. A free Google AI Studio key is enough.

```bash
echo 'GEMINI_API_KEY=your-key' > .env && chmod 600 .env      # or export GEMINI_API_KEY
```

The scripts below create `.venv` and install `requirements.txt` on first run (with `uv` if present).

## Start the final agent

```bash
./run_agent.sh --version final        # ws://localhost:8765/call
```

## Start the baseline (starter_prompt.md, unchanged)

```bash
./run_agent.sh --version baseline
```

`baseline` is `versions/v1/`, whose prompt is byte-checked against `starter_prompt.md` on every start
(`must_equal` in its manifest). Any version id works too: `./run_agent.sh --version v5`.
Names are mapped in `versions/aliases.yaml`.

Options: `--port` / `RIA_PORT` (default 8765), `--host` / `RIA_HOST`, `--max-calls` / `RIA_MAX_CALLS`
(concurrent calls, default 8; beyond that a caller gets `end` with outcome `busy`), `RIA_CALLS_DIR`
(default `calls/`). Each call writes `calls/<call_id>/audio.wav` and `call.json` as INTERFACE.md specifies.

## Run the improvement system from the starter prompt

```bash
./improve.sh --rounds 3 --lineage yours
```

A new lineage starts from v1 (the starter prompt, unchanged): it first tests v1, then each round:

1. **evidence**: the current best version's latest test calls (transcripts, judge findings, failed checks);
2. **propose**: the optimiser model writes a new prompt + knowledge pack; numbers are checked against `data/`;
3. **test**: 6 training scenarios as real audio calls (a Gemini Live "customer" dials the agent server);
4. **judge**: deterministic checks + an LLM judge (3 votes) → quality 0–100 per call; cost from usage reports;
5. **gate**: accept only if training quality rises by ≥ 5, no scenario drops > 20, no new hard failures;
   an accepted candidate gets a **second** test run and is decided on the average of both;
6. **record**: `versions/<vid>/` (prompt, knowledge, changelog, manifest), `lineages/yours.json`, `VERSIONS.md`.

It stops after `--rounds` or 2 rejected rounds in a row, then tests the best version on 3 **held-out** scenarios
the optimiser never sees. A lineage other than `main` never moves the `final` alias.

**What to expect when you run it.** It reproduces the *quality* climb from the starter prompt without any human
step. It will not produce the same versions as ours (calls vary, the optimiser's output varies), and it will not
reproduce the cost cut, because the optimiser aims at quality only. Cost changes are made by hand and tested with
`./improve.sh --candidate <vid>` and `kind: cost` in the version's manifest (see GUIDE.md §4.3, worked example §5).

**Time and quota on a free key.** One test run is ~15–20 min (calls run 1–2 at a time to stay under Live's 65K
tokens/minute), judging ~3 min. A round is ~20–40 min. A 3-round lineage uses ~100 judge requests (free daily
limit 500) and ~6 optimiser requests (limit 20/day per model; the chain falls back to the next model).
Models per role are in `config/models.yaml`.

Other commands:

```bash
./improve.sh --candidate v5          # test + gate a version written by hand (same test, same gate)
./improve.sh --confirm v2            # one more test run for an accepted version, re-gate on the average
.venv/bin/python -m eval.run --version v2 --split heldout    # just evaluate a version
.venv/bin/python -m eval.run --rejudge runs/<dir>            # re-score stored calls
```

How calls are simulated and judged: [`eval/README.md`](eval/README.md).

## Cost

`call.json` → `usage` holds every `usageMetadata` the Live API sent, unchanged; `cost_usd` is computed from them by
`ria/cost.py` at the paid prices in `config/pricing.json` (source and date in the file):
tokens the API itemises by modality are priced at that modality's rate; prompt/response tokens it does not itemise,
thinking and tool-use tokens at the text rate; cached tokens at the full rate (no published Live cache price).
That rule is written into every `call.json` as `cost_rule`. `call.json` → `events` holds exactly the INTERFACE.md
messages; the server's own notes (a held or blocked action, a refused hang-up, a resumed session) are in
`agent_notes`. Calls recorded before that split (everything in `runs/`) have those notes inside `events`. Ria's cost uses only `gemini-4-live`'s prices, which are verified
against the published page. The other entries in `pricing.json` (caller, judge, optimiser: test tooling, not part of
the agent's cost) are marked `verified: false` where I couldn't confirm a paid price. Where the cost goes: NOTES.md.

## Safety (in code, not only in the prompt)

- payment links are validated by the server before they're sent (amounts, travellers, date, at most 2 per call);
  a rejected link is never sent and the model is told why;
- read-back: a payment link goes out only once Ria has said its amount-now and total on the call and the customer
  has answered; if she hasn't, the server holds the link and tells her to read the exact figures first;
- no empty promises: if Ria ends a call as `booked`, `details_sent` or `callback_scheduled` without having sent that
  action, the server refuses the hang-up once and tells her what's missing;
- after `mark_do_not_call`, no further sales actions;
- silent caller: Ria checks the line, then ends politely; the server ends it if she doesn't;
- caller audio faster than real time is dropped; dead line after 20 s; hard cap 12 min with a wrap-up at 11;
- the lead in `start` is sanitised before it reaches the prompt; malformed messages are ignored;
- Live connection drops / `go_away` are resumed with session resumption; a Live session that goes silent for 8 s
  while a reply is due is dropped and resumed, and Ria apologises for the line;
- per-call error isolation; logs are always written.

## Layout

```
ria/          agent server (server.py, call.py, recorder.py, prompting.py, tools.py, cost.py)
versions/     every version: prompt.md, knowledge.md, manifest.yaml, changelog.md; aliases.yaml
eval/         caller bot, scenarios, checks, judge, runner
improve/      optimiser, gate + records, loop
lineages/     machine-readable history per lineage (VERSIONS.md is generated from it)
runs/         every test run: calls/<id>/{audio.wav, call.json, caller.json, judge.json}, summary.md
tests/        scripted callers (macOS `say` voices) for the safety and interface behaviours
research/     measurements behind design decisions (Live billing, cost probe)
scripts/      model listing, Live smoke test, cost probe
recorded_calls/  a few calls of the final agent (v7), with an index
calls/        where run_agent.sh writes calls (RIA_CALLS_DIR)
```

## Tests

```bash
./run_agent.sh --version final &                       # then, in another shell:
.venv/bin/python tests/fake_caller.py --script basic   # also: interrupt, dnc, book, inject, silent; --flood
```

Scripted callers speak with macOS `say` and check the call log against INTERFACE.md.

## AI chat exports

- `claude-session.txt`: the full, unedited export of the Claude Code session in which this project was built
  (requirements, plan, all code, eval runs and decisions), produced with Claude Code's `/export` on 23 Dec 2026.
  It is the terminal rendering of the session, so long tool outputs appear condensed, as they did on screen.
