#!/usr/bin/env bash
# protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 -B "$ROOT/tests/fixtures/skills.py" "$ROOT"
