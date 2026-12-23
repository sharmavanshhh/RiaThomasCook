#!/usr/bin/env python3
"""Phase 0 smoke test for the Gemini Live API.

For each model given, opens ONE short Live session (~25 s of streamed audio) and
records every raw usageMetadata message exactly as the server sent it. Answers:
  - does this model work on our key?
  - what do usage reports look like (per turn? running total? per modality)?
  - audio tokens per second of input
  - is streamed silence billed? (phase A = silence only, phase C = silence after a turn)
  - output audio sample rate
Optionally (--concurrency N) opens N sessions of the first model at once,
connect-only, to see whether parallel sessions are allowed.

Usage:
  .venv/bin/python scripts/smoke_live.py gemini-4-live gemini-3.1-flash-live-preview
  .venv/bin/python scripts/smoke_live.py --concurrency 4 gemini-4-live

Writes research/smoke/<model>.json.
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "research" / "smoke"
RATE = 16000
CHUNK_MS = 100
QUESTIONS = [
    "Hello! Can you tell me, in one short sentence, what the capital of France is?",
    "Thanks. And what is the tallest mountain in Switzerland?",
    "Great. Which river flows through Paris?",
]


def load_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        sys.exit("GEMINI_API_KEY not set")
    return key


def make_speech_pcm(text: str) -> bytes:
    """Synthesize a short question with macOS `say` as 16 kHz s16le mono."""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "q.wav"
        subprocess.run(["say", "-o", str(path), "--data-format=LEI16@16000", text], check=True)
        with wave.open(str(path)) as w:
            assert w.getframerate() == RATE and w.getsampwidth() == 2 and w.getnchannels() == 1
            return w.readframes(w.getnframes())


class RawTap:
    """Wraps the SDK's websocket so we see every server message byte-for-byte."""

    def __init__(self, ws, sink):
        self._ws, self._sink = ws, sink

    async def recv(self, *a, **kw):
        raw = await self._ws.recv(*a, **kw)
        try:
            self._sink(json.loads(raw))
        except Exception:
            pass
        return raw

    def __getattr__(self, name):
        return getattr(self._ws, name)


async def stream(session, pcm: bytes, label: str, log: dict):
    """Stream PCM in real time (100 ms chunks)."""
    step = RATE * 2 * CHUNK_MS // 1000
    log["phases"].append({"phase": label, "t": round(time.monotonic() - log["_t0"], 2),
                          "audio_s": round(len(pcm) / (RATE * 2), 2)})
    for i in range(0, len(pcm), step):
        await session.send_realtime_input(audio=types.Blob(data=pcm[i:i + step], mime_type=f"audio/pcm;rate={RATE}"))
        await asyncio.sleep(CHUNK_MS / 1000)


async def run_model(client, model: str) -> dict:
    log = {"model": model, "ok": False, "phases": [], "usage_raw": [], "other_raw_keys": [],
           "transcript_in": "", "transcript_out": "", "out_audio_bytes": 0, "out_mime": None,
           "_t0": time.monotonic()}

    def sink(msg: dict):
        t = round(time.monotonic() - log["_t0"], 2)
        if "usageMetadata" in msg:
            log["usage_raw"].append({"t": t, "phase": log["phases"][-1]["phase"] if log["phases"] else None,
                                     "usageMetadata": msg["usageMetadata"]})
        keys = sorted(k for k in msg if k != "usageMetadata")
        if keys and keys not in log["other_raw_keys"]:
            log["other_raw_keys"].append(keys)

    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction="You are a test assistant. Answer in one short sentence.",
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    speeches = [make_speech_pcm(q) for q in QUESTIONS]
    silence = lambda s: b"\x00\x00" * int(RATE * s)

    try:
        async with client.aio.live.connect(model=model, config=config) as session:
            session._ws = RawTap(session._ws, sink)

            async def reader():
                while True:
                    async for msg in session.receive():
                        sc = msg.server_content
                        if not sc:
                            continue
                        if sc.input_transcription and sc.input_transcription.text:
                            log["transcript_in"] += sc.input_transcription.text
                        if sc.output_transcription and sc.output_transcription.text:
                            log["transcript_out"] += sc.output_transcription.text
                        if sc.model_turn:
                            for p in sc.model_turn.parts or []:
                                if p.inline_data and p.inline_data.data:
                                    log["out_audio_bytes"] += len(p.inline_data.data)
                                    log["out_mime"] = p.inline_data.mime_type

            rtask = asyncio.create_task(reader())
            await stream(session, silence(6), "A_silence_only", log)
            for i, speech in enumerate(speeches, 1):
                await stream(session, speech, f"T{i}_speech", log)
                await stream(session, silence(7), f"T{i}_silence_while_answering", log)
            await stream(session, silence(8), "C_silence_after_last_turn", log)
            await asyncio.sleep(1.5)
            rtask.cancel()
        log["ok"] = True
    except Exception as e:  # report, don't crash: one model failing must not hide the others
        log["error"] = f"{type(e).__name__}: {e}"
    log["duration_s"] = round(time.monotonic() - log.pop("_t0"), 2)
    return log


async def concurrency(client, model: str, n: int) -> dict:
    config = types.LiveConnectConfig(response_modalities=["AUDIO"])

    async def one(i):
        try:
            async with client.aio.live.connect(model=model, config=config):
                await asyncio.sleep(3)
            return "ok"
        except Exception as e:
            return f"{type(e).__name__}: {e}"

    res = await asyncio.gather(*(one(i) for i in range(n)))
    return {"model": model, "requested": n, "results": res}


async def main():
    args = sys.argv[1:]
    n = 0
    if "--concurrency" in args:
        i = args.index("--concurrency")
        n = int(args[i + 1])
        del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    # Live WebSocket endpoint 404s on the SDK default (v1beta) and on v1: only v1alpha works on this key.
    client = genai.Client(api_key=load_key(), http_options=types.HttpOptions(api_version="v1alpha"))
    OUT.mkdir(parents=True, exist_ok=True)

    if n:
        r = await concurrency(client, args[0], n)
        (OUT / f"concurrency_{args[0]}_{n}.json").write_text(json.dumps(r, indent=2))
        print(json.dumps(r, indent=2))
        return

    for model in args:
        r = await run_model(client, model)
        (OUT / f"{model}.json").write_text(json.dumps(r, indent=2))
        print(f"\n### {model}: ok={r['ok']} {r.get('error', '')}")
        print(f"  in:  {r['transcript_in']!r}\n  out: {r['transcript_out']!r}")
        print(f"  out audio: {r['out_audio_bytes']} bytes, {r['out_mime']}; usage reports: {len(r['usage_raw'])}")


if __name__ == "__main__":
    asyncio.run(main())
