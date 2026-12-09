#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY=python3
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; fi
echo "Open http://localhost:8000/ (paper only). Ctrl+C stops server."
exec "$PY" qbk/dashboard.py --port 8000
