#!/usr/bin/env bash
# Improvement loop from the starter prompt: ./improve.sh --rounds 3 [--lineage NAME]
# Every round makes real speech-to-speech calls (agent + simulated caller) and judge calls on GEMINI_API_KEY.
# See improve/loop.py for options.
set -euo pipefail
cd "$(dirname "$0")"
source scripts/ensure_venv.sh
PYTHONUNBUFFERED=1 exec .venv/bin/python -m improve.loop "$@"
