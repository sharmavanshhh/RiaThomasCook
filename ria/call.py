"""One phone call: bridges the caller's WebSocket (INTERFACE.md) to one Gemini Live session."""
import asyncio
import json
import logging
import re
import time
import uuid

import numpy as np
import soxr
from google.genai import types
from websockets.exceptions import ConnectionClosed

from . import config
from .cost import usage_cost
from .prompting import Version, system_prompt
from .recorder import Recorder
from .tools import DECLARATIONS, INTERFACE_ACTIONS

log = logging.getLogger("ria.call")

START_TIMEOUT_S = 10          # caller must send `start` within this
MAX_CALL_S = 12 * 60          # hard stop (Live audio sessions are capped at 15 min)
WRAP_UP_AT_S = 11 * 60        # tell Ria to wrap up
LINE_DEAD_S = 20              # no audio frames at all for this long = line is dead
END_WAIT_TURN_S = 8           # after end_call, wait this long for the goodbye to finish
CALLER_LATE_TEXT_MS = 1500    # caller transcription arriving this soon after a turn closed belongs to it
SILENT_CHECK_MS = 10_000      # caller silent this long after Ria stopped talking: Ria checks the line
SILENT_GIVE_UP_MS = 12_000    # still silent after the check: Ria says she'll try later and ends
SILENT_FORCE_END_MS = 15_000  # ...and if she doesn't, the server ends the call
AUDIO_AHEAD_S = 3.0           # caller audio may run at most this far ahead of real time (flood guard)
MAX_RECONNECTS = 2            # Live session drops / go_away: resume the same session this many times
MAX_PAYMENT_LINKS = 2
LIVE_STALL_S = 8              # Live silent this long while a reply is due: treat the session as stuck, resume it


class _Reconnect(Exception):
    pass


class RawTap:
    """Wraps the SDK's websocket so usageMetadata is captured exactly as the server sent it."""

    def __init__(self, ws, sink):
        self._ws, self._sink = ws, sink

    async def recv(self, *a, **kw):
        raw = await self._ws.recv(*a, **kw)
        try:
            self._sink(json.loads(raw))
        except Exception:  # never let logging break the call
            pass
        return raw

    def __getattr__(self, name):
        return getattr(self._ws, name)


def _clean_id(raw) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]", "_", str(raw or ""))[:64].strip("_")
    return s or f"call_{uuid.uuid4().hex[:12]}"


def _norm_args(args: dict) -> dict:
    """Live returns JSON numbers as floats; send integers as integers."""
    return {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in (args or {}).items()}


_LAKH = r"(?:lakh|lac|lakhs|लाख)"
_THOU = r"(?:thousand|hazaar|hazar|hajar|हज़ार|हजार|k)"


def _close(x: int, y: int) -> bool:
    return abs(x - y) <= max(1000, 0.01 * y)


def spoken_amounts(text: str) -> list[int]:
    """Rupee amounts in a transcript line: '6,10,000', '610000', 'Rs 2,24,000', '6 lakh 10 thousand',
    '6 lakh 10,000', '6.1 lakh', '2 लाख 24 हज़ार'. Hindi number words aren't parsed (the read-back then applies)."""
    t = text.lower().replace("₹", " ").replace("rs.", " ").replace("rs ", " ")
    out = []
    for m in re.finditer(rf"(\d+(?:\.\d+)?)\s*{_LAKH}(?:\s*(?:and\s*)?(\d[\d,]*)\s*({_THOU})?)?", t):
        v = float(m.group(1)) * 100_000
        if m.group(2):
            rest = int(m.group(2).replace(",", ""))
            v += rest * 1000 if m.group(3) or rest < 1000 else rest
        out.append(int(v))
    for m in re.finditer(r"\d[\d,]{3,}", t):
        n = int(m.group().replace(",", ""))
        if n >= 1000:
            out.append(n)
    return out


def validate_payment_link(a: dict, already_sent: int) -> str | None:
    """Sanity rules for a payment link, independent of any one price list (leads and packages differ)."""
    import datetime as dt
    if already_sent >= MAX_PAYMENT_LINKS:
        return f"at most {MAX_PAYMENT_LINKS} payment links per call"
    try:
        now_, total, trav = int(a["amount_now_inr"]), int(a["total_trip_inr"]), int(a["travellers"])
        dep = dt.date.fromisoformat(str(a["departure_date"]))
        name = str(a["package_name"]).strip()
    except (KeyError, TypeError, ValueError) as e:
        return f"missing or malformed argument ({e}); departure_date must be YYYY-MM-DD and amounts whole rupees"
    if not name:
        return "package_name is empty"
    if not 1 <= trav <= 12:
        return "travellers must be between 1 and 12"
    if not 0 < now_ <= total:
        return "amount_now_inr must be more than 0 and not more than total_trip_inr"
    if not 50_000 <= total / trav <= 10_00_000:
        return "total per traveller is outside any real package price; quote only prices from the package information"
    if now_ < 0.05 * total:
        return "amount due now is below any real deposit; use the deposit from the package information"
    today = dt.date.today()
    if not today < dep <= today + dt.timedelta(days=730):
        return "departure_date must be a future date within two years"
    return None


class Call:
    def __init__(self, ws, version: Version, version_name: str, client, model: str):
        self.ws, self.version, self.version_name, self.client, self.model = ws, version, version_name, client, model
        self.t0 = time.monotonic()  # "the moment the call connected" = WebSocket accepted
        self.call_id = None
        self.lead: dict = {}
        self.rec = Recorder()
        self.events: list[dict] = []
        self.agent_notes: list[dict] = []
        self.end_refused = False
        self.transcript: list[dict] = []
        self.usage: list[dict] = []
        self.errors: list[str] = []
        self.session = None
        self.caller_turn: dict | None = None
        self.last_caller_entry: dict | None = None
        self.last_caller_closed_ms = -1e9
        self.agent_turn: dict | None = None
        self.boundary_ms = 0.0     # where the next caller turn may start (end of previous caller turn)
        self.resampler = self._new_resampler()
        self.done = asyncio.Event()
        self.turn_done = asyncio.Event()
        self.ending = False
        self.goodbye_pending_turn = False
        self.goodbye_done = False
        self.audio_in_turn = False
        self.goodbye_evt = asyncio.Event()
        self.end_sent = False
        self.outcome: str | None = None
        self.ended_by: str | None = None
        self.last_frame = time.monotonic()
        self.first_frame = None
        self.audio_in_s = 0.0
        self.audio_dropped_s = 0.0
        self.resume_handle = None
        self.reconnects = 0
        self.session_cm = None
        self.session_ready = asyncio.Event()
        self.dnc_marked = False
        self.payment_links = 0
        self.readback = None
        self.last_live = time.monotonic()
        self.stalled = False
        self.silence_stage = 0
        self.silence_stage_at = 0.0

    # ------------------------------------------------------------------ helpers
    def now_ms(self) -> float:
        return (time.monotonic() - self.t0) * 1000

    @staticmethod
    def _new_resampler():
        return soxr.ResampleStream(config.LIVE_OUT_RATE, config.IN_RATE, 1, dtype="int16", quality="HQ")

    def _event(self, direction: str, msg: dict):
        """Wire messages (caller_to_agent / agent_to_caller) go to `events`, exactly as INTERFACE.md defines it;
        the server's own notes (blocked action, payment-link read-back, session resumed) go to `agent_notes`."""
        if direction in ("caller_to_agent", "agent_to_caller"):
            self.events.append({"t_ms": round(self.now_ms()), "direction": direction, "message": msg})
        else:
            self.agent_notes.append({"t_ms": round(self.now_ms()), "kind": direction, **msg})

    async def send_json(self, msg: dict):
        self._event("agent_to_caller", msg)
        try:
            await self.ws.send(json.dumps(msg))
        except ConnectionClosed:
            self._finish("caller_disconnected", by="caller")

    async def _send_audio(self, pcm: np.ndarray):
        if not len(pcm):
            return
        s, e = self.rec.agent(pcm, self.now_ms())
        if self.agent_turn is not None:
            self.agent_turn.setdefault("start_ms", s)
            self.agent_turn["end_ms"] = e
        try:
            await self.ws.send(pcm.tobytes())
        except ConnectionClosed:
            self._finish("caller_disconnected", by="caller")

    def _finish(self, outcome: str, by: str):
        if self.outcome is None:
            self.outcome = outcome
        if self.ended_by is None:
            self.ended_by = by
        self.done.set()

    def _on_raw(self, msg: dict):
        if "usageMetadata" in msg:
            self.usage.append({"model": self.model, "api": "live.BidiGenerateContent",
                               "received_ms": round(self.now_ms()), "usageMetadata": msg["usageMetadata"]})

    # ------------------------------------------------------------------ lifecycle
    async def run(self):
        try:
            start = await self._wait_start()
        except (asyncio.TimeoutError, ConnectionClosed, ValueError) as e:
            log.warning("no valid start message: %s", e)
            await self._close()
            return
        self.call_id = _clean_id(start.get("call_id"))
        self.lead = start.get("lead") if isinstance(start.get("lead"), dict) else {}
        log.info("[%s] call started, version=%s model=%s", self.call_id, self.version.vid, self.model)

        try:
            await self._open_session()
            # Outbound call: Ria speaks first. (send_client_content produced a silent non-audio turn on
            # gemini-4-live; realtime text input is treated like a user turn and gets a spoken answer.)
            await self.session.send_realtime_input(text=self.version.opening_cue)
            tasks = [asyncio.create_task(c) for c in (self._caller_pump(), self._live_pump(), self._watchdog())]
            await self.done.wait()
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        except Exception as e:
            log.exception("[%s] call failed", self.call_id)
            self.errors.append(f"{type(e).__name__}: {e}")
            self._finish("agent_error", by="agent")
        finally:
            await self._close_session()
            if self.ended_by != "caller" and not self.end_sent:
                self.end_sent = True
                await self.send_json({"type": "end", "outcome": self.outcome or "other"})
            await self._close()
            self._write_log()

    async def _open_session(self):
        """Connect (or resume) the Live session. Resumption keeps Ria's context across a dropped connection."""
        self.session_ready.clear()
        cm = self.client.aio.live.connect(model=self.model, config=self._live_config())
        session = await cm.__aenter__()
        session._ws = RawTap(session._ws, self._on_raw)
        self.session_cm, self.session = cm, session
        self.session_ready.set()

    async def _close_session(self):
        cm, self.session_cm = self.session_cm, None
        self.session_ready.clear()
        if cm is not None:
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass

    async def _wait_start(self) -> dict:
        async def first_start():
            async for msg in self.ws:
                if isinstance(msg, str):
                    m = json.loads(msg)
                    self._event("caller_to_agent", m)
                    if isinstance(m, dict) and m.get("type") == "start":
                        return m
            raise ConnectionClosed(None, None)
        return await asyncio.wait_for(first_start(), START_TIMEOUT_S)

    async def _close(self):
        try:
            await self.ws.close()
        except Exception:
            pass

    def _live_config(self) -> types.LiveConnectConfig:
        v = self.version
        kw = dict(
            response_modalities=["AUDIO"],
            system_instruction=system_prompt(v, self.lead),
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in DECLARATIONS])],
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=types.SessionResumptionConfig(handle=self.resume_handle),
        )
        if v.voice:
            kw["speech_config"] = types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=v.voice)))
        if v.thinking_budget is not None:
            kw["thinking_config"] = types.ThinkingConfig(thinking_budget=v.thinking_budget)
        if v.temperature is not None:
            kw["temperature"] = v.temperature
        if v.extra.get("thinking_level"):   # gemini-4-live takes a level, not a budget
            kw["thinking_config"] = types.ThinkingConfig(thinking_level=v.extra["thinking_level"])
        cc = v.extra.get("context_compression")
        if cc:   # sliding window: once the context passes trigger_tokens, the oldest turns are dropped to target_tokens
            kw["context_window_compression"] = types.ContextWindowCompressionConfig(
                trigger_tokens=int(cc["trigger_tokens"]),
                sliding_window=types.SlidingWindow(target_tokens=int(cc["target_tokens"])))
        return types.LiveConnectConfig(**kw)

    # ------------------------------------------------------------------ caller -> Live
    async def _caller_pump(self):
        try:
            async for msg in self.ws:
                if isinstance(msg, bytes):
                    self.last_frame = time.monotonic()
                    pcm = msg[: len(msg) // 2 * 2]
                    # Flood guard: a caller can't stream faster than real time (that would just burn tokens).
                    self.first_frame = self.first_frame or time.monotonic()
                    dur = len(pcm) / 2 / config.IN_RATE
                    if self.audio_in_s + dur > time.monotonic() - self.first_frame + AUDIO_AHEAD_S:
                        if self.audio_dropped_s == 0:
                            log.warning("[%s] caller audio faster than real time: dropping excess", self.call_id)
                        self.audio_dropped_s += dur
                        continue
                    self.audio_in_s += dur
                    self.rec.caller(pcm, self.now_ms())
                    if pcm and not self.ending and self.session_ready.is_set():
                        try:
                            await self.session.send_realtime_input(
                                audio=types.Blob(data=pcm, mime_type=f"audio/pcm;rate={config.IN_RATE}"))
                        except Exception:
                            pass   # session is reconnecting; the live pump handles it
                    continue
                try:
                    m = json.loads(msg)
                except json.JSONDecodeError:
                    continue
                self._event("caller_to_agent", m)
                if isinstance(m, dict) and m.get("type") == "hangup":
                    self._finish("caller_hung_up", by="caller")
                    return
        except ConnectionClosed:
            pass
        self._finish("caller_disconnected", by="caller")

    # ------------------------------------------------------------------ Live -> caller
    async def _live_pump(self):
        while not self.done.is_set():
            try:
                while not self.done.is_set():
                    async for msg in self.session.receive():
                        await self._on_live(msg)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                if self.done.is_set():
                    return
                planned = isinstance(e, _Reconnect)
                reason = "go_away" if planned else f"{type(e).__name__}: {e}"
                if self.resume_handle and self.reconnects < MAX_RECONNECTS:
                    self.reconnects += 1
                    log.warning("[%s] live session lost (%s): resuming (%d/%d)", self.call_id, reason,
                                self.reconnects, MAX_RECONNECTS)
                    self._event("session_resumed", {"reason": reason})
                    await self._close_session()
                    try:
                        await self._open_session()
                        if self.stalled:
                            self.stalled = False
                            self.last_live = time.monotonic()
                            if self.agent_turn is not None:
                                self._close_agent_turn()
                            await self.session.send_realtime_input(text=(
                                "[System: the line dropped for a moment. Briefly say sorry, the line broke, "
                                "and continue from where you were.]"))
                        continue
                    except Exception as e2:
                        reason = f"resume failed: {type(e2).__name__}: {e2}"
                log.error("[%s] live session error: %s", self.call_id, reason)
                self.errors.append(f"live: {reason}")
                self._finish("agent_error", by="agent")
                return

    async def _on_live(self, msg: types.LiveServerMessage):
        self.last_live = time.monotonic()
        upd = msg.session_resumption_update
        if upd and upd.resumable and upd.new_handle:
            self.resume_handle = upd.new_handle
        if msg.go_away:
            log.warning("[%s] go_away: %s", self.call_id, msg.go_away)
            if self.resume_handle:
                raise _Reconnect()
        if msg.tool_call:
            await self._on_tool_call(msg.tool_call)
        sc = msg.server_content
        if not sc:
            return
        if sc.interrupted:
            await self._on_interrupted()
        if sc.input_transcription and sc.input_transcription.text:
            self._caller_text(sc.input_transcription.text)
        if sc.model_turn:
            for part in sc.model_turn.parts or []:
                if part.inline_data and part.inline_data.data and (part.inline_data.mime_type or "").startswith("audio/"):
                    if self.ending and self.goodbye_done:
                        continue   # the model starts talking again after end_call's tool response: don't play it
                    self._open_agent_turn()
                    self.audio_in_turn = True
                    pcm = np.frombuffer(part.inline_data.data, dtype=np.int16)
                    await self._send_audio(self.resampler.resample_chunk(pcm))
        if sc.output_transcription and sc.output_transcription.text:
            if self.ending and self.goodbye_done:
                return
            self._open_agent_turn()
            self.agent_turn["text"] += sc.output_transcription.text
        if sc.turn_complete:
            await self._agent_turn_complete()

    # ------------------------------------------------------------------ transcript turns
    def _caller_text(self, text: str):
        now = self.now_ms()
        if self.caller_turn is None and self.last_caller_entry and now - self.last_caller_closed_ms < CALLER_LATE_TEXT_MS:
            self.last_caller_entry["text"] += text   # transcription lagged behind the turn change
            return
        if self.caller_turn is None:
            self.caller_turn = {"role": "caller", "text": "", "_first_ms": now}
        self.caller_turn["text"] += text
        self.caller_turn["_last_ms"] = now

    def _close_caller_turn(self):
        t = self.caller_turn
        if t is None:
            return
        now = self.now_ms()
        span = self.rec.caller_speech_between(self.boundary_ms, now)
        start, end = span if span else (t["_first_ms"], t.get("_last_ms", now))
        entry = {"role": "caller", "text": t["text"].strip(), "start_ms": round(start), "end_ms": round(end)}
        self.transcript.append(entry)
        self.last_caller_entry, self.last_caller_closed_ms = entry, now
        self.boundary_ms = end
        self.caller_turn = None

    def _open_agent_turn(self):
        if self.agent_turn is None:
            self._close_caller_turn()
            self.agent_turn = {"role": "agent", "text": ""}

    def _close_agent_turn(self, interrupted_at: int | None = None):
        t = self.agent_turn
        if t is None:
            return
        self.agent_turn = None
        now = round(self.now_ms())
        start = t.get("start_ms", now)
        end = t.get("end_ms", start)
        entry = {"role": "agent", "text": t["text"].strip(), "start_ms": start, "end_ms": end}
        if interrupted_at is not None:
            entry["end_ms"] = max(start, min(end, interrupted_at))
            entry["interrupted"] = True
        if entry["text"] or "start_ms" in t:
            self.transcript.append(entry)
        self.boundary_ms = max(self.boundary_ms, entry["start_ms"])

    async def _agent_turn_complete(self):
        if self.ending and self.goodbye_pending_turn and self.audio_in_turn:
            self.goodbye_done = True   # the turn that carried the goodbye is complete
            self.goodbye_evt.set()
        self.audio_in_turn = False
        await self._send_audio(self.resampler.resample_chunk(np.zeros(0, dtype=np.int16), last=True))
        self.resampler = self._new_resampler()
        self._close_agent_turn()
        self.turn_done.set()

    async def _on_interrupted(self):
        now = self.now_ms()
        if self.rec.playback_end_ms() > now or self.agent_turn is not None:
            await self.send_json({"type": "clear"})
            cut = self.rec.clear(now)
            if self.agent_turn is not None:
                self._close_agent_turn(interrupted_at=cut)
            else:
                for e in reversed(self.transcript):
                    if e["role"] == "agent":
                        if e["end_ms"] > cut:
                            e["end_ms"], e["interrupted"] = max(e["start_ms"], cut), True
                        break
        self.resampler = self._new_resampler()

    # ------------------------------------------------------------------ tools
    async def _on_tool_call(self, tool_call):
        responses = []
        for fc in tool_call.function_calls or []:
            args = _norm_args(dict(fc.args or {}))
            log.info("[%s] tool %s %s", self.call_id, fc.name, args)
            if fc.name == "end_call":
                outcome = str(args.get("outcome") or "other")
                missing = self._unkept_promise(outcome)
                if missing:
                    self._event("end_refused", {"outcome": outcome, "missing_action": missing})
                    responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response={
                        "result": "not_ended",
                        "reason": f"outcome '{outcome}' but {missing} was never called on this call. If the customer "
                                  f"agreed to it, call {missing} now (it may say the payment link needs a read-back "
                                  f"first: do that), then end the call. If they didn't agree, end with the outcome "
                                  f"that actually happened."}))
                    continue
                responses.append(types.FunctionResponse(id=fc.id, name=fc.name,
                                                        response={"result": "ok, the line will close after you finish speaking"}))
                self._schedule_end(outcome)
                continue
            readback = self._readback_needed(fc.name, args)
            if readback:
                self._event("payment_link_readback", {"args": args})
                responses.append(types.FunctionResponse(id=fc.id, name=fc.name,
                                                        response={"result": "not_sent_yet", "instruction": readback}))
                continue
            problem = self._guard_action(fc.name, args)
            if problem:
                log.warning("[%s] blocked %s: %s", self.call_id, fc.name, problem)
                self._event("blocked_action", {"name": fc.name, "args": args, "reason": problem})
                responses.append(types.FunctionResponse(id=fc.id, name=fc.name,
                                                        response={"result": "rejected", "reason": problem}))
                continue
            await self.send_json({"type": "action", "name": fc.name, "args": args})
            if fc.name == "mark_do_not_call":
                self.dnc_marked = True
            if fc.name == "send_payment_link":
                self.payment_links += 1
            result = "sent" if fc.name in INTERFACE_ACTIONS else "done"
            responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": result}))
        if responses:
            await self.session.send_tool_response(function_responses=responses)

    PROMISED_ACTION = {"booked": "send_payment_link", "details_sent": "send_whatsapp_details",
                       "callback_scheduled": "request_callback"}

    def _unkept_promise(self, outcome: str) -> str | None:
        """Ria ending as booked / details_sent / callback_scheduled without having sent that action is a promise the
        customer never gets. Refuse the hang-up once and say what's missing; a second end_call always goes through."""
        need = self.PROMISED_ACTION.get(outcome)
        if not need or self.end_refused:
            return None
        sent = {e["message"].get("name") for e in self.events if e["message"].get("type") == "action"}
        if need in sent:
            return None
        self.end_refused = True
        return need

    def _figures_already_confirmed(self, args: dict) -> bool:
        """True if one of Ria's turns this call stated both the amount due now and the total (in any common form),
        and the customer spoke after that turn: the read-back already happened, so don't make her repeat it."""
        try:
            now_, total = int(args["amount_now_inr"]), int(args["total_trip_inr"])
        except (KeyError, TypeError, ValueError):
            return False
        heard_after = lambda t0: any(seg[1] > t0 + 300 for seg in self.rec.voiced)
        turns = [t for t in self.transcript if t["role"] == "agent"]
        if self.agent_turn is not None:
            turns.append({**self.agent_turn, "end_ms": self.now_ms()})
        for t in turns:
            said = spoken_amounts(t.get("text", ""))
            if any(_close(x, now_) for x in said) and any(_close(x, total) for x in said) \
                    and heard_after(t.get("start_ms", 0)):
                return True
        return False

    def _readback_needed(self, name: str, args: dict) -> str | None:
        """A payment link goes out only after Ria has read its exact figures to the customer and they answered.
        The first (valid) call is held; the same link is sent when it's requested again after the customer spoke."""
        if name != "send_payment_link" or self._guard_action(name, args):
            return None
        key = json.dumps(args, sort_keys=True)
        if self._figures_already_confirmed(args):
            return None
        held = self.readback
        if held and held[0] == key and any(seg[1] > held[1] + 300 for seg in self.rec.voiced):
            self.readback = None
            return None
        self.readback = (key, self.now_ms())
        return (f"Not sent yet. First read these exact figures to the customer in one short sentence: "
                f"{args.get('package_name')}, departing {args.get('departure_date')}, {args.get('travellers')} travellers, "
                f"Rs {int(args.get('amount_now_inr', 0)):,} to pay now, Rs {int(args.get('total_trip_inr', 0)):,} total trip cost; "
                f"ask if that's right. As soon as they say yes, call send_payment_link again with the same arguments "
                f"BEFORE you say anything else (they may hang up right after saying yes). "
                f"If they want different figures, correct them.")

    def _guard_action(self, name: str, args: dict) -> str | None:
        """Server-side rules the model can't be talked out of. Returns why an action is refused, or None."""
        if self.dnc_marked and name in ("send_payment_link", "send_whatsapp_details", "request_callback"):
            return "the customer asked not to be contacted; no further sales actions on this call"
        if name == "send_payment_link":
            return validate_payment_link(args, self.payment_links)
        return None

    def _schedule_end(self, outcome: str):
        if self.ending:
            return
        self.ending = True
        self.outcome = outcome
        self.turn_done.clear()
        # The goodbye is "done" once a turn that contains audio completes: if Ria is mid-goodbye now, that's this
        # turn; if she called end_call before speaking, it's the next one. Anything after that is not played.
        self.goodbye_pending_turn = True
        asyncio.create_task(self._end_after_goodbye())

    async def _end_after_goodbye(self):
        try:
            await asyncio.wait_for(self.goodbye_evt.wait(), END_WAIT_TURN_S)
        except asyncio.TimeoutError:
            pass
        wait_s = max(0.0, (self.rec.playback_end_ms() - self.now_ms()) / 1000)
        await asyncio.sleep(wait_s + 0.4)  # let the caller hear the goodbye
        if not self.done.is_set():
            self.end_sent = True
            await self.send_json({"type": "end", "outcome": self.outcome})
            self._finish(self.outcome, by="agent")

    # ------------------------------------------------------------------ safety timers
    async def _watchdog(self):
        wrapped = False
        while not self.done.is_set():
            await asyncio.sleep(1)
            el = self.now_ms() / 1000
            if el > WRAP_UP_AT_S and not wrapped:
                wrapped = True
                await self.session.send_realtime_input(
                    text="[System: the call has reached its time limit. Wrap up politely in one or two sentences and end the call.]")
            if el > MAX_CALL_S:
                self._finish("time_limit", by="agent")
            if time.monotonic() - self.last_frame > LINE_DEAD_S:
                self._finish("caller_line_dead", by="agent")
            if self.session_ready.is_set() and await self._stall_check():
                continue
            if self.session_ready.is_set():
                try:
                    await asyncio.wait_for(self._silence_check(), 3)
                except asyncio.TimeoutError:
                    pass

    async def _stall_check(self) -> bool:
        """Seen in testing: Live stopped mid-reply and never sent another message (no error, no go_away).
        If a reply is due (Ria's turn is open, or the caller finished speaking) and Live has been silent for
        LIVE_STALL_S, drop the connection; the live pump resumes the session and Ria is told to carry on."""
        if self.ending or self.stalled:
            return False
        quiet = time.monotonic() - self.last_live
        heard = self.rec.voiced[-1][1] if self.rec.voiced else 0
        caller_waiting = heard and self.now_ms() - heard > LIVE_STALL_S * 1000 and \
            self.now_ms() - quiet * 1000 < heard          # nothing from Live since the caller stopped talking
        if quiet < LIVE_STALL_S or not (self.agent_turn is not None or caller_waiting):
            return False
        log.warning("[%s] Live silent for %.0fs with a reply due: forcing a resume", self.call_id, quiet)
        self.stalled = True
        try:
            await asyncio.wait_for(self.session._ws.close(), 2)
        except Exception:
            pass
        return True

    async def _silence_check(self):
        """Caller says nothing: Ria checks the line, then gives up politely; the server ends it if she doesn't."""
        now = self.now_ms()
        if self.ending or self.agent_turn is not None or self.rec.playback_end_ms() > now:
            return   # Ria is talking
        heard = self.rec.voiced[-1][1] if self.rec.voiced else 0
        if heard > self.silence_stage_at:          # the caller spoke: start over
            self.silence_stage, self.silence_stage_at = 0, heard
        quiet = now - max(heard, self.rec.playback_end_ms(), self.silence_stage_at)
        if self.silence_stage == 0 and quiet > SILENT_CHECK_MS:
            self.silence_stage, self.silence_stage_at = 1, now
            await self.session.send_realtime_input(
                text="[System: the customer hasn't said anything for 10 seconds. Briefly check if they can hear you.]")
        elif self.silence_stage == 1 and quiet > SILENT_GIVE_UP_MS:
            self.silence_stage, self.silence_stage_at = 2, now
            await self.session.send_realtime_input(
                text="[System: still no response. Say you'll try again later, say goodbye, and end the call.]")
        elif self.silence_stage == 2 and quiet > SILENT_FORCE_END_MS:
            self._finish("no_response", by="agent")

    # ------------------------------------------------------------------ call log
    def _write_log(self):
        if not self.call_id:
            return
        if self.caller_turn:
            self._close_caller_turn()
        if self.agent_turn:
            self._close_agent_turn()
        duration_ms = self.now_ms()
        d = config.CALLS_DIR / self.call_id
        n = 2
        while d.exists():
            d = config.CALLS_DIR / f"{self.call_id}-{n}"
            n += 1
        d.mkdir(parents=True)
        self.rec.write_wav(d / "audio.wav", duration_ms)
        cost = usage_cost(self.usage, config.pricing())
        record = {
            "call_id": self.call_id,
            "version": self.version.vid,
            "version_requested": self.version_name,
            "prompt_sha256": self.version.prompt_sha256,
            "duration_s": round(duration_ms / 1000, 2),
            "models": {"agent": self.model},
            "outcome": self.outcome,
            "ended_by": self.ended_by,
            "lead": self.lead,
            "transcript": sorted(self.transcript, key=lambda e: e["start_ms"]),
            "events": self.events,
            "agent_notes": self.agent_notes,
            "usage": self.usage,
            "cost_usd": round(cost, 6),
            "cost_rule": "see ria/cost.py: itemised tokens at modality rate; un-itemised prompt/response and thoughts at TEXT rate",
            "errors": self.errors,
        }
        (d / "call.json").write_text(json.dumps(record, indent=2, ensure_ascii=False))
        log.info("[%s] call logged: %.1fs, outcome=%s, cost=$%.5f, %d usage reports -> %s",
                 self.call_id, duration_ms / 1000, self.outcome, cost, len(self.usage), d)
