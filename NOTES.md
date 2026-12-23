# NOTES

## How it works, and why

**Agent.** One Gemini Live session per call (`gemini-4-live`, audio in/out) behind the INTERFACE.md server. The
system instruction is the prompt, a compact knowledge pack distilled from `data/`, and the sanitised lead. Anything
that must never go wrong is enforced in code, not asked for in the prompt: payment-link sanity checks plus a
read-back (no link until Ria has said its amounts and the customer answered), no "booked" or "details sent"
ending without the matching action, no sales actions after
do-not-call, silent-caller and dead-line handling, a 12-minute cap, an audio-flood guard, and resumption when Live
drops, sends `go_away` or silently stalls.

**Improvement system.** Every claimed improvement has to survive the test a reviewer would run:
- *Real calls.* A Gemini Live "customer" dials the agent server through INTERFACE.md in real time, so turn-taking,
  barge-in, latency and transcription errors are part of the test.
- *Frozen scenarios.* 6 training (the optimiser sees them), 3 held-out (a different lead, a prompt injector, the
  lead's father answering).
- *A judge built by iteration* (`eval/README.md`): a 31-item yes/no checklist, 3 votes, a turn-by-turn list of
  Ria's claims checked against the data, and code deciding anything the logs can answer.
- *A gate that assumes noise.* +5 on training quality, no scenario down > 20, no new hard failure, and a
  confirmation run decided on the average. Cost changes have their own gate: cheaper, quality within 5.
- *System and human through the same door.* The optimiser and I both write versions; both get the same test and
  gate, and `VERSIONS.md` says who wrote what.

**Result.** Baseline 66.1 training / 53.8 held-out at $0.0631/min → final (v7) 84.8 / 81.7 at $0.0630/min.

**Who made what.**

| version | author | how it came about | decision |
|---|---|---|---|
| v2 | system | first optimiser proposal from v1's calls | accepted, +16.4 (the quality gain; v7's later +2.3 is within noise) |
| v3, v4 | system | next optimiser proposals | rejected; the loop stopped (patience 2) |
| v5, v6 | me | prompt rewrites after listening to v2's calls | rejected (−3.1, −3.7) |
| v7 | me | cost change: v2's prompt, knowledge pack −57% | accepted on the cost gate (−19% $/min) |

So the system produced the quality improvement on its own; the cost reduction was my decision, made from the usage
data, and only *tested* by the system. The optimiser's instructions are about call quality and say nothing about
cost, so a reviewer running the loop from the starter prompt gets a quality climb but no cost round.

## What I heard in the calls

- **Baseline:** generic, pitches before asking who's going or why, invents details.
- **v2 (system):** discovery and honest pricing, but a 15 s opening monologue; one 42 s turn reading out two
  packages and the taxes; "4-star hotels" the data doesn't support (the knowledge pack carried the lead's builder
  hotels and she mixed them up with the package); veg meals "noted" on a breakfast-only package; a 6-night
  package sold against a 7-night trip without a word.
- **v5 (me):** a 7 s opening that asks permission, 5–18 s turns, stays in the caller's Hinglish. But she sent a
  payment link for ₹6,10,000 right after quoting ₹6,84,000, without saying the amount due now. Neither the
  judge nor my checks caught it, because the link matched *a* real price. That became the read-back rule.
- **v6 (me) with a rude caller:** one apology, one WhatsApp offer, goodbye in 50 s, where v5 had asked "who's
  travelling" of someone who'd just called her an idiot. The judge scored the better call lower (see below).
- **Live itself:** once the session stopped mid-word: no error, no `go_away`. That's now detected and resumed.
- **Final (v7), known gaps:** when the father answers, she refuses price and details twice, but her opening has
  already named the destination. In the final check she ended a call as "booked" after saying "I'll send the link
  now" without ever sending it; the server now refuses such an ending once and tells her what's missing (same for
  WhatsApp and callbacks). My first read-back made things worse: it held a link Ria had *already* read back, so
  the customer left without it. It now recognises amounts she has already said.

## What didn't work

- **Prompt-only safety.** "Confirm amounts before sending the link" was in v2 and v5; both ignored it.
- **The optimiser.** It rewrote the whole prompt each round, so fixing one checklist item broke another (v3, v4
  rejected). Its first output also came back collapsed onto one line.
- **My own prompt versions.** v5 and v6 beat v2 on most sales scenarios but were rejected (−3.1, −3.7), for two
  reasons:
  - one run is ±5 points and the gate asks for +5;
  - the judge rewards selling to a hostile caller. Its stop rule fires only on an explicit "stop calling".

  I didn't change the judge mid-experiment. That would mean re-scoring every run with quota I didn't have, and
  changing the ruler after seeing which version it favours.
- **Judge noise is bigger than it looked.** Re-scoring the same 6 v7 calls moved single calls by up to 13 points.
  Part of that came from the free-tier judge model returning 503 all afternoon, so its fallback scored some votes
  (recorded per call). One judge request hung for 25 minutes without a timeout; there is one now.
- **The caller bot hung up the instant it finished speaking**, so its last line never reached the transcript. Fixed,
  and a call with no caller text is now redone once (recorded).

## Where the cost goes

Live re-bills the whole context on every model turn. Shares of v2's cost, from its usage reports:

| | share |
|---|---|
| input the API doesn't itemise by modality | 38% |
| Ria's audio out | 16% |
| prompt + knowledge text | 15% |
| caller audio in | 15% |
| output not itemised | 14% |
| thinking | 2% |

**What the usage reports show:**
- The un-itemised input on the first turn equals the system instruction plus about 2,450 tokens, so the prompt is
  billed about twice on every turn.
- A 4-config probe (`scripts/cost_probe.py`) showed that transcription on/off and thinking level make no difference.
- `gemini-4-live` rejects `thinking_budget` altogether; it takes only a thinking level.

**Shipped (v7).** The knowledge pack went from 10.3K to 4.4K characters, keeping every price, deposit, inclusion and
offer term (numbers re-checked against `data/`). The prompt is v2's, byte for byte. First-turn input fell from
14.5K to 9.8K tokens, and cost from **$0.0774 to $0.0630/min (−19%)** at equal quality (82.5 → 84.8, within noise).

**Measured, not shipped.**
- Context compression: at these call lengths each pass is only 10–15K tokens, so there's little to compress.
- **The next lever:** 16% of model turns re-process the full context several times (barge-ins, noise read as speech,
  a pass after each tool result). Those turns carry **29% of all input tokens**; one turn billed 42K against a
  normal 12K. The fix is to tune Live's activity detection and batch tool calls. It trades against how fast Ria
  yields to a real interruption, so it needs an interruption test set first.

## With another week

- **Fix the judge.**
  - Score de-escalation, not discovery, when a caller is hostile.
  - Check that the payment link matches the total Ria last *said*.
  - Use one paid judge model, then re-score every stored call (they're all kept).
- **More runs per candidate (3).** That lets the gate accept real but smaller gains, like v5's opening.
- **Targeted optimiser edits:** one failing behaviour per round, a diff budget, and the reasons earlier candidates
  were rejected.
- **Make cost a loop stage:** after the quality rounds, have the optimiser propose cost cuts (a smaller knowledge
  pack first) and gate them with the cost gate, so the whole path from starter prompt to final is automatic.
- **Cost:** activity-detection tuning with an interruption test set; a knowledge pack trimmed per lead.
- **Production:**
  - confirm identity before naming the trip;
  - parse Hindi number words in the read-back (today they fall back to a second read-back);
  - alerts on Live stalls and resumptions;
  - a human-handoff path;
  - live pricing.
