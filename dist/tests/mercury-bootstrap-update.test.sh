#!/usr/bin/env bash
# codex — 2026-09-19 — protocol_version: 1: local one-time updater (not shipped application).
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
if [ -z "${MERCURY_TEST_BOOTSTRAP_SCRIPT:-}" ] || [ -z "${MERCURY_TEST_BOOTSTRAP_BUNDLE:-}" ] || [ -z "${MERCURY_TEST_WINDOW_OLD_APP:-}" ]; then
  echo 'SKIP local bootstrap: supply explicit script, recovery bundle and old installed application fixtures'
  exit 0
fi
python3 "$ROOT/tests/fixtures/bootstrap-update.py" "$ROOT" "$MERCURY_TEST_BOOTSTRAP_SCRIPT" "$MERCURY_TEST_BOOTSTRAP_BUNDLE" "$MERCURY_TEST_WINDOW_OLD_APP"
