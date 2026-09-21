#!/usr/bin/env bash
# codex — 2026-09-21 — protocol_version: 1: compact terminal menu on a disposable HOME.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/menu.py" "$ROOT"
