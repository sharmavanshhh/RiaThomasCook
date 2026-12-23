# Phase 0: Live API smoke test findings (2026-12-23)

Raw data: `gemini-4-live.json` (3-turn run), `gemini-3.1-flash-live-preview.json` (1-turn run),
`concurrency_gemini-4-live_4.json`. Script: `scripts/smoke_live.py`.

## Connectivity
- The Live WebSocket returns **HTTP 404 on the SDK default (`v1beta`) and on `v1`**; only `api_version="v1alpha"` works.
  Every Live client must set `http_options=types.HttpOptions(api_version="v1alpha")`.
- `gemini-4-live` and `gemini-3.1-flash-live-preview` both work on the free tier.
- 4 concurrent `gemini-4-live` sessions connected fine (connect-only test).
- Output audio is `audio/pcm;rate=24000`, so it must be resampled to 16 kHz for INTERFACE.md.

## Usage reports (`gemini-4-live`)
- **One `usageMetadata` message per model turn**, sent after the turn. Each report is **for that turn only,
  not a running total** (response counts 187 → 254 → 247). Cost of a call = sum over all reports.
- **The whole context is billed again on every turn**: promptTokenCount 2415 → 2809 → 3213. The prompt AUDIO tokens
  grow by (caller speech + Ria's previous audio): 138 → 298 → 461.
- **Silence is not billed**: 6 s of leading silence and 7 s gaps between turns don't show up; T1 audio = 138
  tokens for about 5 s of speech. Audio is about 25–28 tokens per second (input and output).
- **About 2,200 prompt tokens per turn are not assigned to any modality** (2415 total vs 66 TEXT + 138 AUDIO).
  This overhead appears on `gemini-4-live` only (`gemini-3.1-flash-live-preview`: 281 vs 256). It's billed on every turn.
- The response also has tokens not assigned to a modality (187 total vs 69 AUDIO), plus `thoughtsTokenCount` of about 30 per turn
  (thinking is on by default).
- No `cachedContentTokenCount`, so there's no context caching on Live.

## What this means for cost
- Rough cost per turn now (unassigned tokens priced at the text rate, to be on the safe side): about $0.0036, and the largest item
  is the 2.2K unassigned prompt tokens, not the audio.
- Because context is billed again each turn, **cost grows faster than call length**, and our system prompt plus knowledge
  pack is billed on every turn. The main cost levers are therefore: **prompt / knowledge-pack size**,
  **number and length of turns**, **context window compression**, and **thinking budget** (try 0 / low).
- A silence gate saves little on billing (the server already ignores silence), but may still help with latency.
- Open question: how the reviewers price tokens that aren't assigned to a modality. We store the reports unchanged and document
  our rule in the README.

## Rate limits
- `gemini-4-live` free tier allows 65K tokens per minute. A real call (5–8K tokens of prompt per turn, about 6 turns per minute) is about 30–50K tokens per minute,
  so **only about 1–2 Ria calls can run at once on our key**. This limits how many calls the eval runs at a time, not the number of sessions.
- Putting the caller bot on a different model (its own quota) is necessary, not optional.

## Caller-bot concern
- `gemini-3.1-flash-live-preview` heard "capital of **France**" as "capital of **Spain**" on clean TTS audio.
  Keep it as the caller for now (it hears Ria's clean audio), but watch transcripts for caller mishearings.
  If it's a problem, use `gemini-2.5-flash-native-audio-latest`.

## Phase 1 update: first real calls (baseline v1, ~5.6K-token system prompt)
- Each turn bills ~13.8K prompt tokens for a 5.6K-token system prompt: the tokens not assigned to a modality grow
  with the system prompt (~2.2K + about 1× the prompt). The whole lot is billed again on every turn: about $0.010 of input per turn.
- Baseline calls cost about **$0.07–0.09 per minute**, and most of that is input context, not audio.
- `cachedContentTokenCount` (4096 / 8192) appears from turn 2: Live caches context automatically. Google publishes no cache price
  for gemini-4-live, so we price those tokens at the full input rate (the safe choice).
- `send_client_content` as the opening cue gave a silent turn with no audio; `send_realtime_input(text=...)` makes Ria speak first.
- Live's input transcription writes Hinglish caller speech in Devanagari.
