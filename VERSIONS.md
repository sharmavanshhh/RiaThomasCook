# Version record

Generated from `lineages/*.json` by the improvement loop (`./improve.sh`). Quality is the 0–100 judge
score on the 6 training scenarios (mean of per-scenario means, pooled over runs); held-out is the 3 scenarios
the optimiser never sees. Cost is from the Live API's own usage reports at Google's paid prices.
Acceptance gate: train quality +5.0 or more, no scenario down more than 20.0,
no new hard-check failures; an accepted candidate is re-run and decided on the average of both runs.
Cost changes (kind `cost`) are gated instead on: cheaper per minute, quality within 5.0,
no scenario down more than the same limit, no new hard failures. Δ is against the parent's pooled quality
at the time of the decision.

## Lineage `main` (current best: **v7**)

| version | parent | author | status | train quality | Δ | held-out | $/min | what changed |
|---|---|---|---|---|---|---|---|---|
| v1 | - | given | baseline | 66.1 (n=2) | - | 53.8 | 0.0631 | starter_prompt.md, unchanged |
| v2 | v1 | system | accepted | 82.5 (n=2) | +16.4 | 75.6 | 0.0774 | v2: enforce discovery-first + builder audit + vivid pitch, exact price/GST/TCS/exclusion disclosures, strict anti-overpromise for offers/rooms/04:40 flight, calm irritation pivot, feminine Hinglish, tool-execution & complete close; trimmed under 16k chars with 100% verbatim data numbers. |
| v3 | v2 | system | rejected | 86.9 (n=1) | -0.3 | - | 0.0757 | Enforced D3/D1/D2 discovery before pitching, H1 budget comparison + within-budget pivot, H3 builder-flaw audit + P2 scene, accurate Form 168 TCS wording, feminine Hindi script guard, C4/S1 closing confirmations, and trimmed prompt+knowledge to ~13k chars. |
| v4 | v2 | system | rejected | 82.0 (n=1) | -5.2 | - | 0.0833 | Fixed D3/H3/D1/D2/P2/H1/H2/A3/V2/C4 failures with structured discovery, mandatory builder-flaw audit + scene, explicit over-budget pivot, exact GST/Form 168 TCS wording, Devanagari feminine guard, and trimmed total well under 16k chars. |
| v5 | v2 | human | rejected | 79.4 (n=1) | -3.1 | - | 0.074 | Human pass on v2: short opening that asks permission, 2-sentence turns, mirror the caller's language, no star ratings or meal promises, say when a package has fewer nights than they built, strict privacy when someone else answers, no repeated tool announcements; lead-specific builder notes removed from the knowledge pack. |
| v6 | v2 | human | rejected | 78.8 (n=1) | -3.7 | - | 0.0734 | v5 plus one fix: an irritated caller gets an apology and one easy offer (WhatsApp), no discovery or pitch; GST/TCS only mentioned alongside a quoted total. |
| v7 | v2 | human | accepted | 84.8 (n=2) | +2.3 (cost gate: -19% $/min) | 81.7 | 0.063 | Same prompt as v2, knowledge pack cut from 10.5K to ~5K characters: kept every price, deposit, inclusion/exclusion and offer term the calls use; dropped package codes, review counts, hotel lists, other departure dates, the builder-trip section (it duplicates the lead) and company trivia. |

- v2: 2026-12-23T14:33:03: redid do_not_call in runs/main_v2_train
- v2: 2026-12-23T14:32: do_not_call redone: the first call was a caller-bot failure (the bot hung up the instant it finished its request, so Ria never got to answer and its words never reached the transcript; kept in runs/main_v2_train/calls_invalid/). Caller bot fixed to wait for Ria's reply before hanging up.
- v2: 2026-12-23T15:52:03: confirmation run -> 82.5 (n=2), accepted
- v3 rejected: train quality -0.3 < +5.0
- v3: 2026-12-23T17:48:16: gated against v2's first run (87.2). v2's confirmation run later brought v2 to 82.5; against that, v3 would be +4.4, still below +5: decision unchanged.
- v4 rejected: train quality -5.2 < +5.0; scenario drop > 20.0: {'abusive_start': -22.0}; hard fails 0.0 -> 1.0
- v4: 2026-12-23T17:48:16: gated against v2's first run (87.2). v2's confirmation run later brought v2 to 82.5; against that, v4 would be -0.5, still below +5: decision unchanged.
- v5 rejected: train quality -3.1 < +5.0; scenario drop > 20.0: {'abusive_start': -32.2}
- v6 rejected: train quality -3.7 < +5.0
- v7: 2026-12-23T17:38:17: confirmation run -> 84.8 (n=2), accepted
- v7: 2026-12-23T17:38:49: run 1 (runs/main_v7_train) was first scored on 5 calls (78.1): the judge returned 504 for do_not_call. `eval.run --rejudge` re-scored all 6 calls (84.1); that second scoring is what the pooled number uses. Same calls, two scorings: per-call differences up to 13.5 points (judge noise, partly a 503-forced mix of judge models).

