#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
# Exercise the actual add-project handoff through shutdown and replacement.
# Verify YOLO at the receiving executable on replacement and normal relaunch.
python3 tests/fixtures/restart-tmux.py "$PWD" --without-claude
exec python3 tests/fixtures/restart-tmux.py "$PWD"
