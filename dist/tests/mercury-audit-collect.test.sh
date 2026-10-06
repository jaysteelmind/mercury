#!/usr/bin/env bash
# 2026-10-04 — protocol_version: 1: audit collector, progress query use and coordinator supervision (phase 1c-ii-a).
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 "$ROOT/tests/fixtures/audit-boundary-regressions.py" "$ROOT"
python3 "$ROOT/tests/fixtures/audit-creation.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/audit-collect.py" "$ROOT"
