#!/usr/bin/env bash
# codex — 2026-09-20 — protocol_version: 1: migration-aware memory scope regressions.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 "$ROOT/tests/fixtures/memory-scope.py" "$ROOT" "${BASH:-bash}"
