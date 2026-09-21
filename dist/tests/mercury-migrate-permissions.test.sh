#!/usr/bin/env bash
# codex — 2026-09-20T19:20:00-05:00 — protocol_version: 1: retained unreadable state.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/migrate-permissions.py" "$ROOT" "${MERCURY_TEST_OLDBASH:-bash}"
