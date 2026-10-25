#!/usr/bin/env bash
# 2026-09-21 — protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 "$ROOT/tests/fixtures/panel-design.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/panel-cloud.py" "$ROOT"
