#!/usr/bin/env bash
# codex — 2026-09-19 — protocol_version: 1: update spelling delegates without launching.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/home"
cat > "$WORK/updater" <<'SH'
#!/usr/bin/env bash
printf 'ARG=<%s>\n' "$@"
exit 17
SH
chmod +x "$WORK/updater"
pass=0; fail=0
for verb in update --update; do
  set +e
  out="$(env -i HOME="$WORK/home" PATH=/usr/bin:/bin MERCURY_HOME="$WORK/home/.mercury" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_UPDATE_BIN="$WORK/updater" "${MERCURY_TEST_OLDBASH:-bash}" "$ROOT/bin/mercury" "$verb" --dry-run --source 'source with spaces' 2>&1)"; rc=$?
  set -e
  if [ "$rc" -eq 17 ] && [ "$out" = $'ARG=<--dry-run>\nARG=<--source>\nARG=<source with spaces>' ]; then
    printf 'PASS %s forwards arguments and status\n' "$verb"; pass=$((pass+1))
  else printf 'FAIL %s rc=%s %s\n' "$verb" "$rc" "$out"; fail=$((fail+1)); fi
done
printf '%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
