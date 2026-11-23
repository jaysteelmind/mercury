#!/usr/bin/env bash
# 2026-11-22 — protocol_version: 1: `mercury --version` and the dashboard version label share one reader.
set -u
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
pass=0; fail=0
ok() { pass=$((pass+1)); printf 'ok %s\n' "$1"; }
no() { fail=$((fail+1)); printf 'not ok %s — %s\n' "$1" "${2:-}"; }
WORK="$(mktemp -d "${TMPDIR:-/tmp}/mercury-version.XXXXXX")"; WORK="$(cd "$WORK" && pwd -P)"
trap 'rm -rf "$WORK"' EXIT
export HOME="$WORK/home"; mkdir -p "$HOME"
unset MERCURY_AGENT MERCURY_HOME MERCURY_COLLAB MERCURY_REPO MERCURY_APP MERCURY_SOURCE_ROOT MERCURY_PROJECT_ID 2>/dev/null || true

# A disposable application tree: the real launcher and panel, nothing else installed.
APP="$WORK/app"; mkdir -p "$APP"
cp -R "$ROOT/bin" "$ROOT/packaging" "$APP/"
[ -f "$ROOT/PROTOCOL_VERSION" ] && cp "$ROOT/PROTOCOL_VERSION" "$APP/"
cp -R "$ROOT/templates" "$APP/"
rm -f "$APP/.mercury-install-root"
MARK="$APP/.mercury-install-root"
OTHER="$WORK/other"; mkdir -p "$OTHER"; printf 'protocol_version: 1\nrelease: v9.9\n' > "$OTHER/.mercury-install-root"

pv() { "$APP/bin/mercury-panel" --version 2>&1; }
# Finite bound without an external timeout binary (perl is already a Mercury requirement).
bounded() { perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; }
mv_() { "$APP/bin/mercury" --version 2>&1; }

# Release install.
printf 'protocol_version: 1\nversion: v5.6-ddeb2ab\nsource: /x\nrelease: v5.6\nchannel_commit: ddeb2ab1dfe26b34482689f9f48d2c4e10cb29d0\ninstalled_utc: 2026-11-23T01:52:27Z\n' > "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury v5.6" ] && ok release-headline || no release-headline "rc=$rc $out"
printf '%s\n' "$out" | grep -qx 'build: v5.6-ddeb2ab' && printf '%s\n' "$out" | grep -qx 'installed: 2026-11-23T01:52:27Z' \
  && printf '%s\n' "$out" | grep -qx "app: $APP" && ok release-details || no release-details "$out"
out="$(mv_)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury v5.6" ] && ok launcher-release || no launcher-release "rc=$rc $out"

# Source-built installation (mercury update from an editable source tree): no release tag.
printf 'protocol_version: 1\nversion: update-20261122201751-none\nrelease: none\nchannel_commit: none\ninstalled_utc: 2026-11-23T02:19:16Z\n' > "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury build 2026-11-22" ] && ok source-build-headline || no source-build-headline "rc=$rc $out"
printf '%s\n' "$out" | grep -qx 'build: update-20261122201751-none (built from source; no release tag)' && ok source-build-details || no source-build-details "$out"
out="$(mv_)"; [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury build 2026-11-22" ] && ok launcher-source-build || no launcher-source-build "$out"
# Markers without a release line behave the same.
printf 'protocol_version: 1\nversion: update-20260709162509-0a15a5b\n' > "$MARK"
out="$(pv)"; [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury build 2026-07-09" ] && ok source-build-commit-suffix || no source-build-commit-suffix "$out"
# An impossible build date is not presented as a version.
printf 'protocol_version: 1\nversion: update-20261322201751-none\nrelease: none\n' > "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 1 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury unknown" ] && ok invalid-build-date || no invalid-build-date "rc=$rc $out"

# The installer's own default identity (install.sh, release none) is a build, not unknown.
printf 'protocol_version: 1\nversion: install-20261123T031453Z-2786064\nrelease: none\ninstalled_utc: 2026-11-23T03:14:55Z\n' > "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury build 2026-11-23" ] \
  && printf '%s\n' "$out" | grep -qx 'build: install-20261123T031453Z-2786064 (built from source; no release tag)' && ok installer-default-build || no installer-default-build "rc=$rc $out"
# Calendar validation: February 31 is impossible, a leap day is not.
printf 'protocol_version: 1\nversion: update-20260231201751-none\nrelease: none\n' > "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 1 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury unknown" ] && ok calendar-feb-31 || no calendar-feb-31 "rc=$rc $out"
printf 'protocol_version: 1\nversion: install-20250229T000000Z-1\n' > "$MARK"
out="$(pv)"; [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury unknown" ] && ok calendar-non-leap || no calendar-non-leap "$out"
printf 'protocol_version: 1\nversion: update-20280229235959-none\n' > "$MARK"
out="$(pv)"; [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury build 2028-02-29" ] && ok calendar-leap-day || no calendar-leap-day "$out"
printf 'protocol_version: 1\nrelease: v2.0\ninstalled_utc: 2026-02-30T00:00:00Z\n' > "$MARK"
out="$(pv)"; ! printf '%s\n' "$out" | grep -q '^installed:' && ok installed-calendar || no installed-calendar "$out"

# Legacy marker: version label only.
printf 'protocol_version: 1\nversion: v2.0-abcdef0\n' > "$MARK"
out="$(pv)"; [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury v2.0" ] && ok legacy-label || no legacy-label "$out"

# Hostile metadata is never echoed.
printf 'protocol_version: 1\nversion: v2.0-abcdef0\nrelease: v2.0\ninstalled_utc: 2026-01-01T00:00:00Z\x1b[2J\n' > "$MARK"
out="$(pv)"
[ "$(printf '%s\n' "$out" | head -n1)" = "Mercury v2.0" ] && ! printf '%s' "$out" | grep -q $'\x1b' && ! printf '%s\n' "$out" | grep -q '^installed:' \
  && ok invalid-detail-omitted || no invalid-detail-omitted "$out"
printf 'protocol_version: 1\nrelease: v2.0\x1b[2J\n' > "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 1 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury unknown" ] && ! printf '%s' "$out" | grep -q $'\x1b' && ok invalid-release || no invalid-release "rc=$rc $out"
rm -f "$MARK"; ln -s "$OTHER/.mercury-install-root" "$MARK"
out="$(pv)"; rc=$?
[ "$rc" -eq 1 ] && printf '%s\n' "$out" | head -n1 | grep -qx 'Mercury unknown' && ! printf '%s' "$out" | grep -q v9.9 && ok linked-marker || no linked-marker "rc=$rc $out"
rm -f "$MARK"; mkfifo "$MARK"
start=$(date +%s); out="$(pv)"; rc=$?; took=$(( $(date +%s) - start ))
[ "$rc" -eq 1 ] && [ "$took" -lt 4 ] && printf '%s\n' "$out" | head -n1 | grep -qx 'Mercury unknown' && ok fifo-marker || no fifo-marker "rc=$rc took=$took $out"
rm -f "$MARK"

# Uninstalled source tree.
out="$(pv)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury dev" ] && printf '%s\n' "$out" | grep -qx "app: $APP (uninstalled source tree)" && ok source-tree || no source-tree "rc=$rc $out"
out="$(mv_)"; [ "$(printf '%s\n' "$out" | head -n1)" = "Mercury dev" ] && ok launcher-source-tree || no launcher-source-tree "$out"

# Version follows the physical tree, not the environment or another install.
printf 'protocol_version: 1\nrelease: v2.0\n' > "$MARK"
out="$(MERCURY_APP="$OTHER" MERCURY_SOURCE_ROOT="$OTHER" "$APP/bin/mercury" --version 2>&1)"
[ "$(printf '%s\n' "$out" | head -n1)" = "Mercury v2.0" ] && ! printf '%s' "$out" | grep -q v9.9 && ok physical-tree || no physical-tree "$out"
ln -s "$APP" "$WORK/current"
out="$("$WORK/current/bin/mercury" --version 2>&1)"
[ "$(printf '%s\n' "$out" | head -n1)" = "Mercury v2.0" ] && printf '%s\n' "$out" | grep -qx "app: $APP" && ok via-current-link || no via-current-link "$out"

# Argument discipline and help.
"$APP/bin/mercury" --version extra >/dev/null 2>&1; rc=$?
[ "$rc" -eq 2 ] && ok launcher-extra-arg || no launcher-extra-arg "rc=$rc"
"$APP/bin/mercury-panel" --version extra >/dev/null 2>&1; rc=$?
[ "$rc" -ne 0 ] && ok panel-extra-arg || no panel-extra-arg "rc=$rc"
"$APP/bin/mercury" --help 2>&1 | grep -q -- '--version' && ok help-lists-version || no help-lists-version

# The dashboard shows the same label (noninteractive rendering).
COLLAB="$WORK/collab"; mkdir -p "$COLLAB"
printf '%s\n' '$|=1; print q{{"protocol_version":1,"project_id":"sparkdev","name":"Sparkdev","repo":"/r","stage":"IDLE"}}.chr(10); sleep 600;' > "$APP/packaging/panel-state.pl"
printf 'protocol_version: 1\nversion: update-20261122201751-none\nrelease: none\n' > "$MARK"
out="$(bounded 10 "$APP/bin/mercury-panel" "$COLLAB" sparkdev </dev/null 2>&1)"
printf '%s\n' "$out" | grep -qx 'powered by MERCURY build 2026-11-22' && ok dashboard-source-build || no dashboard-source-build "$out"
printf 'protocol_version: 1\nversion: v5.6-ddeb2ab\nrelease: v5.6\n' > "$MARK"
out="$(bounded 10 "$APP/bin/mercury-panel" "$COLLAB" sparkdev </dev/null 2>&1)"
printf '%s\n' "$out" | grep -q '^powered by MERCURY v5.6' && ok dashboard-release || no dashboard-release "$out"

printf '%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
