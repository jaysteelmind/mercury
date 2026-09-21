#!/usr/bin/env bash
# codex — 2026-09-21 — protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/registration-style.py" "$ROOT"
