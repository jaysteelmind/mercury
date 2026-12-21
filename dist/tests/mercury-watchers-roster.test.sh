#!/usr/bin/env bash
# 2026-12-09 — protocol_version: 1: agentchange S2d-2b — long-running observers follow the roster. SHIPPED hermetic test.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
exec python3 "$ROOT/tests/fixtures/watchers-roster.py" "$ROOT"
