#!/usr/bin/env bash
# Project archives, authenticated transport and active instance discovery.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
python3 "$ROOT/tests/fixtures/transfer-picker.py" "$ROOT"
python3 "$ROOT/tests/fixtures/transfer-presence.py" "$ROOT"
python3 "$ROOT/tests/fixtures/transfer-launch.py" "$ROOT"
python3 "$ROOT/tests/fixtures/transfer.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/transfer-network.py" "$ROOT"
