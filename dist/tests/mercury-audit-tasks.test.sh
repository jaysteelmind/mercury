#!/usr/bin/env bash
# 2026-10-06 — protocol_version: 1: evidence-based task attribution; original history stays immutable.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/audit-tasks.py" "$ROOT"
