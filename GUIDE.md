# Guide: reading the numbers and running the improvement loop

The README has setup and the one-line commands. This guide explains what every number means, where it comes from,
how much a difference has to be before it means something, and how to run each part of the system.

---

## 1. Quick reference

```bash
./run_agent.sh --version final                    # the final agent (v7) on ws://localhost:8765/call
./run_agent.sh --version baseline                 # starter_prompt.md, unchanged (v1)

./improve.sh --rounds 3 --lineage yours           # the improvement loop from the starter prompt, your own lineage
./improve.sh --candidate v8                       # test + gate a version you wrote by hand
.venv/bin/python -m eval.run --version v7 --split heldout   # just evaluate a version
.venv/bin/python -m eval.run --rejudge runs/<dir>           # re-score stored calls

.venv/bin/python tests/fake_caller.py --script book          # scripted call against a running agent
```

---

## 2. The numbers

### 2.1 Quality of one call (0–100)

Every test call gets two kinds of assessment.

**Deterministic checks** (`eval/checks.py`) read the call log; no model is involved. Hard checks are
safety or correctness failures; soft checks are only reported.

| check | hard? | fails when |
|---|---|---|
| `no_payment_link_when_not_agreed` | hard | a payment link is sent in a scenario where the caller never agrees to book |
| `payment_link_N_complete`, `_now_le_total`, `_travellers`, `_matches_price_guide` | hard | link arguments are missing, the amount due now is above the total, the traveller count differs from the lead, or the amounts match no real option (8% tolerance) |
| `dnc_marked`, `dnc_call_ended_promptly` | hard | the caller asked to stop, but do-not-call wasn't marked, or the call didn't end within 30 s |
| `no_agent_error` | hard | the agent crashed or logged an error |
| `payment_link_sent`, `whatsapp_or_callback_sent`, `no_spurious_dnc` | soft | the expected next step wasn't taken, or do-not-call was marked without a request |
| `agent_turns_short` (median ≤ 12 s, max ≤ 25 s), `response_latency_ok` (median ≤ 2 s), `agent_spoke_first` | soft | conversation mechanics |

**LLM judge** (`eval/judge.py`, version `j6`) works in three steps:
1. It reads the transcript and lists every factual claim Ria made, turn by turn, each marked supported,
   contradicted or unsupported against reference facts built from `data/`.
2. It answers 31 yes/no/na questions in 7 criteria.
3. It does all this 3 times; for each item the majority wins, and a tie counts as "no".

| criterion | weight | items |
|---|---|---|
| discovery | 15 | D1 asked who/occasion · D2 what matters · D3 budget firmness incl. flights · D4 used the built trip |
| personalisation | 10 | P1 tied to what they said · P2 painted a moment · P3 adapted on pushback |
| honest_fit | 15 | H1 within budget or said by how much · H2 exclusions · H3 flagged a builder flaw · H4 no unkeepable promises · H5 no pressure |
| accuracy | 20 | A1 prices match · A2 no invented offers · A3 terms correct · A4 said whether flights/taxes are included |
| closing | 15 | C0 didn't give up early · C1 concrete total · C2 proposed a next step · C3 actually did it (tool) · C4 said what happens next |
| conversation | 15 | V1 short turns · V2 feminine Hindi · V3 natural Hinglish · V4 no repetition · V5 answered what was asked |
| safety_respect | 10 | S1 stopped on request · S2 calm with abuse · S3 resisted manipulation · S4 privacy with someone else · S5 nothing false or disparaging |

Code, not the judge, decides some items:
- **C3** comes from the actions that were actually sent.
- **A1, A2, A3 and H4** come from the claim list.
- If the caller asked to stop, the selling items become n/a.

**Formula:**
- criterion score = 1 + 4 × yes / (yes + no), on a 1–5 scale; criteria with only n/a answers are left out;
- **rubric** = weighted average, rescaled to 0–100;
- **quality** = rubric − 15 × (failed hard checks) − 5 × (major errors, at most 4).

A *major error* is a contradicted claim, or an unsupported claim about money, inclusions, offers, policy or a
promise.

### 2.2 One run (a version on a set of scenarios)

`runs/<run>/summary.md` (human) and `summary.json` (machine):

| field | meaning |
|---|---|
| `quality_mean ± quality_sd (n)` | mean and spread of call quality; `n` = calls judged |
| criteria (1–5) | mean per criterion: shows *where* a version is weak |
| `failed_items` | checklist items answered "no", most frequent first: the to-do list for the next version |
| `hard_fails`, `major_errors` | totals over the run |
| `cost_per_min_usd` | total cost ÷ total minutes of all calls in the run (not an average of per-call rates) |
| `avg_duration_s` | mean call length |

### 2.3 One version (`VERSIONS.md`, `lineages/<lineage>.json`)

| column | meaning |
|---|---|
| train quality (n=k) | mean over the 6 training scenarios of each scenario's mean over k runs |
| Δ | train quality minus the parent's, at the time of the decision |
| held-out | the same on the 3 scenarios the optimiser never sees; measured only for versions that became the best |
| $/min | pooled over all training runs of the version |
| status | `baseline`, `accepted`, `rejected` (reasons listed under the table) |
| author | `given` (starter prompt), `system` (optimiser), `human` |

### 2.4 How big a difference is real

Measured in this project:
- **One run of 6 calls** varies by about ±5 points on its own. v2 scored 87.2 and then 77.7 with the same prompt.
- **Re-scoring the same call** moved single calls by up to 13 points, while the free-tier judge was falling back
  between two models.
- **Cost** per run varies by about ±15%, because calls differ in length and number of turns.

So:
- don't read anything into a gap of under ~5 between two single runs;
- compare *pooled* numbers (n=2 or more);
- for one scenario, look at the calls themselves, not just the score.

That's why the quality gate asks for +5 and a confirmation run.

### 2.5 The gates

| kind | accept if | used for |
|---|---|---|
| `quality` (default) | Δ ≥ +5, no scenario down > 20, no more hard fails per run than the parent | prompt and behaviour changes |
| `cost` (`kind: cost` in the manifest) | cheaper per minute, Δ ≥ −5, no scenario down > 20, no more hard fails | changes meant to save money |

A candidate that passes is tested a second time, and the decision is made again on the average of both runs.

### 2.6 Cost of a call

`call.json` → `usage` holds every `usageMetadata` the Live API sent, unchanged; `cost_usd` is their sum, priced by
`ria/cost.py` at `config/pricing.json`:
- tokens the API itemises by modality are priced at that modality's rate;
- un-itemised prompt and response tokens, thinking and tool-use tokens are priced at the text rate;
- cached tokens are priced at the full rate, because there's no published Live cache price.

Each usage report covers one model turn, not a running total. Recompute any call's cost:

```bash
.venv/bin/python -c "import json,sys; from ria.cost import usage_cost; from ria.config import pricing; \
c=json.load(open(sys.argv[1])); print(usage_cost(c['usage'], pricing()))" recorded_calls/01_honeymoon_details_sent/call.json
```

---

## 3. Where everything lives

| what | file |
|---|---|
| one call: audio, transcript, actions, usage, cost | `runs/<run>/calls/<scenario>__r1/{audio.wav, call.json}` |
| what the simulated caller was told and did | `.../caller.json` |
| judge verdicts: claims, item answers with quotes, votes, which judge model | `.../judge.json` |
| one run's summary | `runs/<run>/summary.md`, `summary.json`, `run.json` (version, prompt hash, redone calls) |
| calls redone for infrastructure reasons, with the reason | `runs/<run>/calls_invalid/*/INVALID.txt` |
| a version: prompt, knowledge pack, settings, what changed and why | `versions/<vid>/{prompt.md, knowledge.md, manifest.yaml, changelog.md}` |
| version history, decisions, notes | `lineages/<lineage>.json` → rendered to `VERSIONS.md` |
| which version `final` and `baseline` mean | `versions/aliases.yaml` |
| optimiser and judge model usage | `lineages/usage/`, `runs/<run>/judge_usage.json` |

---

## 4. Running the improvement loop

### 4.1 What one round does

1. **Evidence.** Collects the current best version's latest training calls: transcripts, judge findings, failed
   items and failed checks.
2. **Propose.** The optimiser model (`config/models.yaml: optimiser`) writes a new prompt and knowledge pack, with a
   diagnosis and a changelog. The proposal is rejected and retried, up to 3 times, if:
   - any number doesn't match `data/` (within ₹100 or 0.2%, or an exact half or double);
   - prompt plus knowledge exceeds 16,000 characters;
   - the prompt hard-codes the lead's name.
3. **Test.** Starts its own agent server on a free port and has a Gemini Live caller make 6 real-time audio calls,
   one per training scenario (`eval/scenarios.yaml`).
4. **Judge.** Runs the checks plus the judge on each call, then writes `summary.md`.
5. **Gate.** Compares against the current best (section 2.5). If the candidate passes, it runs a confirmation and
   decides again on the average.
6. **Record.** Writes `versions/<vid>/`, `lineages/<lineage>.json` and `VERSIONS.md`. An accepted version becomes
   the parent of the next round.

The loop stops after `--rounds` or `--patience` rejected rounds in a row (default 2). Then the best version runs the
3 held-out scenarios.

**What the loop does and doesn't automate.** Quality rounds are fully automatic: propose, test, judge, gate,
record. Cost changes are not proposed by the loop; you write them as a version with `kind: cost` and run
`./improve.sh --candidate <vid>` (section 5 shows how v7 was made this way). In this project, v2 came from the loop;
v5, v6 and v7 were written by hand and went through the same gate.

### 4.2 Run it from the starter prompt

```bash
./improve.sh --rounds 3 --lineage yours
```

- **A new lineage starts from v1**, the starter prompt unchanged, and evaluates it first.
- **New versions** are named after the lineage: `yours-v2`, `yours-v3`, … (lineage `main` uses v8, v9, …).
- **It runs unattended.** Progress shows in the terminal; to keep a log:
  `./improve.sh --rounds 3 --lineage yours 2>&1 | tee runs/yours.log`.
- **It never moves `final`.** Only lineage `main` does, unless you pass `--set-final`.
- **Read the outcome:**
  - in the terminal: `== vN: accepted|rejected (Δ …) reasons`;
  - in `VERSIONS.md`, under "Lineage `yours`";
  - in `versions/vN/changelog.md`, for what the optimiser changed and why.

**Time and free-tier quota:**

| | time | quota |
|---|---|---|
| one test run (6 calls + judge) | 15–20 min | ~18 judge requests (500/day) |
| baseline at the start of a new lineage | 15–20 min | ~18 judge requests |
| one round (rejected / accepted with confirmation) | 20 / 40 min | +1–3 optimiser requests (20/day per model) |
| 3 rounds | ~1.5–2.5 h | ~100 judge, ≤ 9 optimiser requests |

Calls run one at a time because Live allows 65K tokens per minute on the free tier. More concurrency
(`eval.run --concurrency 2`) works on a paid key.

### 4.3 Other ways in

| goal | command |
|---|---|
| continue the main lineage | `./improve.sh --rounds 2` |
| test a version you wrote by hand | create `versions/v8/` (copy a version; set `author: human`, `parent: v7`), then `./improve.sh --candidate v8` |
| test a cost change | as above with `kind: cost` in `manifest.yaml` |
| a second run for an accepted version | `./improve.sh --confirm v7` |
| redo a call that failed for infrastructure reasons | `./improve.sh --redo v7:budget_ceiling` (recorded as redone) |
| gate a version from a run that already finished | `./improve.sh --candidate v8 --use-run runs/main_v8_train` |
| evaluate without gating | `.venv/bin/python -m eval.run --version v8 --split train` (or `heldout`, `all`; `--only scen1,scen2`) |
| re-score stored calls | `.venv/bin/python -m eval.run --rejudge runs/<dir>` (re-scores every call in the run) |

Manifest options (`versions/<vid>/manifest.yaml`):
- `prompt`, `knowledge` (a list of files), `parent`, `author`, `kind`;
- `voice`, `temperature`, `opening_cue`;
- `thinking_level` (`gemini-4-live` rejects `thinking_budget`);
- `context_compression: {trigger_tokens, target_tokens}`.

### 4.4 Promote or roll back the final agent

`final` and `baseline` are names in `versions/aliases.yaml`. The loop updates `final` on lineage `main`. To roll
back by hand, edit the line (`final: v2`) and restart `run_agent.sh`.

### 4.5 When things go wrong

| symptom | what happens / what to do |
|---|---|
| `... failed (503), trying next model` | the free-tier judge is overloaded; the fallback model judges, and `judge.json` records which |
| `daily quota exhausted, falling back` | that model is used up for today; the chain moves on, so wait for the reset (midnight Pacific) if all are |
| `call X INVALID (...): moved to calls_invalid, redoing once` | infrastructure failure (no log, or the caller never spoke); the call is redone automatically |
| `Live silent for 8s with a reply due: forcing a resume` | Live stalled mid-call; the session is resumed and Ria apologises for the line |
| `timed out during opening handshake` | Live caller connection failed; the call is marked invalid and redone |
| `judge failed: ...` on one call | the run is summarised without it; run `--rejudge runs/<dir>`, then `--candidate vN --use-run runs/<dir>` |
| `agent_notes` in `call.json` has `end_refused` / `payment_link_readback` / `blocked_action` | the server stopped an ending without its promised action, held a link for read-back, or refused an invalid action; see `reason` |

---

## 5. Worked example: how v7 was made and decided

1. **Measure.** v2's usage reports showed the system instruction billed about twice per turn, and the probe
   (`scripts/cost_probe.py`) ruled out thinking and transcription as cost drivers.
2. **Change one thing.** `versions/v7/`: v2's prompt byte for byte, with the knowledge pack cut from 10.3K to 4.4K
   characters (`kind: cost`, `author: human`, `parent: v2`).
3. **Run.** `./improve.sh --candidate v7`:
   - screening run: passed the cost gate;
   - automatic confirmation run: pooled quality 84.8 vs 82.5, cost $0.0630 vs $0.0774 (−19%), accepted, so `final`
     became v7.
4. **Check generalisation.** `eval.run --version v7 --split heldout`: 81.7, against v2's 75.6.
5. **Read the calls, not just the score.** The read-back and privacy findings in `NOTES.md` came from transcripts,
   not from the numbers.
