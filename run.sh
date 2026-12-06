#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPYCACHEPREFIX="$SCRIPT_DIR/.pycache"
exec python3 "$SCRIPT_DIR/app.py" "$@"
