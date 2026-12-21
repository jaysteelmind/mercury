#!/usr/bin/env bash
# 2026-12-10 — protocol_version: 1: agentchange S2d-3 — provisional bootstrap roster and adoption. SHIPPED hermetic test.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
exec python3 "$ROOT/tests/fixtures/bootstrap.py" "$ROOT"
