#!/usr/bin/env bash
# codex — 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# codex — 2026-09-18 — protocol_version: 1
# S6b first step: one default home regardless of source/installed entry point. Disposable HOME only.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
SH="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/home with spaces"; mkdir -p "$H/collab" "$WORK/source-app" "$WORK/marked-app" "$WORK/tmp"
printf 'retained legacy home\n' > "$H/collab/canary"
printf 'version: fixture\n' > "$WORK/marked-app/.mercury-install-root"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
base() { env -i HOME="$H" PATH="$PATH" TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$@"; }
resolve() { base "$@" "$SH" -c '. "$1"; mercury_resolve; printf "%s|%s|%s\n" "$MERCURY_DEFAULT_HOME" "$MERCURY_HOME_RESOLVED" "$COLLAB"' _ "$ROOT/bin/mercury-resolve.sh"; }
for app in "$WORK/source-app" "$WORK/marked-app"; do
 out="$(resolve env MERCURY_SOURCE_ROOT="$app")"; rc=$?
 [ "$rc" -eq 0 ] && [ "$out" = "$H/.mercury|$H/.mercury|$H/.mercury" ] && ok "D1-same-default-${app##*/}" || no D1-same-default "$out"
done
out="$(resolve env MERCURY_HOME="$WORK/root" MERCURY_COLLAB="$WORK/project")"
[ "$out" = "$H/.mercury|$WORK/root|$WORK/project" ] && ok D2-explicit-root-and-collab || no D2-explicit-root-and-collab "$out"
out="$(resolve env MERCURY_COLLAB="$WORK/legacy-explicit")"
[ "$out" = "$H/.mercury|$WORK/legacy-explicit|$WORK/legacy-explicit" ] && ok D3-explicit-legacy-binding-kept || no D3-explicit-legacy-binding-kept "$out"
out="$(base "$SH" "$ROOT/bin/mercury-init" --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -Fq "target=$H/.mercury" && [ ! -e "$H/.mercury" ] && ok D4-default-init-plan-zero-write || no D4-default-init-plan-zero-write "rc=$rc $out"
out="$(base "$SH" "$ROOT/bin/mercury-init" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$H/.mercury/projects/mercury/project.md" ] && ok D5-default-init-creates-one-home || no D5-default-init-creates-one-home "rc=$rc $out"
[ "$(cat "$H/collab/canary")" = 'retained legacy home' ] && [ "$(find "$H/collab" -type f | wc -l | tr -d ' ')" = 1 ] && ok D6-old-default-left-alone || no D6-old-default-left-alone
out="$(base env MERCURY_HOME="$WORK/poison" MERCURY_COLLAB="$WORK/poison" MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true "$SH" "$ROOT/bin/mercury" --select 2 --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -Fxq "collab=$H/.mercury/projects/mercury" && ok D7-source-launch-selects-same-home || no D7-source-launch-selects-same-home "rc=$rc $out"
ln -s "$ROOT/bin/mercury-init" "$WORK/init-link"
mkdir -p "$WORK/symlink-home"
out="$(base env HOME="$WORK/symlink-home" "$SH" "$WORK/init-link" --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -Fq "$WORK/symlink-home/.mercury" && [ ! -e "$WORK/symlink-home/.mercury" ] && ok D8-symlink-default-same || no D8-symlink-default-same "rc=$rc $out"
printf '\nhome-default: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
