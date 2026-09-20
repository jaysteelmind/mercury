#!/usr/bin/env bash
# codex — 2026-09-20 — protocol_version: 1: real portable upgrade, using a separately built export.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
exec python3 "$ROOT/tests/fixtures/upgrade-real.py" "$ROOT" "${MERCURY_UPGRADE_EXPORT:-}" "${MERCURY_TEST_OLDBASH:-bash}"
