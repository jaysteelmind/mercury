#!/usr/bin/env bash
# codex — 2026-09-21 — protocol_version: 1
# S6a: source selection and refresh comparisons; all writes are in a disposable HOME.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/home with spaces"; APP="$WORK/app"; SRC="$H/.mercury"; mkdir -p "$H" "$WORK/tmp"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
base() { env -i HOME="$H" PATH="$PATH" TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$@"; }
base "$TEST_SHELL" "$ROOT/bin/mercury-init" "$APP" --layout v2 > "$WORK/init.log" 2>&1 || { cat "$WORK/init.log"; exit 1; }
cp -pR "$APP" "$SRC"
perl -i -pe 's/^repo_dir:.*/repo_dir: \$MERCURY_HOME/' "$SRC/projects/mercury/project.md"
snap() { perl -MFile::Find -MDigest::SHA=sha256_hex -e 'my $r=shift;my @a;find({no_chdir=>1,wanted=>sub{my $p=$File::Find::name;my @s=lstat $p;my $n=substr($p,length($r));if(-l $p){push @a,"$n L ".readlink($p)}elsif(-f _){open my $f,"<",$p or die $!;binmode $f;local $/;push @a,"$n $s[2] ".sha256_hex(<$f>)}else{push @a,"$n $s[2] D"}}},$r);print join("\n",sort @a)' "$1"; }
cmp_source() { base "$TEST_SHELL" "$APP/bin/mercury-package" compare --source "$SRC" --reference "$APP"; }
refresh() { base "$TEST_SHELL" "$APP/bin/mercury-init" "$SRC" --refresh; }
# Identical shipped trees with different local docs and source-only release files compare equal.
mkdir -p "$APP/packaging/frozen-repo" "$SRC/packaging/frozen-repo"
printf '# publisher\n' > "$APP/packaging/frozen-repo/install.sh"; printf '# hook\n' > "$APP/packaging/frozen-repo/pre-push"
cp -p "$APP/packaging/frozen-repo/"* "$SRC/packaging/frozen-repo/"
printf 'local instructions\n' >> "$SRC/README.md"
before="$(snap "$H")"; out="$(cmp_source 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'COMPARE result=same' && [ "$(snap "$H")" = "$before" ] && ok S1-same-shipped-local-context-ignored || no S1-same-shipped-local-context-ignored "rc=$rc $out"
out="$(refresh 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'drift=same' && [ "$(snap "$H")" = "$before" ] && ok S2-refresh-same-preserves || no S2-refresh-same-preserves "rc=$rc $out"
# Installed reference metadata is outside the source payload and must not make matching code unverifiable.
printf 'version: test-reference\n' > "$APP/.mercury-install-root"
before="$(snap "$H")"; out="$(refresh 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'drift=same' && [ "$(snap "$H")" = "$before" ] && ok S2b-installed-reference-marker-ignored || no S2b-installed-reference-marker-ignored "rc=$rc $out"
rm "$APP/.mercury-install-root"
cp -p "$SRC/bin/mercury-project" "$WORK/saved"; cp -p "$SRC/packaging/manifest.tsv" "$WORK/manifest"
for kind in bytes exec added removed manifest link; do
 case "$kind" in
  bytes) printf '\n# unshipped change\n' >> "$SRC/bin/mercury-project";;
  exec) chmod -x "$SRC/bin/mercury-project";;
  added) printf '# new helper\n' > "$SRC/bin/new-helper";;
  removed) rm "$SRC/bin/mercury-project";;
  manifest) printf 'local-state\texact\tunknown-local\tchanged policy\n' >> "$SRC/packaging/manifest.tsv";;
  link) rm "$SRC/bin/mercury-project"; ln -s mercury "$SRC/bin/mercury-project";;
 esac
 before="$(snap "$H")"; out="$(cmp_source 2>&1)"; rc=$?
 [ "$rc" -eq 1 ] && printf '%s' "$out" | grep -q 'COMPARE result=different' && [ "$(snap "$H")" = "$before" ] && ok "S3-compare-$kind" || no "S3-compare-$kind" "rc=$rc $out"
 out="$(refresh 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'drift=different' && [ "$(snap "$H")" = "$before" ] && ok "S4-refresh-$kind-refused-retained" || no "S4-refresh-$kind-refused-retained" "rc=$rc $out"
 if [ "$kind" = bytes ]; then
  out="$(base env MERCURY_SOURCE_ROOT="$SRC" "$TEST_SHELL" "$APP/bin/mercury-init" "$SRC" --refresh 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'drift=different' && [ "$(snap "$H")" = "$before" ] && ok S4b-source-hint-cannot-mask-drift || no S4b-source-hint-cannot-mask-drift "rc=$rc $out"
 fi
 rm -f "$SRC/bin/mercury-project" "$SRC/bin/new-helper"; cp -p "$WORK/saved" "$SRC/bin/mercury-project"; cp -p "$WORK/manifest" "$SRC/packaging/manifest.tsv"
done
for side in "$SRC" "$APP"; do
 printf 'unknown\n' > "$side/unclassified-local"
 out="$(cmp_source 2>&1)"; rc=$?
 [ "$rc" -eq 3 ] && printf '%s' "$out" | grep -q 'COMPARE result=unverifiable' && ok S5-unknown-either-side-refuses || no S5-unknown-either-side-refuses "rc=$rc $out"
 before="$(snap "$H")"; out="$(refresh 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'drift=unverifiable' && [ "$(snap "$H")" = "$before" ] && ok S5-refresh-unverifiable-refuses || no S5-refresh-unverifiable-refuses "rc=$rc $out"
 rm "$side/unclassified-local"
done
# A failed byte-reader must never turn two unreadable operands into an equality result.
mkdir -p "$H/.local/bin"
cat > "$H/.local/bin/shasum" <<'HASH_SHIM'
#!/usr/bin/env bash
for arg in "$@"; do case "$arg" in */bin/mercury-project) : > "$S6_HASH_GATE"; exit 74;; esac; done
exec /usr/bin/shasum "$@"
HASH_SHIM
chmod +x "$H/.local/bin/shasum"
out="$(base env S6_HASH_GATE="$WORK/hash-hit" "$TEST_SHELL" "$APP/bin/mercury-package" compare --source "$SRC" --reference "$APP" 2>&1)"; rc=$?
[ -f "$WORK/hash-hit" ] && [ "$rc" -eq 3 ] && printf '%s' "$out" | grep -q 'COMPARE result=unverifiable' && ok S5b-hash-reader-failure-refuses || no S5b-hash-reader-failure-refuses "rc=$rc $out"
rm "$H/.local/bin/shasum"
# Failed enumeration must not become an empty, apparently equal payload.
for enumerator in find git; do
 cat > "$H/.local/bin/$enumerator" <<'ENUM_SHIM'
#!/usr/bin/env bash
case "$*" in *rev-parse*) exit 0;; esac
printf 'hit\n' >> "$S6_ENUM_GATE"
exit 74
ENUM_SHIM
 chmod +x "$H/.local/bin/$enumerator"
 rm -f "$WORK/enum-hit"
 out="$(base env S6_ENUM_GATE="$WORK/enum-hit" "$TEST_SHELL" "$APP/bin/mercury-package" compare --source "$SRC" --reference "$APP" 2>&1)"; rc=$?
 [ -s "$WORK/enum-hit" ] && [ "$rc" -eq 3 ] && printf '%s' "$out" | grep -q 'COMPARE result=unverifiable' && ok "S5c-$enumerator-failure-refuses" || no "S5c-$enumerator-failure-refuses" "rc=$rc $out"
 rm "$H/.local/bin/$enumerator"
done
# A state-only home's records are still validated; no fabricated source-drift result.
for d in bin packaging templates tests install.sh; do mv "$SRC/$d" "$WORK/state-only-$d"; done
before="$(snap "$H")"; out="$(refresh 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'drift=not-applicable' && [ "$(snap "$H")" = "$before" ] && ok S6-state-only-refresh || no S6-state-only-refresh "rc=$rc $out"
for d in bin packaging templates tests install.sh; do mv "$WORK/state-only-$d" "$SRC/$d"; done
# No unreachable destructive overlay implementation remains behind refresh's early exits.
if ! grep -Eq '^(refresh_managed_scaffold|restore_managed_scaffold|apply_managed_scaffold|backup_managed_scaffold|managed_refresh_paths)\(\)' "$APP/bin/mercury-init"; then ok S7-no-refresh-overlay; else no S7-no-refresh-overlay; fi
UPROOT="$H/.local/share/mercury"; mkdir -p "$UPROOT"
upd() { base "$TEST_SHELL" "$APP/bin/mercury-update" "$@"; }
before="$(snap "$H")"; out="$(upd --check 2>&1)"; rc=$?
[ "$rc" -eq 12 ] && printf '%s' "$out" | grep -Fq "SOURCE_DEFAULT home=$SRC" && printf '%s' "$out" | grep -q 'result=not-installed' && [ "$(snap "$H")" = "$before" ] && ok S8-unconfigured-source-default-read-only || no S8-unconfigured-source-default-read-only "rc=$rc $out"
# An explicit ROOT, distinct COLLAB and APP must never export the project's collab.
mkdir -p "$WORK/project-collab"
out="$(base env MERCURY_HOME="$SRC" MERCURY_COLLAB="$WORK/project-collab" MERCURY_SOURCE_ROOT="$APP" "$TEST_SHELL" "$APP/bin/mercury-update" --check 2>&1)"; rc=$?
[ "$rc" -eq 12 ] && printf '%s' "$out" | grep -Fq "SOURCE_DEFAULT home=$SRC" && ok S8-root-not-collab-or-app || no S8-root-not-collab-or-app "rc=$rc $out"
mv "$SRC/packaging/frozen-repo" "$WORK/publisher"
out="$(upd --check 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'no update channel configured' && ! printf '%s' "$out" | grep -q SOURCE_DEFAULT && ok S9-consumer-clone-not-source || no S9-consumer-clone-not-source "rc=$rc $out"
mv "$WORK/publisher" "$SRC/packaging/frozen-repo"
for config in empty unknown broken-channel source; do
 case "$config" in
  empty) : > "$UPROOT/update.conf";; unknown) printf 'role=garbage\n' > "$UPROOT/update.conf";;
  broken-channel) printf 'channel=%s\n' "$WORK/no-channel" > "$UPROOT/update.conf";;
  source) printf 'role=source\nsource=%s\n' "$SRC" > "$UPROOT/update.conf";;
 esac
 out="$(upd --check 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && ! printf '%s' "$out" | grep -q SOURCE_DEFAULT && ok "S10-config-$config-no-fallback" || no "S10-config-$config-no-fallback" "rc=$rc $out"
done
rm "$UPROOT/update.conf"
out="$(upd --check --from "$WORK/no-channel" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ! printf '%s' "$out" | grep -q SOURCE_DEFAULT && ok S11-explicit-channel-no-fallback || no S11-explicit-channel-no-fallback "rc=$rc $out"
# The end-to-end default source chain is exercised only in acceptance runs (fast red controls skip it).
if [ "${MERCURY_TEST_SKIP_INSTALL:-0}" != 1 ]; then
 base "$TEST_SHELL" "$APP/bin/mercury-package" build --source "$SRC" --output "$WORK/export" > "$WORK/build.log" 2>&1; rc=$?
 [ "$rc" -eq 0 ] || { no S12-package-build "$(cat "$WORK/build.log")"; printf 'source-home: %s passed, %s failed\n' "$pass" "$fail"; exit 1; }
 base "$TEST_SHELL" "$WORK/export/install.sh" --install --confirm --source "$WORK/export" --workspace "$SRC" --version initial > "$WORK/install.log" 2>&1; rc=$?
 [ "$rc" -eq 0 ] || { no S12-install "$(tail -n 6 "$WORK/install.log")"; exit 1; }
 before="$(snap "$SRC")"; out="$(upd --check 2>&1)"; rc=$?
 [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q SOURCE_DEFAULT && ok S12-default-source-up-to-date || no S12-default-source-up-to-date "rc=$rc $out"
 # A stale app is refreshed from the source home and context is retained. The real updater/installer run.
 printf '\n# source-home update fixture\n' >> "$SRC/bin/mercury-project"; before="$(snap "$SRC")"
 upd --confirm --version from-home > "$WORK/update.log" 2>&1; rc=$?
 [ "$rc" -eq 0 ] && [ "$(snap "$SRC")" = "$before" ] && [ "$(readlink "$UPROOT/current")" = "$UPROOT/versions/from-home" ] && ok S13-real-home-update-preserves || no S13-real-home-update-preserves "rc=$rc $(tail -n 8 "$WORK/update.log")"
 old="$(readlink "$UPROOT/current")"; out="$(upd --confirm 2>&1)"; rc=$?
 [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'action=no-op' && [ "$(readlink "$UPROOT/current")" = "$old" ] && ok S14-repeat-no-op || no S14-repeat-no-op "rc=$rc $out"
 # Existing live deferral is selected by the same source-role branch for the fallback.
 printf '\n# live update fixture\n' >> "$SRC/bin/mercury-project"
 mkdir -p "$SRC/state/live"; printf '%s\n' "$$" > "$SRC/state/live/mercury-live.pid"
 upd --confirm --defer --version deferred-home > "$WORK/deferred.log" 2>&1; rc=$?
 [ "$rc" -eq 0 ] && [ "$(readlink "$UPROOT/current")" = "$old" ] && [ -f "$UPROOT/pending" ] && ok S15-explicit-source-live-deferred || no S15-explicit-source-live-deferred "rc=$rc $(tail -n 8 "$WORK/deferred.log")"
fi
printf '\nsource-home: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
