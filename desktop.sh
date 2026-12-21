#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec "${GEARVR_GTK_PYTHON:-/usr/bin/python3}" -m app.desktop "$@"
