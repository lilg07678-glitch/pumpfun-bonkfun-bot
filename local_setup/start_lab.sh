#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v docker >/dev/null || ! docker info >/dev/null 2>&1; then
  echo "Start Docker Desktop and enable WSL integration for this Ubuntu distro." >&2
  exit 1
fi
docker build -t qbk-lab:local qbk_lab
PY=python3
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; fi
echo "Open http://localhost:8001/ (paper only). Stop experiments before Ctrl+C."
exec "$PY" qbk_lab/dashboard.py --port 8001
