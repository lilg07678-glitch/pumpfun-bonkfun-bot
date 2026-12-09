#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f /etc/os-release ]] || ! grep -qi ubuntu /etc/os-release; then
  echo "This setup targets Ubuntu 24.04 / WSL2." >&2; exit 1
fi
sudo apt-get update
sudo apt-get install -y python3 python3-venv ca-certificates curl git iproute2 util-linux
python3 -m venv .qbk-tools-linux
.qbk-tools-linux/bin/python -m pip install uv
.qbk-tools-linux/bin/uv sync --locked --no-dev --python 3.12
.venv/bin/python --version
bash local_setup/test_local.sh
echo "Setup OK. Run bash local_setup/start_paper.sh or start_lab.sh."
