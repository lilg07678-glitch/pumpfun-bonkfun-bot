#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sudo apt-get update
sudo apt-get install -y python3 python3-venv ffmpeg
python3 -m venv .qbk-demo-tools
.qbk-demo-tools/bin/python -m pip install -r local_setup/requirements-demo.txt
.qbk-demo-tools/bin/python -m playwright install --with-deps chromium
echo "Demo runtime ready."
