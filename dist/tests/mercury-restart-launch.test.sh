#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
help="$(env -i HOME=/nonexistent PATH="$PATH" bash bin/mercury --help 2>&1)"
grep -Fq -- '--replace left antigravity' <<<"$help" || { echo "FAIL short replacement help"; exit 1; }
python3 -B tests/fixtures/restart-work.py "$PWD"
exec python3 tests/fixtures/restart-launch.py "$PWD"
