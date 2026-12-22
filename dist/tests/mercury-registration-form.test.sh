#!/usr/bin/env bash
# 2026-09-21 — protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
python3 "$ROOT/tests/fixtures/registration-form.py" "$ROOT"
python3 "$ROOT/tests/fixtures/registration-form.py" "$ROOT" --without-claude
python3 "$ROOT/tests/fixtures/registration-form.py" "$ROOT" --choose-right
exec python3 "$ROOT/tests/fixtures/project-purpose.py" "$ROOT"
