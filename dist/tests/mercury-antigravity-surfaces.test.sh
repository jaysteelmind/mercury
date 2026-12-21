#!/usr/bin/env bash
# 2026-12-12 — protocol_version: 1: agentchange S3c-2 — prompt indicator, panel and audit status say "unsupported"
# for a seat whose kind has no transcript reader (antigravity). SHIPPED hermetic test.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
exec python3 "$ROOT/tests/fixtures/antigravity-surfaces.py" "$ROOT"
