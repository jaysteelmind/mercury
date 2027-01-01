#!/usr/bin/env bash
# protocol_version: 1
set -eu
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
if result=$(echo '{"initial_left":"antigravity","initial_right":"symi"}' | perl "$ROOT/bin/mercury-register-form" validate 2>&1); then exit 1; fi
grep -q "invalid initial pair" <<<"$result"
# Check the actual export scanner on a throwaway copy, without invoking another build.
(
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  sed -n '/^run_leak_scan() {/,/^}/p' "$ROOT/bin/mercury-package" > "$work/scan"
  source "$work/scan"
  mkdir "$work/export"
  (cd "$ROOT" && LC_ALL=C grep -riIl "s""ymi" bin packaging templates tests) | while IFS= read -r file; do
    mkdir -p "$work/export/$(dirname "$file")"
    cp "$ROOT/$file" "$work/export/$file"
  done
  run_leak_scan "$work/export" "$work/result"
  echo "private project: s""ymi" >> "$work/export/bin/mercury"
  if run_leak_scan "$work/export" "$work/result"; then exit 1; fi
  grep -q 'UNREVIEWED_AGENT_REFERENCE' "$work/result"
  cp "$ROOT/bin/mercury" "$work/export/bin/mercury"
  touch "$work/export/private-s""ymi"
  if run_leak_scan "$work/export" "$work/result"; then exit 1; fi
  grep -q TOKEN_LEAK_PATH "$work/result"
  echo 'PASS unrelated project references still blocked'
)
python3 -B "$ROOT/tests/fixtures/onboard.py" "$ROOT"
python3 -B "$ROOT/tests/fixtures/symi.py" "$ROOT"
python3 -B "$ROOT/tests/fixtures/registration-form.py" "$ROOT" --symi
exec python3 -B "$ROOT/tests/fixtures/restart-tmux.py" "$ROOT" --symi
