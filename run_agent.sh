#!/usr/bin/env bash
# Start Ria: ./run_agent.sh --version final|baseline|<version id>
# Listens on ws://localhost:8765/call. Needs GEMINI_API_KEY (env or .env). Installs its own dependencies.
set -euo pipefail
cd "$(dirname "$0")"

VERSION=final
ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --version=*) VERSION="${1#*=}"; shift ;;
    *) ARGS+=("$1"); shift ;;
  esac
done

source scripts/ensure_venv.sh

exec .venv/bin/python -m ria.server --version "$VERSION" ${ARGS[@]+"${ARGS[@]}"}
