#!/usr/bin/env bash
# 2026-12-09 — protocol_version: 1: agentchange S2a roster core (team roster, begin-launch, membership, version fence).
# SHIPPED hermetic test; disposable state only. Optional: MERCURY_TEST_OLDER_TEAM = an older release's team.pl
# (default: the installed snapshot when present); MERCURY_TEST_PRE_TEAM = the pre-roster team.pl for byte parity.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
OLDER="${MERCURY_TEST_OLDER_TEAM:-}"
exec python3 "$ROOT/tests/fixtures/roster.py" "$ROOT" "$OLDER"
