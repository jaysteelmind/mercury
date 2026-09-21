#!/usr/bin/env bash
# codex — 2026-09-21T04:02:56.908653+00:00 — protocol_version: 1: fresh homes retain migration support.
# codex — 2026-09-18 — protocol_version: 1: default-v2 home and explicit state-only baseline.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
FIX_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
SH="${MERCURY_TEST_OLDBASH:-bash}"; WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/home"; mkdir -p "$H/.local/bin" "$WORK/tmp" "$WORK/repo"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
base() { env -i HOME="$H" PATH="$H/.local/bin:$PATH" TMPDIR="$WORK/tmp" USER=tester MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true "$@"; }
init() { base "$SH" "$ROOT/bin/mercury-init" "$@"; }
boundary() { base "$SH" -c '. "$1"; mercury_home_boundary "$2"' _ "$ROOT/bin/mercury-resolve.sh" "$1"; }
snap() { (cd "$1" && find . -print | LC_ALL=C sort | while IFS= read -r p; do printf '%s ' "$p"; if [ -L "$p" ]; then readlink "$p"; elif [ -f "$p" ]; then cksum < "$p"; else echo dir; fi; done) | cksum; }
before="$(snap "$H")"; out="$(base "$SH" "$ROOT/bin/mercury" init --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'layout=v2' && printf '%s' "$out" | grep -q 'CREATE projects/mercury/project.md' && [ "$(snap "$H")" = "$before" ] && ok I1-default-plan-v2-zero-write || no I1-default-plan-v2-zero-write "$out"
out="$(base "$SH" "$ROOT/bin/mercury" init 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && boundary "$H/.mercury" >/dev/null 2>&1 && ok I2-plain-init-usable-home || no I2-plain-init-usable-home "$out"
cmp -s "$ROOT/packaging/migration-references.pl" "$H/.mercury/packaging/migration-references.pl" \
  && ok I2-reference-helper-preserved || no I2-reference-helper-preserved
cmp -s "$ROOT/packaging/manifest.tsv" "$H/.mercury/packaging/manifest.tsv" \
  && ok I2-source-manifest-preserved || no I2-source-manifest-preserved
out="$(base "$SH" "$ROOT/bin/mercury" --select 0 --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok I3-immediate-launch || no I3-immediate-launch "$out"
for entry in mercury mercury-init; do
 if [ "$entry" = mercury ]; then args=(init); else args=(); fi
 for kind in bound collab-only; do
  dest="$WORK/$entry-$kind"; poison="$WORK/$entry-$kind-collab"
  if [ "$kind" = bound ]; then envs=(MERCURY_HOME="$dest" MERCURY_COLLAB="$poison"); expected="$dest";
  else mkdir -p "$dest"; envs=(HOME="$dest" MERCURY_COLLAB="$poison"); expected="$dest/.mercury"; fi
  out="$(base env "${envs[@]}" "$SH" "$ROOT/bin/$entry" ${args[@]+"${args[@]}"} 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && boundary "$expected" >/dev/null 2>&1 && [ ! -e "$poison" ] && ok "I4-$entry-$kind-home-target" || no "I4-$entry-$kind-home-target" "$out"
 done
done
out="$(base env MERCURY_HOME="$WORK/unused-root" MERCURY_COLLAB="$WORK/unused-collab" "$SH" "$ROOT/bin/mercury-init" "$WORK/explicit home" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && boundary "$WORK/explicit home" >/dev/null 2>&1 && [ ! -e "$WORK/unused-root" ] && [ ! -e "$WORK/unused-collab" ] && ok I5-explicit-target || no I5-explicit-target "$out"
# Historical fixture, never a current v2 home with its marker removed.
. "$FIX_ROOT/tests/fixtures/older-initializers/legacy-app.sh"
mercury_test_legacy_app "$ROOT" "$WORK/legacy-app" || exit 2
base env MERCURY_SOURCE_ROOT="$WORK/legacy-app" "$SH" "$WORK/legacy-app/bin/mercury-init" "$WORK/legacy" >/dev/null 2>&1 || exit 2
for kind in legacy complete file link nonempty live; do
 case "$kind" in
 legacy) dest="$WORK/legacy"; route='migrate layout';; complete) dest="$WORK/explicit home"; route='exists';;
 file) dest="$WORK/file"; printf retained > "$dest"; route='not a directory';;
 link) dest="$WORK/link"; ln -s "$WORK/absent" "$dest"; route='symlink';;
 nonempty) dest="$WORK/nonempty"; mkdir "$dest"; printf retained > "$dest/note"; route='not empty';;
 live) dest="$WORK/live"; route='live Mercury home';;
 esac
 before="$(snap "$WORK")"; out="$(base env MERCURY_LIVE_HOME="$WORK/live" "$SH" "$ROOT/bin/mercury-init" "$dest" 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && [ "$(snap "$WORK")" = "$before" ] && printf '%s' "$out" | grep -q "$route" && ok "I6-$kind-refuse-no-write" || no "I6-$kind-refuse-no-write" "rc=$rc $out"
done
before="$(snap "$WORK/legacy")"; out="$(init "$WORK/legacy" --refresh 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$WORK/legacy")" = "$before" ] && printf '%s' "$out" | grep -q 'layout=legacy' && ok I7-legacy-refresh-preserved || no I7-legacy-refresh-preserved "$out"
# Explicit repair remains distinct from fresh default. Use the explicit home, even on the old red source.
rm "$WORK/explicit home/projects/mercury/project.md" 2>/dev/null || true
before="$(snap "$WORK/explicit home")"; out="$(init "$WORK/explicit home" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snap "$WORK/explicit home")" = "$before" ] && ok I8-no-implicit-repair || no I8-no-implicit-repair "$out"
out="$(init "$WORK/explicit home" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && boundary "$WORK/explicit home" >/dev/null 2>&1 && ok I8-explicit-repair || no I8-explicit-repair "$out"
out="$(init "$WORK/staged" --final-home "$WORK/final" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -Fxq "repo_dir: $WORK/final" "$WORK/staged/projects/mercury/project.md" && ok I9-final-home-default-v2 || no I9-final-home-default-v2 "$out"
# Fixed clock makes byte parity meaningful; normalize only HANDOFF's intended final path via its real writer.
printf '#!/usr/bin/env bash\nprintf "2026-09-18T00:00:00+0000\\n"\n' > "$H/.local/bin/date"; chmod +x "$H/.local/bin/date"
base env MERCURY_SOURCE_ROOT="$WORK/legacy-app" MERCURY_REPO="$WORK/repo" "$SH" "$WORK/legacy-app/bin/mercury-init" "$WORK/old-baseline" >/dev/null 2>&1 || exit 2
rm -rf "$WORK/old-baseline/bin" "$WORK/old-baseline/templates" "$WORK/old-baseline/tests" "$WORK/old-baseline/packaging" "$WORK/old-baseline/install.sh" "$WORK/old-baseline/README.md" "$WORK/old-baseline/STARTUP.md" "$WORK/old-baseline/PROTOCOL.md"
out="$(base env MERCURY_REPO="$WORK/repo" "$SH" "$ROOT/bin/mercury-init" "$WORK/new-baseline" --state-only 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$WORK/new-baseline/HANDOFF.md" ] && [ ! -e "$WORK/new-baseline/.mercury-home" ] && [ ! -e "$WORK/new-baseline/bin" ] && [ ! -e "$WORK/new-baseline/projects" ] && ok I10-state-only || no I10-state-only "$out"
if [ -d "$WORK/new-baseline" ]; then
 for b in old-baseline new-baseline; do base "$SH" -c '. "$1"; mercury_write_clean_handoff "$2/HANDOFF.md" "$3" "$4" add-project' _ "$ROOT/bin/mercury-workspace.sh" "$WORK/$b" "$WORK/repo" "$WORK/final-collab"; done
fi
[ -d "$WORK/new-baseline" ] && diff -r "$WORK/old-baseline" "$WORK/new-baseline" > "$WORK/parity.diff" 2>&1 && ok I11-state-baseline-byte-parity || no I11-state-baseline-byte-parity "$(cat "$WORK/parity.diff" 2>/dev/null)"
for mode in no-dir layout refresh final-home; do
 args=("$WORK/refused-$mode" --state-only)
 case "$mode" in no-dir) args=(--state-only);; layout) args+=(--layout v2);; refresh) args+=(--refresh);; final-home) args+=(--final-home "$WORK/final");; esac
 before="$(snap "$WORK")"; out="$(init ${args[@]+"${args[@]}"} 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && [ "$(snap "$WORK")" = "$before" ] && ok "I12-state-only-refuses-$mode" || no "I12-state-only-refuses-$mode" "$out"
done
before="$(snap "$WORK")"; out="$(init "$WORK/plan" --state-only --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'layout=state-only' && printf '%s' "$out" | grep -q 'CREATE HANDOFF.md' && ! printf '%s' "$out" | grep -q 'package/\|CREATE .mercury-home' && [ "$(snap "$WORK")" = "$before" ] && ok I13-state-plan-zero-write || no I13-state-plan-zero-write "$out"
# No app copy: missing a required application script is irrelevant to state creation, fatal for a home.
rm "$WORK/legacy-app/bin/mercury-intake"
out="$(base env MERCURY_SOURCE_ROOT="$WORK/legacy-app" "$SH" "$ROOT/bin/mercury-init" "$WORK/lean" --state-only 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$WORK/lean/HANDOFF.md" ] && ok I14-state-independent-of-app-copy || no I14-state-independent-of-app-copy "$out"
out="$(base env MERCURY_SOURCE_ROOT="$WORK/legacy-app" "$SH" "$ROOT/bin/mercury-init" "$WORK/broken-home" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$WORK/broken-home" ] && ok I14-home-still-requires-complete-app || no I14-home-still-requires-complete-app "$out"
printf '\ninit-home: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
