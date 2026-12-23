"""Paths, API key, model and pricing config."""
import json
import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CALLS_DIR = Path(os.environ.get("RIA_CALLS_DIR") or ROOT / "calls")  # eval runs point this at their own folder
VERSIONS_DIR = ROOT / "versions"
DATA_DIR = ROOT / "data"

# The Live WebSocket 404s on the SDK default (v1beta) and on v1 for this key; v1alpha works.
# See research/smoke/FINDINGS.md.
LIVE_API_VERSION = "v1alpha"

IN_RATE = 16000    # INTERFACE.md: PCM s16le mono 16 kHz both ways
LIVE_OUT_RATE = 24000  # Gemini Live speaks 24 kHz PCM


def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        raise SystemExit("GEMINI_API_KEY is not set (export it, or put it in .env)")
    return key


@lru_cache
def models() -> dict:
    return yaml.safe_load((ROOT / "config" / "models.yaml").read_text())


@lru_cache
def pricing() -> dict:
    return json.loads((ROOT / "config" / "pricing.json").read_text())
