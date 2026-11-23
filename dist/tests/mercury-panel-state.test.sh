#!/usr/bin/env bash
# 2026-09-22 — protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 "$ROOT/tests/fixtures/prompt-indicator.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/panel-state.py" "$ROOT"
