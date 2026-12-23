#!/usr/bin/env python3
"""List the Gemini models this API key can use, grouped by capability.

Usage:
    GEMINI_API_KEY=... python3 scripts/list_models.py          # grouped summary
    GEMINI_API_KEY=... python3 scripts/list_models.py --json   # raw API response

Also reads GEMINI_API_KEY from a .env file in the project root if not set.
Stdlib only: no dependencies. This call is read-only and free (no tokens used).

Groups:
  LIVE   - supports bidiGenerateContent (Live API, real-time speech-to-speech)
  TEXT   - supports generateContent (judge / optimiser / persona candidates)
  OTHER  - embeddings, TTS-only, image, etc.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://generativelanguage.googleapis.com/v1beta/models"
ROOT = Path(__file__).resolve().parent.parent


def load_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        sys.exit("GEMINI_API_KEY not set (export it or put it in .env)")
    return key


def fetch_all(key: str) -> list[dict]:
    models, token = [], None
    while True:
        url = f"{API}?pageSize=1000" + (f"&pageToken={token}" if token else "")
        # Key goes in a header, not the URL, so it never lands in logs.
        req = urllib.request.Request(url, headers={"x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            sys.exit(f"HTTP {e.code}: {e.read().decode(errors='replace')}")
        models += data.get("models", [])
        token = data.get("nextPageToken")
        if not token:
            return models


def main() -> None:
    models = fetch_all(load_key())
    if "--json" in sys.argv:
        print(json.dumps(models, indent=2))
        return

    groups = {"LIVE": [], "TEXT": [], "OTHER": []}
    for m in models:
        methods = m.get("supportedGenerationMethods", [])
        if "bidiGenerateContent" in methods:
            groups["LIVE"].append(m)
        elif "generateContent" in methods:
            groups["TEXT"].append(m)
        else:
            groups["OTHER"].append(m)

    for name, items in groups.items():
        print(f"\n=== {name} ({len(items)}) ===")
        for m in sorted(items, key=lambda x: x["name"]):
            mid = m["name"].removeprefix("models/")
            lim = f'in {m.get("inputTokenLimit", "?")} / out {m.get("outputTokenLimit", "?")}'
            meths = ",".join(m.get("supportedGenerationMethods", []))
            print(f"  {mid:<50} {lim:<26} [{meths}]")
    print(f"\nTotal: {len(models)} models")


if __name__ == "__main__":
    main()
