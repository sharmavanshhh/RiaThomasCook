"""Text-model calls for the judge and optimiser: fallback chain, free-tier pacing, usage logging."""
import asyncio
import json
import logging
import time

from google import genai
from google.genai import errors, types

from ria import config

log = logging.getLogger("eval.llm")

# Free-tier RPM per model (AI Studio, 2026-12-23). We pace a bit under these.
RPM = {"gemini-3.5-flash-lite": 15, "gemini-3.1-flash-lite": 15, "gemini-4-hydrogen": 5, "gemini-helium": 5}

_client = None
_last_call: dict[str, float] = {}
_locks: dict[str, asyncio.Lock] = {}
_exhausted: set[str] = set()   # models that hit a daily quota this process
REQUEST_TIMEOUT_S = 120


def client():
    global _client
    if _client is None:
        # Without a timeout a stuck request blocks a whole eval forever (seen: 25 min on one judge call).
        _client = genai.Client(api_key=config.api_key(), http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_S * 1000))
    return _client


async def _pace(model: str):
    lock = _locks.setdefault(model, asyncio.Lock())
    async with lock:
        gap = 60 / (RPM.get(model, 10) * 0.85)
        wait = _last_call.get(model, 0) + gap - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call[model] = time.monotonic()


async def generate(role: str, system: str, user: str, schema=None, temperature: float = 0.0,
                   usage_log: list | None = None) -> tuple[str, object, str]:
    """Run `role` (judge|optimiser) through its fallback chain. Returns (text, parsed, model_used)."""
    chain = [m for m in config.models()[role] if m not in _exhausted] or config.models()[role]
    last_err = None
    for model in chain:
        for attempt in range(3):
            await _pace(model)
            try:
                cfg = types.GenerateContentConfig(system_instruction=system, temperature=temperature)
                if schema is not None:
                    cfg.response_mime_type = "application/json"
                    cfg.response_schema = schema
                try:
                    r = await asyncio.wait_for(
                        client().aio.models.generate_content(model=model, contents=user, config=cfg),
                        REQUEST_TIMEOUT_S + 15)
                except (asyncio.TimeoutError, TimeoutError) as e:
                    last_err = e
                    log.warning("%s timed out after %ss (attempt %d)", model, REQUEST_TIMEOUT_S, attempt + 1)
                    if attempt < 2:
                        continue
                    break
                if usage_log is not None and r.usage_metadata:
                    usage_log.append({"model": model, "role": role,
                                      "usageMetadata": r.usage_metadata.model_dump(mode="json", by_alias=True, exclude_none=True)})
                return r.text, r.parsed, model
            except errors.APIError as e:
                last_err = e
                msg = str(e)
                if e.code == 429 and ("per day" in msg.lower() or "PerDay" in msg):
                    log.warning("%s daily quota exhausted, falling back", model)
                    _exhausted.add(model)
                    break
                if e.code in (429, 500, 503, 504) and attempt < 2:
                    await asyncio.sleep(10 * (attempt + 1))
                    continue
                log.warning("%s failed (%s), trying next model", model, e.code)
                break
    raise RuntimeError(f"all models failed for {role}: {last_err}")


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1)
