#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test -x .venv/bin/python || { echo "Run setup_wsl.sh first." >&2; exit 1; }
clean_home=$(mktemp -d)
trap 'rm -rf "$clean_home"' EXIT
sudo unshare --net -- bash -c 'set -e; ip link set lo up; exec setpriv "$@"' bash \
 --reuid "$(id -u)" --regid "$(id -g)" --clear-groups --no-new-privs \
 env -i HOME="$clean_home" PATH=/usr/bin:/bin PYTHONUNBUFFERED=1 \
 "$PWD/.venv/bin/python" tests/regression/run_all.py
