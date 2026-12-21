#!/usr/bin/env bash
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 -B "$ROOT/tests/fixtures/roster-archive.py" "$ROOT"
python3 -B "$ROOT/tests/fixtures/roster-archive-meter.py" "$ROOT"
