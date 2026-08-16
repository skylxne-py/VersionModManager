#!/usr/bin/env bash
# Launch Version Mod Manager on macOS or Linux.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$ROOT/.venv/bin/python"

if [ ! -x "$PY" ]; then
    echo "[VMM] Virtual environment not found. Creating it now..."
    python3 -m venv "$ROOT/.venv"
    "$PY" -m pip install --upgrade pip --quiet
    "$PY" -m pip install -r "$ROOT/requirements.txt"
fi

exec "$PY" "$ROOT/main.py" "$@"
