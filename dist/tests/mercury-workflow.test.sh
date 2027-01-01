#!/usr/bin/env bash
# 2026-09-24 — protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 "$ROOT/tests/fixtures/workflow.py" "$ROOT"
python3 "$ROOT/tests/fixtures/workflow-hardening.py" "$ROOT"
python3 "$ROOT/tests/fixtures/return-wake.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/workflow-launch.py" "$ROOT"
