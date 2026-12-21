#!/usr/bin/env bash
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
for mode in 0 1; do
  echo "input transport: PERL_JSON_PP_USE_B=$mode"
  PERL_JSON_PP_USE_B="$mode" python3 "$ROOT/tests/fixtures/input-transport.py" "$ROOT"
done
python3 "$ROOT/tests/fixtures/input-transport-native.py" "$ROOT"
exec python3 "$ROOT/tests/fixtures/input-transport-context.py" "$ROOT"
