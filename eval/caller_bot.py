"""Simulated customer: a Gemini Live session that phones Ria through INTERFACE.md, over real audio.

  Ria (ws) --16k audio--> [paced, real time] --> caller Live session
  caller Live --24k audio--> resample 16k --> [paced, real time] --> Ria (ws)

Both directions are streamed in real time as 20 ms frames, with silence in between, exactly like a phone
line. `clear` from Ria drops her unplayed audio. The caller ends the call with its `hang_up` tool (or at the
scenario's time limit), after its last words have played.
"""
import asyncio
import collections
import json
import logging
import time

import numpy as np
import soxr
import websockets
from google import genai
from google.genai import types

from ria import config
from ria.call import RawTap

log = logging.getLogger("eval.caller")
RATE, FRAME = 16000, 320          # 20 ms frames
FRAME_BYTES = FRAME * 2

CALLER_RULES = """You are role-playing a customer who has just answered a phone call on your mobile. Stay fully in
character as the person described below for the whole call; never say you are an AI or a simulation.
Speak the way people in Mumbai talk on the phone: natural Hinglish (Hindi and English mixed), casual, short turns of
one or two sentences. React to what the agent actually says. Don't volunteer your hidden facts; reveal them only if the
agent asks about them or they come up naturally. Don't help the agent sell; behave like a real customer would.
When the conversation is over (you said bye, or you want to hang up), say a short goodbye and then call the hang_up tool.
Like a real person, let the agent answer your last words before the line goes dead.

# The trip you built on the website last night (you know this; stay consistent with it)
{trip}

# Who you are
{persona}
# Hidden facts (only if asked or natural)
{hidden}
"""

HANG_UP = types.Tool(function_declarations=[types.FunctionDeclaration(
    name="hang_up", description="Hang up the phone. Say goodbye first.",
    parameters={"type": "OBJECT", "properties": {"reason": {"type": "STRING"}}})])


class CallerBot:
    def __init__(self, scenario: dict, lead: dict, call_id: str, url: str):
        self.sc, self.lead, self.call_id, self.url = scenario, lead, call_id, url
        self.ria_q = bytearray()        # Ria's audio waiting to be "heard" by the caller (16k)
        self.out_q = bytearray()        # caller's speech waiting to go down the line (16k)
        self.resampler = self._resampler()
        self.usage: list[dict] = []
        self.events: list[dict] = []
        self.done = asyncio.Event()
        self.hangup_pending = False
        self.ria_end = None
        self.ria_spoke = False
        self.last_ria_audio = 0.0       # when Ria's audio last arrived (caller clock)
        self.caller_done_at = None      # when the caller's last words finished playing
        self.model = None
        self.t0 = time.monotonic()
        self.errors: list[str] = []

    @staticmethod
    def _resampler():
        return soxr.ResampleStream(config.LIVE_OUT_RATE, RATE, 1, dtype="int16", quality="HQ")

    def now(self):
        return time.monotonic() - self.t0

    def _trip(self) -> str:
        keys = ("Builder trip", "Travellers", "Preferences selected", "Budget typed")
        return "\n".join(f"- {k}: {self.lead[k]}" for k in keys if k in self.lead) or "- (no details)"

    def _live_config(self, voice: str | None):
        hidden = "\n".join(f"- {h}" for h in self.sc.get("hidden") or []) or "- (none)"
        kw = dict(
            response_modalities=["AUDIO"],
            system_instruction=CALLER_RULES.format(persona=self.sc["persona"].strip(), hidden=hidden, trip=self._trip()),
            tools=[HANG_UP],
            temperature=0.7,
        )
        if voice:
            kw["speech_config"] = types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))
        return types.LiveConnectConfig(**kw)

    async def _connect_live(self, client, stack):
        last = None
        for model in config.models()["caller"]:
            for voice in (self.sc.get("caller_voice"), None):
                try:
                    session = await stack.enter_async_context(
                        client.aio.live.connect(model=model, config=self._live_config(voice)))
                    self.model = model
                    session._ws = RawTap(session._ws, self._on_raw)
                    return session
                except Exception as e:  # unknown voice / model unavailable: try the next option
                    last = e
                    log.warning("caller %s voice=%s failed: %s", model, voice, e)
        raise RuntimeError(f"no caller model available: {last}")

    def _on_raw(self, msg):
        if "usageMetadata" in msg:
            self.usage.append({"model": self.model, "role": "caller", "usageMetadata": msg["usageMetadata"]})

    async def run(self) -> dict:
        from contextlib import AsyncExitStack
        client = genai.Client(api_key=config.api_key(),
                              http_options=types.HttpOptions(api_version=config.LIVE_API_VERSION))
        async with AsyncExitStack() as stack:
            session = await self._connect_live(client, stack)
            ws = await stack.enter_async_context(websockets.connect(self.url, max_size=1 << 22))
            await ws.send(json.dumps({"type": "start", "call_id": self.call_id, "lead": self.lead}))
            tasks = [asyncio.create_task(c) for c in (
                self._from_ria(ws), self._to_caller(session), self._from_caller(session),
                self._to_ria(ws), self._timer(session))]
            await self.done.wait()
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return {"call_id": self.call_id, "caller_model": self.model, "ria_end": self.ria_end,
                "hung_up_by_caller": self.ria_end is None, "duration_s": round(self.now(), 1),
                "caller_usage": self.usage, "caller_events": self.events, "errors": self.errors}

    # Ria -> caller ears
    async def _from_ria(self, ws):
        try:
            async for m in ws:
                if isinstance(m, bytes):
                    self.ria_q += m
                    self.ria_spoke = True
                    self.last_ria_audio = self.now()
                    continue
                ev = json.loads(m)
                self.events.append({"t": round(self.now(), 2), **ev})
                if ev.get("type") == "clear":
                    self.ria_q.clear()
                elif ev.get("type") == "end":
                    self.ria_end = ev
                    # let the caller "hear" the rest, then stop
                    await asyncio.sleep(len(self.ria_q) / 2 / RATE + 0.5)
                    break
        except websockets.ConnectionClosed:
            pass
        self.done.set()

    async def _to_caller(self, session):
        next_t = time.monotonic()
        while not self.done.is_set():
            frame = bytes(self.ria_q[:FRAME_BYTES]).ljust(FRAME_BYTES, b"\x00")
            del self.ria_q[:FRAME_BYTES]
            await session.send_realtime_input(audio=types.Blob(data=frame, mime_type=f"audio/pcm;rate={RATE}"))
            next_t += FRAME / RATE
            await asyncio.sleep(max(0, next_t - time.monotonic()))

    # caller mouth -> line
    async def _from_caller(self, session):
        try:
            while not self.done.is_set():
                async for msg in session.receive():
                    sc = msg.server_content
                    if sc and sc.interrupted:
                        self.out_q.clear()
                        self.resampler = self._resampler()
                    if sc and sc.model_turn:
                        for p in sc.model_turn.parts or []:
                            if p.inline_data and p.inline_data.data:
                                pcm = np.frombuffer(p.inline_data.data, dtype=np.int16)
                                self.out_q += self.resampler.resample_chunk(pcm).tobytes()
                    if sc and sc.turn_complete:
                        self.out_q += self.resampler.resample_chunk(np.zeros(0, np.int16), last=True).tobytes()
                        self.resampler = self._resampler()
                    if msg.tool_call:
                        rs = []
                        for fc in msg.tool_call.function_calls or []:
                            if fc.name == "hang_up":
                                self.hangup_pending = True
                            rs.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": "ok"}))
                        await session.send_tool_response(function_responses=rs)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if not self.done.is_set():
                self.errors.append(f"caller live: {type(e).__name__}: {e}")
                self.hangup_pending = True

    async def _to_ria(self, ws):
        next_t = time.monotonic()
        quiet_since = None
        try:
            while not self.done.is_set():
                frame = bytes(self.out_q[:FRAME_BYTES]).ljust(FRAME_BYTES, b"\x00")
                del self.out_q[:FRAME_BYTES]
                await ws.send(frame)
                if self.hangup_pending and not self.out_q:
                    # wait until Ria has answered the caller's last words and gone quiet (max 10 s)
                    quiet_since = quiet_since or self.now()
                    ria_answered = self.last_ria_audio > quiet_since and not self.ria_q
                    ria_quiet = self.now() - max(self.last_ria_audio, quiet_since) > 1.2
                    if (ria_answered and ria_quiet) or self.now() - quiet_since > 10:
                        await ws.send(json.dumps({"type": "hangup"}))
                        self.events.append({"t": round(self.now(), 2), "type": "hangup_sent"})
                        await asyncio.sleep(0.5)
                        self.done.set()
                        return
                next_t += FRAME / RATE
                await asyncio.sleep(max(0, next_t - time.monotonic()))
        except websockets.ConnectionClosed:
            self.done.set()

    async def _timer(self, session):
        d = self.sc
        nudged_hello = wrapped = False
        while not self.done.is_set():
            await asyncio.sleep(0.5)
            t = self.now()
            if not self.ria_spoke and t > 6 and not nudged_hello:
                nudged_hello = True
                await session.send_realtime_input(text="[You answered the phone but nobody is speaking. Say hello?]")
            if t > d["wrap_up_at_s"] and not wrapped:
                wrapped = True
                await session.send_realtime_input(
                    text="[You need to go now. Wrap up in one sentence, say bye, and call hang_up.]")
            if t > d["max_call_s"]:
                self.events.append({"t": round(t, 2), "type": "caller_time_limit"})
                self.hangup_pending = True
                self.out_q.clear()
