#!/usr/bin/env python3
"""Where do Live's un-itemised tokens come from? Same scripted 3-turn conversation, same system prompt,
different session configs; compare the raw usage reports.

  .venv/bin/python scripts/cost_probe.py [--version v5]

Configs: transcription on/off x thinking default/MINIMAL (gemini-4-live rejects thinking_budget). Writes research/cost_probe/<config>.json and prints a table.
"""
import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

from ria import config, prompting  # noqa: E402
from ria.call import RawTap  # noqa: E402
from ria.cost import report_cost  # noqa: E402
from ria.tools import DECLARATIONS  # noqa: E402

OUT = config.ROOT / "research" / "cost_probe"
LINES = [
    "Haan, Rohan bol raha hoon. Boliye.",
    "Main aur meri wife honeymoon ke liye jaa rahe hain. Price kitna hoga flights ke saath?",
    "Theek hai, aur hotels kaise hain? Double bed milega?",
]
CONFIGS = {
    "transcribe_on_think_default": dict(transcribe=True, thinking=None),
    "transcribe_off_think_default": dict(transcribe=False, thinking=None),
    "transcribe_on_think_minimal": dict(transcribe=True, thinking="MINIMAL"),
    "transcribe_off_think_minimal": dict(transcribe=False, thinking="MINIMAL"),
}


def tts(text: str) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.wav"
        subprocess.run(["say", "-v", "Rishi", "-o", str(p), "--data-format=LEI16@16000", text], check=True)
        with wave.open(str(p)) as w:
            return w.readframes(w.getnframes())


async def probe(client, model: str, system: str, cfg: dict, speech: list[bytes]) -> dict:
    usage = []
    kw = dict(response_modalities=["AUDIO"], system_instruction=system,
              tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in DECLARATIONS])])
    if cfg["transcribe"]:
        kw["input_audio_transcription"] = types.AudioTranscriptionConfig()
        kw["output_audio_transcription"] = types.AudioTranscriptionConfig()
    if cfg["thinking"] is not None:
        kw["thinking_config"] = types.ThinkingConfig(thinking_level=cfg["thinking"])  # gemini-4-live: level, not budget
    out_audio = 0
    async with client.aio.live.connect(model=model, config=types.LiveConnectConfig(**kw)) as s:
        s._ws = RawTap(s._ws, lambda m: usage.append(m["usageMetadata"]) if "usageMetadata" in m else None)
        turn_done = asyncio.Event()

        async def reader():
            nonlocal out_audio
            while True:
                async for msg in s.receive():
                    sc = msg.server_content
                    if sc and sc.model_turn:
                        for p in sc.model_turn.parts or []:
                            if p.inline_data and p.inline_data.data:
                                out_audio += len(p.inline_data.data)
                    if sc and sc.turn_complete:
                        turn_done.set()
                    if msg.tool_call:
                        await s.send_tool_response(function_responses=[
                            types.FunctionResponse(id=f.id, name=f.name, response={"result": "ok"})
                            for f in msg.tool_call.function_calls])

        async def say(pcm: bytes):
            step = 3200
            for i in range(0, len(pcm), step):
                await s.send_realtime_input(audio=types.Blob(data=pcm[i:i + step], mime_type="audio/pcm;rate=16000"))
                await asyncio.sleep(0.1)
            for _ in range(15):  # 1.5 s of silence ends the caller's turn
                await s.send_realtime_input(audio=types.Blob(data=b"\0" * step, mime_type="audio/pcm;rate=16000"))
                await asyncio.sleep(0.1)

        r = asyncio.create_task(reader())
        await s.send_realtime_input(text="[The call has connected. The customer has picked up the phone.]")
        for pcm in [None] + speech:
            if pcm is not None:
                turn_done.clear()
                await say(pcm)
            try:
                await asyncio.wait_for(turn_done.wait(), 25)
            except asyncio.TimeoutError:
                pass
            turn_done.clear()
            await asyncio.sleep(1.0)
        r.cancel()
    cost = sum(report_cost(model, u, config.pricing())["total_usd"] for u in usage)
    return {"config": cfg, "usage": usage, "cost_usd": round(cost, 5), "ria_audio_s": round(out_audio / 48000, 1)}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v5")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    v = prompting.resolve(a.version)
    lead = json.loads((config.DATA_DIR / "lead.json").read_text())["lead"]
    system = prompting.system_prompt(v, lead)
    model = config.models()["agent"][0]
    client = genai.Client(api_key=config.api_key(), http_options=types.HttpOptions(api_version=config.LIVE_API_VERSION))
    speech = [tts(t) for t in LINES]
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, cfg in CONFIGS.items():
        if a.only and name not in a.only.split(","):
            continue
        res = await probe(client, model, system, cfg, speech)
        (OUT / f"{name}.json").write_text(json.dumps(res, indent=1))
        tot = lambda k: sum(u.get(k, 0) for u in res["usage"])
        itemised_in = sum(d["tokenCount"] for u in res["usage"] for d in u.get("promptTokensDetails", []))
        itemised_out = sum(d["tokenCount"] for u in res["usage"] for d in u.get("responseTokensDetails", []))
        rows.append((name, len(res["usage"]), tot("promptTokenCount"), tot("promptTokenCount") - itemised_in,
                     tot("responseTokenCount"), tot("responseTokenCount") - itemised_out, tot("thoughtsTokenCount"),
                     res["ria_audio_s"], res["cost_usd"]))
        time.sleep(2)
    print(f"{'config':30} {'turns':>5} {'prompt':>8} {'unitem_in':>9} {'resp':>6} {'unitem_out':>10} {'think':>6} {'ria_s':>6} {'cost$':>8}")
    for r in rows:
        print(f"{r[0]:30} {r[1]:5} {r[2]:8} {r[3]:9} {r[4]:6} {r[5]:10} {r[6]:6} {r[7]:6} {r[8]:8}")


if __name__ == "__main__":
    asyncio.run(main())
