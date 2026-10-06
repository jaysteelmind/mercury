#!/usr/bin/env bash
# 2026-10-03 — protocol_version: 1: audit producer journal, switches and Mercury write sites (phase 1c-i).
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/audit-journal.py" "$ROOT"
