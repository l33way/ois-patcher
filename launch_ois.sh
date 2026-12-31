#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="python3"
if [ -x "$HERE/.venv/bin/python" ]; then
    PY="$HERE/.venv/bin/python"
fi
if [ "$#" -gt 0 ] && [ "$1" != "--from-game" ] && [ "$1" != "--steam-cmd" ]; then
    exec "$PY" "$HERE/ois_launcher.py" --steam-cmd "$@"
fi
exec "$PY" "$HERE/ois_launcher.py" "$@"
