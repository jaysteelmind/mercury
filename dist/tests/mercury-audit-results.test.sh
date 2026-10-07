#!/usr/bin/env bash
# 2026-10-06 — protocol_version: 1: check/review recognition preserves its evidence.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/audit-results.py" "$ROOT"
