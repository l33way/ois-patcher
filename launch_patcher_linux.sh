#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PY="$HERE/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
    echo "[ois-launcher] First-time setup: creating .venv and installing dependencies..."
    python3 -m venv "$HERE/.venv"
    "$VENV_PY" -m pip install --upgrade pip >/dev/null
    "$VENV_PY" -m pip install -r "$HERE/requirements.txt"
elif ! "$VENV_PY" -c "import pefile" >/dev/null 2>&1; then
    echo "[ois-launcher] Installing missing Python dependencies..."
    "$VENV_PY" -m pip install -r "$HERE/requirements.txt"
fi

if ! "$VENV_PY" -c "import tkinter" >/dev/null 2>&1; then
    echo "Error: Python tkinter is missing. Install your distro's Tk package (e.g. python3-tkinter / python3-tk)." >&2
    exit 1
fi

if [ "$#" -gt 0 ] && [ "$1" != "--from-game" ] && [ "$1" != "--steam-cmd" ]; then
    exec "$VENV_PY" "$HERE/ois_launcher.py" --steam-cmd "$@"
fi
exec "$VENV_PY" "$HERE/ois_launcher.py" "$@"
