#!/usr/bin/env bash
# 2026-10-05 — protocol_version: 1: audit Claude Code transcript collector (phase 2).
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/audit-claude.py" "$ROOT"
