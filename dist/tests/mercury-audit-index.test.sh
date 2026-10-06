#!/usr/bin/env bash
# 2026-10-04 — protocol_version: 1: audit index, read commands and streaming verify (phase 1d).
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 "$ROOT/tests/fixtures/audit-reader-regressions.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/audit-index.py" "$ROOT"
