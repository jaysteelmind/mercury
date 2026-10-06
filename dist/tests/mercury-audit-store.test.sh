#!/usr/bin/env bash
# 2026-10-02 — protocol_version: 1: audit store writer (phase 1b).
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/audit-store.py" "$ROOT"
