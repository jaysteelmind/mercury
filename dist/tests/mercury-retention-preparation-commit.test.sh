#!/usr/bin/env bash
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 -B "$ROOT/tests/fixtures/retention-preparation-commit.py" "$ROOT" "$@"
