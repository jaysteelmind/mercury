#!/usr/bin/env bash
# 2026-12-09 — protocol_version: 1: agentchange S2c — the shared bound-actor check (predicate, team, workflow,
# lifecycle). SHIPPED hermetic test; disposable state only.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
exec python3 "$ROOT/tests/fixtures/bound-actor.py" "$ROOT"
