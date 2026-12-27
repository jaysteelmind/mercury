#!/usr/bin/env bash
# 2026-12-11 — protocol_version: 1: agentchange S2d-4 — launcher activation (begin-launch, per-pane binding, vocabulary
# boundary, older-coordinator gate, older-launcher proofs). SHIPPED hermetic test; MERCURY_TEST_OLD_APP enables the
# installed-older-app cases.
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "$0")/.." && pwd -P)}}"
python3 "$ROOT/tests/fixtures/activation-macos.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/activation.py" "$ROOT"
