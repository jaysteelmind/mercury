#!/usr/bin/env bash
# codex — 2026-09-18 — protocol_version: 1: source-shaped migration/rollback and honest sizing.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
FIXTURES="$(cd "$(dirname "${BASH_SOURCE[0]}")/fixtures" && pwd -P)"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-$BASH}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
python3 "$FIXTURES/source-migration.py" "$ROOT" "$TEST_SHELL" "$WORK"
