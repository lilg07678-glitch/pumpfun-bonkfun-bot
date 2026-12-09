#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY=python3
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; fi
"$PY" qbk/test_qbk_paper.py
"$PY" qbk_lab/test_worker.py
"$PY" qbk/qbk_paper.py --capital 2000 --report /tmp/qbk-local-replay.json
echo "Paper unit tests completed. Replay report: /tmp/qbk-local-replay.json"
