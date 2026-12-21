#!/usr/bin/env bash
# 2026-12-09 — protocol_version: 1: agentchange S2d-1 — workflow state follows the team roster. SHIPPED hermetic test.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
exec python3 "$ROOT/tests/fixtures/workflow-roster.py" "$ROOT"
