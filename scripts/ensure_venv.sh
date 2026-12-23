#!/usr/bin/env bash
# Sourced by run_agent.sh and improve.sh: create .venv and install requirements.txt when it changed.
# --- dependencies: .venv, reinstalled only when requirements.txt changes ---
STAMP=.venv/.requirements.sha
REQ_SHA=$( (shasum -a 256 requirements.txt 2>/dev/null || sha256sum requirements.txt) | cut -d' ' -f1)
if [[ ! -x .venv/bin/python ]] || [[ "$(cat "$STAMP" 2>/dev/null)" != "$REQ_SHA" ]]; then
  echo "Installing dependencies into .venv ..." >&2
  if command -v uv >/dev/null 2>&1; then
    uv venv -q --allow-existing --python ">=3.10" .venv
    uv pip install -q --python .venv/bin/python -r requirements.txt
  else
    PY=$(command -v python3 || true)
    [[ -n "$PY" ]] || { echo "python3 (>=3.10) is required" >&2; exit 1; }
    "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
      || { echo "python3 >= 3.10 is required (found $("$PY" --version))" >&2; exit 1; }
    "$PY" -m venv .venv
    .venv/bin/pip install -q --upgrade pip
    .venv/bin/pip install -q -r requirements.txt
  fi
  echo "$REQ_SHA" > "$STAMP"
fi

