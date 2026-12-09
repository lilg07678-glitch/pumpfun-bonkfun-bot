#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test -x .qbk-demo-tools/bin/python || { echo "Run setup_demo_wsl.sh first." >&2; exit 1; }
docker info >/dev/null
docker build -t qbk-lab:local qbk_lab
mkdir -p "$HOME/qbk-demo-video"
OUT=$(mktemp -d "$HOME/qbk-demo-video/run-XXXXXXXX")
env -i PATH="$PATH" HOME="$HOME" PYTHONUNBUFFERED=1 QBK_DEMO_OUT="$OUT" \
 "$PWD/.qbk-demo-tools/bin/python" demo/record_qbk_lab.py
ffmpeg -hide_banner -loglevel error -y -i "$OUT/demo.webm" -an -c:v libx264 -preset fast -crf 23 -pix_fmt yuv420p -movflags +faststart "$OUT/QBK_Customer_Demo.mp4"
echo "Video and evidence: $OUT"
