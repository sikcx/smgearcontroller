#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -x .venv/bin/python ]]; then
  exec .venv/bin/python app/server.py
elif [[ -x "$HOME/.local/share/gearvr-control-center/.venv/bin/python" && "$PWD" == "$HOME/.local/share/gearvr-control-center" ]]; then
  exec "$HOME/.local/share/gearvr-control-center/.venv/bin/python" app/server.py
else
  exec python3 app/server.py
fi
