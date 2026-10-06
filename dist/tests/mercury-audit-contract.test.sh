#!/usr/bin/env bash
# 2026-10-02 — protocol_version: 1: audit store record contract (phase 1a).
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/audit-contract.py" "$ROOT"
