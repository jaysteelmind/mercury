#!/usr/bin/env bash
# codex — 2026-09-18 — protocol_version: 1
# New-project entry point: read-only admission, no legacy archive/reset, default launch home.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
SH="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/tmp" "$WORK/base-home" "$WORK/stubs"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
base() { env -i HOME="$H" PATH="$PATH" TMPDIR="$WORK/tmp" USER=tester MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$@"; }
snapshot() { (cd "$1" && find . -print | LC_ALL=C sort | while IFS= read -r p; do printf '%s ' "$p"; if [ -L "$p" ]; then readlink "$p"; elif [ -f "$p" ]; then cksum < "$p"; else printf 'directory\n'; fi; done) | cksum; }
cat > "$WORK/stubs/session" <<'STUB'
#!/usr/bin/env bash
printf 'SESSION %s\n' "$*" >> "${CALLS:?}"
echo archived-id
STUB
cat > "$WORK/stubs/launch" <<'STUB'
#!/usr/bin/env bash
printf 'LAUNCH %s\nNEW=%s\nLABEL=%s\nHOME_BIND=%s\nCOLLAB_BIND=%s\n' "$*" "${MERCURY_NEW_PROJECT:-}" "${MERCURY_PROJECT_LABEL:-}" "${MERCURY_HOME:-}" "${MERCURY_COLLAB:-}" >> "${CALLS:?}"
STUB
chmod +x "$WORK/stubs/"*
H="$WORK/base-home"; base "$SH" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1 || exit 1
VALID="$H/.mercury"
new() { base env CALLS="$WORK/calls" MERCURY_SESSION_BIN="$WORK/stubs/session" MERCURY_BIN="$WORK/stubs/launch" "$@" "$SH" "$ROOT/bin/mercurynew" "${ARGS[@]}"; }
for kind in missing legacy unsupported incomplete; do
 H="$WORK/$kind home"; mkdir -p "$H"
 case "$kind" in
  missing) route='mercury init' ;;
  legacy) mkdir -p "$H/.mercury/state"; printf 'retain\n' > "$H/.mercury/state/sentinel"; route='mercury migrate layout --dry-run' ;;
  unsupported) cp -R "$VALID" "$H/.mercury"; printf 'protocol_version: 1\nlayout: 999\n' > "$H/.mercury/.mercury-home"; route='unsupported' ;;
  incomplete) cp -R "$VALID" "$H/.mercury"; rm "$H/.mercury/projects/mercury/project.md"; route='mercury init' ;;
 esac
 for mode in launch dry no-launch; do
  ARGS=('New Label'); case "$mode" in dry) ARGS=(--dry-run 'New Label');; no-launch) ARGS=(--no-launch 'New Label');; esac
  : > "$WORK/calls"; before="$(snapshot "$H")"
  out="$(new env MERCURY_HOME="$VALID" MERCURY_COLLAB="$VALID/projects/mercury" 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -Fq "$route" && printf '%s' "$out" | grep -Fq "$H/.mercury" && ok "N1-$kind-$mode-route" || no "N1-$kind-$mode-route" "rc=$rc $out"
  [ ! -s "$WORK/calls" ] && [ "$(snapshot "$H")" = "$before" ] && ok "N2-$kind-$mode-zero-effects" || no "N2-$kind-$mode-zero-effects" "$(cat "$WORK/calls")"
 done
 # Help is available without a usable home and cannot trigger child tools.
 ARGS=(--help); : > "$WORK/calls"; out="$(new env 2>&1)"; rc=$?
 [ "$rc" -eq 0 ] && [ ! -s "$WORK/calls" ] && [ "$(snapshot "$H")" = "$before" ] && ok "N3-$kind-help" || no "N3-$kind-help" "$out"
done
H="$WORK/valid home"; mkdir -p "$H"; cp -R "$VALID" "$H/.mercury"
for mode in launch dry no-launch; do
 ARGS=('A quoted label'); case "$mode" in dry) ARGS=(--dry-run 'A quoted label');; no-launch) ARGS=(--no-launch 'A quoted label');; esac
 : > "$WORK/calls"; before="$(snapshot "$H")"
 # Stale bound paths must neither select a legacy branch nor require a session tool.
 out="$(new env MERCURY_HOME="$WORK/stale" MERCURY_COLLAB="$WORK/stale/collab" MERCURY_SESSION_BIN="$WORK/absent-session" 2>&1)"; rc=$?
 [ "$rc" -eq 0 ] && [ "$(snapshot "$H")" = "$before" ] && ! grep -q SESSION "$WORK/calls" && ok "N4-valid-$mode" || no "N4-valid-$mode" "rc=$rc $out"
 if [ "$mode" = launch ]; then
  grep -Fxq 'LAUNCH --select 0' "$WORK/calls" && grep -Fxq 'LABEL=A quoted label' "$WORK/calls" && grep -Fxq 'NEW=1' "$WORK/calls" && grep -Fxq 'HOME_BIND=' "$WORK/calls" && grep -Fxq 'COLLAB_BIND=' "$WORK/calls" && ok N5-clean-launch-binding || no N5-clean-launch-binding "$(cat "$WORK/calls")"
 else [ ! -s "$WORK/calls" ] && ok "N5-$mode-no-child" || no "N5-$mode-no-child" "$(cat "$WORK/calls")"; fi
done
# The direct and dispatched entry points must share the missing-home refusal.
H="$WORK/dispatched"; mkdir -p "$H"; before="$(snapshot "$H")"
out="$(base "$SH" "$ROOT/bin/mercury" new --no-launch 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'mercury init' && [ "$(snapshot "$H")" = "$before" ] && ok N6-dispatched-refusal || no N6-dispatched-refusal "rc=$rc $out"
# Retired operational archive/reset implementation cannot return through the wrapper.
if grep -Eq 'SESSION_BIN|SESSION_STUB|archive \$|reset$' "$ROOT/bin/mercurynew"; then no N7-no-archive-reset-plumbing; else ok N7-no-archive-reset-plumbing; fi
printf '\nnew-home: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
