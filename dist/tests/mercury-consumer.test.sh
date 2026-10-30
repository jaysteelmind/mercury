#!/usr/bin/env bash
# 2026-10-14 — protocol_version: 1: source updates prepare exports without test suites.
# 2026-09-18T22:04:42-05:00 — protocol_version: 1: supported launch fixture before retention baseline
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-09 — protocol_version: 1
# Consumer slice: `mercury update --check | (apply) | --from | --rollback | --prune | --activate-pending`,
# object-level verification with the installed tool, deferred activation, doctor WARNs, launch banner.
# Hermetic: temp HOME, a local "remote" produced by `mercury release` from a fixture source, a consumer
# install root created by the real wrapper from a clone. Battery-only (runs real releases/installs).
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/consumer home"; mkdir -p "$H/.local/bin" "$H/.config/mercury" "$WORK/tmp"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
sha() { shasum -a 256 "$1" | awk '{print $1}'; }
run() { env -i PATH="$PATH" HOME="$H" TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
  GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t "$@"; }
ROOTDIR="$H/.local/share/mercury"; CUR="$ROOTDIR/current"; UBIN="$H/.local/bin"
next_release="v2.0"

# ---- fixture source (stub launcher; build/prepare copy, inventory/status use the real packager) ----
SRC="$WORK/src home"; mkdir -p "$SRC/bin" "$SRC/packaging/frozen-repo" "$SRC/tests" "$SRC/templates/workspace/generic"
cat > "$SRC/bin/mercury" <<STUB
#!/usr/bin/env bash
# fixture launcher; protocol_version: 1
[ -z "\${SENTINEL_ON_EXEC:-}" ] || : > "\$SENTINEL_ON_EXEC"
case "\$1" in
  package) shift
    if [ "\${1:-}" = status ] && [ "\${MUTATE_AFTER_STATUS:-}" = 1 ]; then printf 'drift\n' >> "\$(dirname "\$0")/../tests/t.sh"; fi
    if [ "\${1:-}" = build ] || [ "\${1:-}" = prepare ]; then shift; out=""; src=""
      while [ \$# -gt 0 ]; do case "\$1" in --output) out="\$2"; shift 2;; --source) src="\$2"; shift 2;; *) shift;; esac; done
      mkdir -p "\$out"
      ( cd "\$src" && find . \( -path ./notes -o -path ./packaging/frozen-repo -o -path './.git' \) -prune -o \( -type f -o -type l \) -print ) | sed 's#^\./##' | while IFS= read -r rel; do mkdir -p "\$out/\$(dirname "\$rel")"; cp -pP "\$src/\$rel" "\$out/\$rel"; done
      printf 'BUILD PASS\n'
    else exec "\$(dirname "\$0")/mercury-package" "\$@"; fi ;;
  update) shift; exec "\$(dirname "\$0")/mercury-update" "\$@" ;;
  init) mkdir -p "\$MERCURY_HOME"; printf '1\n' > "\$MERCURY_HOME/PROTOCOL_VERSION"; printf 'startup\n' > "\$MERCURY_HOME/STARTUP.md" ;;
  doctor) shift; exec "\$(dirname "\$0")/mercury-doctor" "\$@" ;;
  *) exit 0 ;;
esac
STUB
chmod +x "$SRC/bin/mercury"
for t in mercury-package mercury-install-state.sh mercury-workspace.sh mercury-resolve.sh mercury-update mercury-update-session mercury-doctor mercury-memory mercury-emit.sh; do cp -p "$ROOT/bin/$t" "$SRC/bin/"; done
printf '#!/usr/bin/env bash\n# fixture static verifier (the real one inspects the real tree; covered by its own suites)\nprintf "ok: verification profile selected: generic (fixture)\\n"\n' > "$SRC/bin/mercury-verify"; chmod +x "$SRC/bin/mercury-verify"
cp -p "$ROOT/install.sh" "$SRC/install.sh"; cp -p "$ROOT/packaging/frozen-repo/"* "$SRC/packaging/frozen-repo/"
printf 'local-profile\tprefix\tpackaging/frozen-repo/\tx\nship\tprefix\tbin/\tx\nship\tprefix\ttests/\tx\nship\tprefix\ttemplates/\tx\nship\tprefix\tpackaging/\tx\nship\texact\tinstall.sh\tx\nship\texact\tPROTOCOL_VERSION\tx\nship\texact\t.gitignore\tx\n' > "$SRC/packaging/manifest.tsv"
printf '1\n' > "$SRC/PROTOCOL_VERSION"; printf 'r1\n' > "$SRC/tests/t.sh"; printf 'startup\n' > "$SRC/templates/workspace/generic/STARTUP.md"; printf 'ignore\n' > "$SRC/.gitignore"
# ---- publisher: distribution repo + bare "remote"
REMOTE="$WORK/remote.git"; DIST="$WORK/dist"; run git init -q --bare "$REMOTE"; run git -C "$REMOTE" symbolic-ref HEAD refs/heads/main; run git clone -q "$REMOTE" "$DIST" 2>/dev/null
( cd "$DIST" && printf 'MIT\n' > LICENSE && printf '# d\n' > README.md && run git add -A && run git commit -q -m init && run git branch -q -M main && run git push -q origin main 2>/dev/null )
release() { run MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/none/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale "$@" > "$WORK/release.log" 2>&1 && ( cd "$DIST" && run MERCURY_DIST_REMOTE_ALLOWLIST="$REMOTE" git push -q origin main --follow-tags 2>/dev/null ); }
release --version v2026.9.23.3 || { echo "FATAL: first release failed:"; grep -vE '^(INCLUDE|EXCLUDE|ADDED|LINK_OK)' "$WORK/release.log" | tail -25; exit 1; }
R1="$(run git -C "$DIST" rev-parse HEAD)"
# ---- consumer bootstrap through the OUTER wrapper from a fresh clone (legacy path)
CLONE="$WORK/clone"; run git clone -q "$REMOTE" "$CLONE" 2>/dev/null
( cd "$CLONE" && run "$TEST_SHELL" ./install.sh --bin-dir "$UBIN" --project "$WORK" > "$WORK/bootstrap.log" 2>&1 ) || { echo "FATAL: bootstrap install failed: $(tail -5 "$WORK/bootstrap.log")"; exit 1; }
V1="$(readlink "$CUR")"; grep -q "^release: v2026.9.23.3$" "$V1/.mercury-install-root" && ok V-legacy-bootstrap || no V-legacy-bootstrap; [ -n "$V1" ] && ok C0-bootstrap-install-via-wrapper || no C0-bootstrap "$(tail -3 "$WORK/bootstrap.log")"
upd() { run "$TEST_SHELL" "$CUR/bin/mercury-update" "$@"; }   # the INSTALLED updater, as PATH would resolve it
digest() { ( cd "$1" && find . \( -type f -o -type l \) -print | LC_ALL=C sort | while IFS= read -r f; do if [ -L "$f" ]; then printf 'L %s %s\n' "$f" "$(readlink "$f")"; else printf 'F %s %s %s\n' "$f" "$(sha "$f")" "$( [ -x "$f" ] && echo x || echo - )"; fi; done ) | shasum -a 256 | awk '{print $1}'; }
mkdir -p "$H/.claude/projects/-home-x" "$H/.mercury-proj"; printf 'native\n' > "$H/.claude/projects/-home-x/transcript.jsonl"; printf 'collab\n' > "$H/.mercury-proj/HANDOFF.md"; printf 'row\n' > "$H/.config/mercury/projects.tsv"
retained() { digest "$H/.mercury"; digest "$H/.mercury-proj"; digest "$H/.claude"; sha "$H/.config/mercury/projects.tsv"; }
# 2026-09-18T18:20:56-05:00 — protocol_version: 1: F4 scaffold once BEFORE retention baseline.
mkdir -p "$H/.mercury"; printf 'startup\n' > "$H/.mercury/STARTUP.md"; printf 'proto\n' > "$H/.mercury/PROTOCOL.md"; printf '1\n' > "$H/.mercury/PROTOCOL_VERSION"
# The older-wrapper fixture above deliberately creates a legacy scaffold. Operational launch probes
# need a complete v2 boundary. Prepare its marker/self record with the REAL initializer, naming the
# final home, then install only those fixture objects BEFORE taking the immutable retention baseline.
LAUNCH_SEED="$WORK/launch-seed"
run "$TEST_SHELL" "$ROOT/bin/mercury-init" "$LAUNCH_SEED" --layout v2 --final-home "$H/.mercury" > "$WORK/launch-seed.log" 2>&1 || { echo "FATAL v2 launch fixture: $(tail -3 "$WORK/launch-seed.log")"; exit 1; }
cp -p "$LAUNCH_SEED/.mercury-home" "$H/.mercury/.mercury-home"
cp -a "$LAUNCH_SEED/projects" "$H/.mercury/projects"
run "$TEST_SHELL" -c 'source "$1"; mercury_home_boundary "$2"' _ "$ROOT/bin/mercury-resolve.sh" "$H/.mercury" >/dev/null 2>&1 || { echo 'FATAL incomplete v2 launch fixture'; exit 1; }
before_ret="$(retained)"

# B1/B5: the wrapper bootstrapped the channel from its clone's origin into the INSTALL ROOT's update.conf
CONF="$ROOTDIR/update.conf"
if [ -f "$CONF" ] && [ "$(stat -c %a "$CONF")" = 600 ] && grep -q "^channel=$REMOTE$" "$CONF" && grep -q '^ref=main$' "$CONF" && [ ! -e "$H/.config/mercury/update.conf" ]; then ok B1-wrapper-bootstraps-channel-under-install-root; else no B1-wrapper-bootstrap "$(cat "$CONF" 2>/dev/null)"; fi
grep -q "^inventory_hash: [0-9a-f]\{64\}$" "$V1/.mercury-install-root" && grep -q "^channel_commit: $R1$" "$V1/.mercury-install-root" && grep -q "^release: v2026.9.23.3$" "$V1/.mercury-install-root" && ok B1-bootstrap-marker-carries-identity || no B1-bootstrap-marker "$(cat "$V1/.mercury-install-root")"

# C3: credentials in a channel URL refused before any network; token never in conf/output; mixed modes refused
out="$(upd --check --from 'https://user:tok3n@example.invalid/mercury.git' 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ! echo "$out" | grep -q 'tok3n' && grep -q "^channel=$REMOTE$" "$CONF" && ok C3-credentialed-url-refused-unlogged || no C3-credentialed-url "rc=$rc $out"
out="$(upd --check --source "$SRC" --from "$REMOTE" 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && ok N1-source-with-from-refused || no N1-source-from "rc=$rc $out"
out="$(upd --dry-run --source "$SRC" --save 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && grep -q "^channel=$REMOTE$" "$CONF" && ok N1-source-with-save-refused-conf-untouched || no N1-source-save "rc=$rc"

# C1: not-installed -> 12 (temp root without current); up-to-date -> 0 with the bootstrapped channel (no flags)
out="$(run "$TEST_SHELL" "$CUR/bin/mercury-update" --check --from "$REMOTE" --installed "$WORK/nowhere/current" 2>&1)"; rc=$?
[ "$rc" -eq 12 ] && echo "$out" | grep -q 'result=not-installed' && ok C1-check-not-installed-exit-12 || no C1-not-installed "rc=$rc $out"
out="$(upd --check 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && echo "$out" | grep -q 'result=up-to-date' && echo "$out" | grep -q 'writes=cache' && [ -f "$ROOTDIR/update-check.tsv" ] && [ "$(readlink "$CUR")" = "$V1" ] && [ -d "$ROOTDIR/dist" ]; then ok C1-check-up-to-date-no-flags-writes-cache; else no C1-up-to-date "rc=$rc $out"; fi
# explicit switch of channel with --save (never silent); a second root stays isolated
out="$(upd --check --from "$REMOTE" --ref main --save 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && grep -q "^channel=$REMOTE$" "$CONF" && ok C1-explicit-save-rewrites-conf || no C1-save "rc=$rc"
# fetch failure -> 11, app untouched, cache line keeps the last good result
out="$(upd --check --from "$WORK/does-not-exist.git" 2>&1)"; rc=$?
[ "$rc" -eq 11 ] && echo "$out" | grep -q 'result=fetch-failed' && [ "$(readlink "$CUR")" = "$V1" ] && ok C1-check-fetch-failed-exit-11 || no C1-fetch-failed "rc=$rc $out"
# second release -> available (10), nothing installed yet
printf 'r2\n' > "$SRC/tests/t.sh"; release || no C1-second-release "$(tail -3 "$WORK/release.log")"; R2="$(run git -C "$DIST" rev-parse HEAD)"
out="$(upd --check 2>&1)"; rc=$?
[ "$rc" -eq 10 ] && echo "$out" | grep -q 'result=available' && echo "$out" | grep -q "commit=$R2" && [ "$(readlink "$CUR")" = "$V1" ] && ok C1-check-available-exit-10 || no C1-available "rc=$rc $out"
# 2026-09-21 — protocol_version: 1: release updates reuse the verified distribution.
out="$(upd --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q 'prebuilt-release' && ! echo "$out" | grep -q 'COMMAND.*package build' && ok FAST-dry-run-plans-prebuilt-install || no FAST-dry-run "rc=$rc $out"
# C8: launch banner from the cache, no network (git shim that fails on fetch is NOT invoked by dry-run)
printf '#!/usr/bin/env bash\ncase " $* " in *" fetch "*) echo NETWORK >&2; exit 99;; esac; exec %s "$@"\n' "$(command -v git)" > "$H/.local/bin/git"; chmod +x "$H/.local/bin/git"
# Inherited bindings never select a launch. Menu 0 plans a provisional record in the complete v2
# default home; dry-run is menu-less and must report cached update state without writing or fetching.
out="$(run MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$H/.mercury" MERCURY_PROJECT="$WORK" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_CLAUDE_BIN=/bin/true MERCURY_JAIHARNESS_BIN=/bin/true "$TEST_SHELL" "$ROOT/bin/mercury" --select 0 --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q 'update available' && ! echo "$out" | grep -q NETWORK && ok C8-launch-banner-from-cache-no-fetch || no C8-banner "rc=$rc $(echo "$out" | grep -iE 'update|NETWORK' | head -3)"
rm -f "$H/.local/bin/git"

# Verified bytes may not change between status and installation.
out="$(run MUTATE_AFTER_STATUS=1 "$TEST_SHELL" "$CUR/bin/mercury-update" --defer 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -q 'candidate changed after verification' && [ "$(readlink "$CUR")" = "$V1" ] && ! echo "$out" | grep -q INSTALL_START && ok FAST-drift-after-verification-refused || no FAST-post-verification-drift "rc=$rc $out"

# C2: one-command apply -> new version <release>-<sha>, marker fields, current repointed, log row; the fetched code never ran before verification
printf 'x\n' >> "$SRC/tests/t.sh"   # keep source moving for later releases
sentinel="$WORK/ran-before-verify"
out="$(run SENTINEL_ON_EXEC="$sentinel" "$TEST_SHELL" "$CUR/bin/mercury-update" --defer 2>&1)"; rc=$?
V2="$(readlink "$CUR")"
if [ "$rc" -eq 0 ] && [ "$V2" != "$V1" ] && [ -f "$V2/.mercury-install-root" ] && grep -q '^inventory_hash: [0-9a-f]\{64\}$' "$V2/.mercury-install-root" && grep -q "^release: $next_release$" "$V2/.mercury-install-root" && grep -q "^channel_commit: $R2$" "$V2/.mercury-install-root" \
   && case "$(basename "$V2")" in "$next_release"*-"$(run git -C "$DIST" rev-parse --short HEAD)") true;; *) false;; esac && grep -q 'result=success' "$ROOTDIR/update.log"; then ok C2-one-command-update-installs-release; else no C2-apply "rc=$rc V2=$V2 $(echo "$out" | tail -4)"; fi
echo "$out" | grep -q 'UPDATE_PACKAGE mode=prebuilt-release' && ! echo "$out" | grep -q 'BUILD PASS' && ok FAST-release-skips-rebuild || no FAST-release-rebuilt "$out"
echo "$out" | grep -q 'VERIFY source_check' && echo "$out" | grep -q 'VERIFY installed_mercury_sha' && ok FAST-local-install-checks-retained || no FAST-missing-install-checks "$out"
[ "$(run "$V2/bin/mercury-package" hash --skip-marker "$V2" | sed -n 's/^inventory_hash=//p')" = "$(run git -C "$DIST" show "$R2:RELEASE-MANIFEST.tsv" | shasum -a 256 | awk '{print $1}')" ] && ok FAST-installed-bytes-match-release || no FAST-inventory-mismatch
[ -f "$sentinel" ] && rm -f "$sentinel"   # the fixture launcher runs AFTER verification (build gates); assert order via the tamper case below
out="$(upd 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q 'result=up-to-date' && [ "$(readlink "$CUR")" = "$V2" ] && ok C2-rerun-is-no-op || no C2-rerun "rc=$rc $out"
[ "$(retained)" = "$before_ret" ] && ok C9-retention-digest-unchanged-after-update || no C9-retention-update
# tampered remote commit (payload changed, manifest stale): refused, nothing executed from it, nothing installed
TAMPER="$WORK/tamper"; run git clone -q "$REMOTE" "$TAMPER" 2>/dev/null
( cd "$TAMPER" && printf 'evil\n' >> dist/bin/mercury && run git commit -q -am 'tamper' && run git push -q origin main 2>/dev/null ) || true
out="$(run SENTINEL_ON_EXEC="$sentinel" "$TEST_SHELL" "$CUR/bin/mercury-update" --defer 2>&1)"; rc=$?
[ "$rc" -eq 3 ] && echo "$out" | grep -q 'result=unverifiable' && [ ! -e "$sentinel" ] && [ "$(readlink "$CUR")" = "$V2" ] && ok C2-tampered-remote-refused-before-execution || no C2-tampered "rc=$rc sentinel=$( [ -e "$sentinel" ] && echo RAN) $(echo "$out" | tail -2)"
( cd "$TAMPER" && run git reset -q --hard "$R2" && run git push -q -f origin main 2>/dev/null )
# rewind: remote reset to the FIRST release -> refused (commit not a descendant of the installed channel_commit)
( cd "$TAMPER" && run git reset -q --hard "$R1" && run git push -q -f origin main 2>/dev/null )
out="$(upd --check 2>&1)"; rc=$?
[ "$rc" -eq 3 ] && echo "$out" | grep -qi 'rewind' && ok C1-rewind-refused || no C1-rewind "rc=$rc $out"
( cd "$TAMPER" && run git reset -q --hard "$R2" && run git push -q -f origin main 2>/dev/null )
# commit without manifest (pre-release history) -> unverifiable
( cd "$TAMPER" && run git rm -q RELEASE-MANIFEST.tsv && run git commit -q -m 'no manifest' && run git push -q origin main 2>/dev/null )
out="$(upd --check 2>&1)"; rc=$?
[ "$rc" -eq 3 ] && ok C1-missing-manifest-unverifiable || no C1-missing-manifest "rc=$rc $out"
( cd "$TAMPER" && run git reset -q --hard "$R2" && run git push -q -f origin main 2>/dev/null )
# the cache can never push
out="$(cd "$ROOTDIR/dist" && run git push origin refs/mercury/candidate:refs/heads/junk 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ! run git -C "$REMOTE" rev-parse --verify -q refs/heads/junk >/dev/null 2>&1 && ok C3-cache-cannot-push || no C3-cache-push "rc=$rc $out"

# A2: precedence — --source wins over --from and the saved channel; inherited stale bindings do not choose a source
SRC2="$WORK/src2"; cp -pR "$SRC" "$SRC2"; printf 'local\n' > "$SRC2/tests/t.sh"
out="$(run MERCURY_HOME="$H/.mercury-proj" MERCURY_PROJECT="$WORK/stale" "$TEST_SHELL" "$CUR/bin/mercury-update" --dry-run --source "$SRC2" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q "^UPDATE source=$SRC2 " && ! echo "$out" | grep -q 'channel=' && ok A2-source-precedes-channel || no A2-precedence "rc=$rc $(echo "$out" | head -2)"
echo "$out" | grep -q 'COMMAND.*package prepare' && ! echo "$out" | grep -q 'COMMAND.*package build' && ok FAST-source-prepares-without-tests || no FAST-source-ran-build "$out"
[ "$(retained)" = "$before_ret" ] && ok A2-inherited-bindings-change-nothing || no A2-inherited "digest changed"

# 2026-09-21 — protocol_version: 1: deferral is now explicit; normal shutdown is tested by mercury-update-stop.
# C4: live coordinator + --defer -> staged + pending; --activate-now publishes; activate-pending when idle; revalidation
printf 'r3\n' > "$SRC/tests/t.sh"; release || no C4-third-release "$(tail -3 "$WORK/release.log")"; R3="$(run git -C "$DIST" rev-parse HEAD)"
LIVE="$WORK/live"; mkdir -p "$LIVE"; sleep 300 & lp=$!; printf '%s\n' "$lp" > "$LIVE/mercury-live.pid"
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --defer 2>&1)"; rc=$?
PEND="$(sed -n 's/^candidate=//p' "$ROOTDIR/pending" 2>/dev/null)"
if [ "$rc" -eq 0 ] && echo "$out" | grep -q 'result=staged' && [ -f "$ROOTDIR/pending" ] && [ -n "$PEND" ] && [ -f "$PEND/.mercury-install-root" ] && [ "$(readlink "$CUR")" = "$V2" ] \
   && grep -q "^expected_current=$V2$" "$ROOTDIR/pending" && grep -q '^inventory_hash=[0-9a-f]\{64\}$' "$ROOTDIR/pending" && grep -q "^channel_commit=$R3$" "$ROOTDIR/pending"; then ok C4-live-session-stages-and-defers-with-bound-record; else no C4-stage "rc=$rc pend=$PEND $(cat "$ROOTDIR/pending" 2>/dev/null) $(echo "$out" | tail -3)"; fi
# B2: payload AND marker jointly tampered (marker hash rewritten to match) -> still refused against the PENDING hash
[ -n "$PEND" ] && [ -d "$PEND" ] || { no C4-candidate-missing "no staged candidate; the tamper cases below are skipped"; PEND="$WORK/no-candidate"; mkdir -p "$PEND/tests" "$PEND/bin"; : > "$PEND/tests/t.sh"; : > "$PEND/bin/mercury"; : > "$PEND/.mercury-install-root"; }
cp -p "$PEND/.mercury-install-root" "$WORK/marker.keep"; printf 'joint\n' >> "$PEND/tests/t.sh"; jh="$(run "$CUR/bin/mercury-package" hash "$PEND" 2>/dev/null | sed -n 's/^inventory_hash=//p')"; sed -i "s/^inventory_hash: .*/inventory_hash: $jh/" "$PEND/.mercury-install-root"
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-now 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(readlink "$CUR")" = "$V2" ] && [ -f "$ROOTDIR/pending" ] && ok B2-joint-payload-marker-tamper-refused-against-pending-hash || no B2-joint-tamper "rc=$rc $(echo "$out" | tail -2)"
cp -p "$WORK/marker.keep" "$PEND/.mercury-install-root"; ( cd "$PEND" && [ "$PWD" = "$PEND" ] && head -c -6 tests/t.sh > tests/t.fix && mv tests/t.fix tests/t.sh )
# B2: current moved by another operation -> stale pending refused (expected current mismatch), never undoes it
run "$TEST_SHELL" "$CUR/bin/mercury-update" --rollback --to "$V1" --activate-now >/dev/null 2>&1
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-now 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(readlink "$CUR")" = "$V1" ] && echo "$out" | grep -qi 'expected' && ok B2-stale-pending-refused-after-current-moved || no B2-stale-pending "rc=$rc cur=$(readlink "$CUR") $(echo "$out" | tail -2)"
run "$TEST_SHELL" "$CUR/bin/mercury-update" --rollback --to "$V2" --activate-now >/dev/null 2>&1; sed -i "s#^expected_current=.*#expected_current=$V2#" "$ROOTDIR/pending"
out="$(run MERCURY_LIVE_DIR="$LIVE" MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$H/.mercury" MERCURY_PROJECT="$WORK" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_CLAUDE_BIN=/bin/true MERCURY_JAIHARNESS_BIN=/bin/true "$TEST_SHELL" "$ROOT/bin/mercury" --select 0 --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q 'pending' && [ "$(readlink "$CUR")" = "$V2" ] && ok C4-dry-run-reports-pending-without-activating || no C4-dryrun-pending "$(echo "$out" | grep -i pending)"
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-pending 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(readlink "$CUR")" = "$V2" ] && [ -f "$ROOTDIR/pending" ] && ok C4-activate-pending-refuses-while-live || no C4-activate-live "rc=$rc $out"
printf 'tamper\n' >> "$PEND/bin/mercury"
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-now 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(readlink "$CUR")" = "$V2" ] && [ -f "$ROOTDIR/pending" ] && echo "$out" | grep -qi 'revalidat\|inventory' && ok C4-tampered-pending-refused-at-activation || no C4-tamper-pending "rc=$rc $out"
( cd "$PEND" && [ "$PWD" = "$PEND" ] && head -c -7 bin/mercury > bin/mercury.fix && mv bin/mercury.fix bin/mercury && chmod +x bin/mercury )
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-now 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(readlink "$CUR")" = "$PEND" ] && [ ! -e "$ROOTDIR/pending" ] && grep -q 'result=activate' "$ROOTDIR/update.log" && [ "$(cat "$ROOTDIR/previous" 2>/dev/null)" = "$V2" ] && ok C4-activate-now-publishes-with-live-note-and-previous || no C4-activate-now "rc=$rc prev=$(cat "$ROOTDIR/previous" 2>/dev/null) $(echo "$out" | tail -3)"
V3="$PEND"
kill $lp 2>/dev/null; wait $lp 2>/dev/null
# idle activation path: stage again (new release), kill the fake coordinator, activate-pending succeeds
printf 'r4\n' > "$SRC/tests/t.sh"; release || no C4-fourth-release "$(tail -3 "$WORK/release.log")"
sleep 300 & lp=$!; printf '%s\n' "$lp" > "$LIVE/mercury-live.pid"
run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --defer >/dev/null 2>&1; kill $lp 2>/dev/null; wait $lp 2>/dev/null
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-pending 2>&1)"; rc=$?
V4="$(readlink "$CUR")"
[ "$rc" -eq 0 ] && [ "$V4" != "$V3" ] && [ ! -e "$ROOTDIR/pending" ] && ok C4-activate-pending-when-idle || no C4-activate-idle "rc=$rc $out"
out="$(run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-pending 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q 'pending=none' && ok C4-activate-pending-no-op-without-pending || no C4-activate-noop "rc=$rc $out"

# C5: rollback to the previous target; --to unknown refused; legacy snapshot activatable with a note; schema downgrade refused
[ "$(cat "$ROOTDIR/previous")" = "$V3" ] && ok B3-previous-file-durable-after-activation || no B3-previous "$(cat "$ROOTDIR/previous" 2>/dev/null)"
out="$(upd --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(readlink "$CUR")" = "$V3" ] && grep -q 'result=rollback' "$ROOTDIR/update.log" && [ "$(cat "$ROOTDIR/previous")" = "$V4" ] && ok C5-rollback-to-previous-swaps-previous || no C5-rollback "rc=$rc $(echo "$out" | tail -3)"
# B3: SIGKILL immediately after the current swap (perl shim on the rename to current): previous + current consistent on retry; rollback still works
printf '#!/usr/bin/env bash\nif [ "${1:-}" = -e ] && [ $# -eq 4 ]; then case "$2" in *"rename("*) if [ "$4" = "%s" ]; then "%s" "$@"; rc=$?; p=$PPID; top=""; while [ "$p" -gt 1 ]; do if ps -o args= -p "$p" | grep -q "install.sh"; then top=$p; p=$(ps -o ppid= -p "$p" | tr -d " "); else break; fi; done; [ -n "$top" ] && kill -KILL "$top"; exit $rc; fi;; esac; fi\nexec "%s" "$@"\n' "$CUR" "$(command -v perl)" "$(command -v perl)" > "$H/.local/bin/perl"; chmod +x "$H/.local/bin/perl"
out="$(upd --rollback --to "$V4" 2>&1)"; krc=$?; rm -f "$H/.local/bin/perl"; sleep 2
out2="$(upd --rollback --to "$V4" 2>&1)"; rc2=$?
[ "$(readlink "$CUR")" = "$V4" ] && [ "$(cat "$ROOTDIR/previous")" = "$V3" ] && [ ! -e "$ROOTDIR/.install-transaction" ] && ok B3-kill-after-current-swap-recovers-previous-consistently || no B3-kill-after-swap "krc=$krc rc2=$rc2 cur=$(readlink "$CUR") prev=$(cat "$ROOTDIR/previous" 2>/dev/null) $(echo "$out2" | tail -2)"
upd --rollback --to "$V3" >/dev/null 2>&1
out="$(upd --rollback --to "$ROOTDIR/versions/nope" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(readlink "$CUR")" = "$V3" ] && ok C5-rollback-unknown-target-refused || no C5-rollback-unknown "rc=$rc"
LEG="$ROOTDIR/versions/legacy-dev"; cp -pR "$V1" "$LEG"; printf 'protocol_version: 1\nversion: legacy-dev\n' > "$LEG/.mercury-install-root"
FOREIGN="$ROOTDIR/versions/foreign"; cp -pR "$V1" "$FOREIGN"; printf 'protocol_version: 1\nversion: something-else\n' > "$FOREIGN/.mercury-install-root"
out="$(upd --rollback --to "$FOREIGN" 2>&1)"; rc=$?; [ "$rc" -ne 0 ] && [ "$(readlink "$CUR")" = "$V3" ] && ok N2-unmanaged-marker-not-activatable || no N2-unmanaged "rc=$rc"; rm -rf "$FOREIGN"
out="$(upd --rollback --to "$LEG" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(readlink "$CUR")" = "$LEG" ] && echo "$out" | grep -q 'activate.legacy=1' && ok C5-legacy-snapshot-activatable-with-note || no C5-legacy "rc=$rc $(echo "$out" | tail -2)"
upd --rollback --to "$V4" >/dev/null 2>&1
printf 'state_schema: 0\n' >> "$LEG/.mercury-install-root"
out="$(upd --rollback --to "$LEG" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'schema' && [ "$(readlink "$CUR")" = "$V4" ] && ok C5-schema-downgrade-refused || no C5-schema "rc=$rc $out"
out="$(upd --rollback --to "$LEG" --allow-downgrade 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(readlink "$CUR")" = "$LEG" ] && ok C5-schema-downgrade-allowed-explicitly || no C5-schema-allow "rc=$rc"
upd --rollback --to "$V3" >/dev/null 2>&1; upd --rollback --to "$V4" >/dev/null 2>&1   # previous=V3 (protected) before prune
[ "$(retained)" = "$before_ret" ] && ok C9-retention-digest-unchanged-after-rollbacks || no C9-retention-rollback

# C6: prune keeps current, previous (rollback target), live-referenced, pending, N newest; preview first; residue reported not deleted
mkdir -p "$ROOTDIR/versions/.mercury-stage.abc"; printf 'x\n' > "$ROOTDIR/versions/.mercury-stage.abc/f"; mkdir -p "$ROOTDIR/versions/not-mercury"; printf 'keep\n' > "$ROOTDIR/versions/not-mercury/f"
sleep 300 & lp2=$!   # fake "mercury-live run" process referencing V1 by path: use a bash -c with the path in its argv
( exec -a "bash $V1/bin/mercury-live run" sleep 300 ) & lp3=$!
out="$(upd --prune --keep 1 2>&1)"; rc=$?
nver="$(ls "$ROOTDIR/versions" | wc -l | tr -d ' ')"
[ "$rc" -eq 0 ] && echo "$out" | grep -q 'PRUNE_PLAN' && [ "$nver" = "$(ls "$ROOTDIR/versions" | wc -l | tr -d ' ')" ] && ok C6-prune-preview-deletes-nothing || no C6-preview "rc=$rc $out"
ln -s "$V1" "$ROOTDIR/versions/alias-link"
out="$(upd --prune --keep 1 --confirm 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ -d "$V4" ] && [ -d "$V3" ] && [ -d "$LEG" ] && [ -d "$V1" ] && [ -d "$ROOTDIR/versions/.mercury-stage.abc" ] && [ -d "$ROOTDIR/versions/not-mercury" ] && [ -L "$ROOTDIR/versions/alias-link" ] && [ ! -d "$V2" ] && grep -q 'result=prune' "$ROOTDIR/update.log" && echo "$out" | grep -q 'not-mercury' && echo "$out" | grep -q 'legacy'; then ok C6-prune-keeps-current-previous-live-legacy-and-residue; else no C6-prune "rc=$rc $(ls "$ROOTDIR/versions" | tr '\n' ' ') $(echo "$out" | tail -3)"; fi
out="$(upd --prune --keep 1 --include-legacy --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ ! -d "$LEG" ] && [ -d "$V1" ] && ok C6-prune-include-legacy-deletes-legacy-not-live || no C6-prune-legacy "rc=$rc $(ls "$ROOTDIR/versions" | tr '\n' ' ')"
kill $lp2 $lp3 2>/dev/null; wait $lp2 $lp3 2>/dev/null
printf '#!/usr/bin/env bash\nexit 1\n' > "$H/.local/bin/ps"; chmod +x "$H/.local/bin/ps"   # the tools prepend $HOME/.local/bin
out="$(upd --prune --keep 0 --confirm --include-legacy 2>&1)"; rc=$?; rm -f "$H/.local/bin/ps"
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'liveness\|process' && [ -d "$V1" ] && ok C6-prune-refuses-when-liveness-unknown-no-override || no C6-prune-nops "rc=$rc $out"
[ "$(retained)" = "$before_ret" ] && ok C9-retention-digest-unchanged-after-prune || no C9-retention-prune

# B5: a custom install root (spaces) driven from an unrelated cwd with stale inherited bindings stays self-contained
CR="$WORK/custom root"; mkdir -p "$CR/bin dir"; CCLONE="$WORK/cclone"; run git clone -q "$REMOTE" "$CCLONE" 2>/dev/null
( cd "$CCLONE" && run "$TEST_SHELL" ./install.sh --current-link "$CR/current" --install-dir "$CR/versions/first" --bin-dir "$CR/bin dir" --workspace "$CR/ws" --project "$WORK" > "$WORK/custom.log" 2>&1 ) || no B5-custom-root-install "$(tail -3 "$WORK/custom.log")"
cupd() { ( cd /tmp && run MERCURY_HOME="$H/.mercury-proj" MERCURY_PROJECT="$WORK/stale" "$TEST_SHELL" "$CR/current/bin/mercury-update" --installed "$CR/current" --bin-dir "$CR/bin dir" "$@" ); }
[ -f "$CR/update.conf" ] && grep -q "^channel=$REMOTE$" "$CR/update.conf" && ok B5-custom-root-has-own-conf || no B5-custom-conf "$(ls "$CR")"
printf 'cr1\n' > "$SRC/tests/t.sh"; release || true; o1="$(cupd 2>&1)"; c1="$(readlink "$CR/current")"
printf 'cr2\n' > "$SRC/tests/t.sh"; release || true; o2="$(cupd 2>&1)"; c2="$(readlink "$CR/current")"
o3="$(cupd --rollback 2>&1)"; c3="$(readlink "$CR/current")"
out="$(cupd --prune --keep 0 --confirm 2>&1)"; rc=$?
if [ -n "$c1" ] && [ "$c2" != "$c1" ] && [ "$c3" = "$c1" ] && [ "$rc" -eq 0 ] && [ -d "$c1" ] && [ -d "$c2" ] && [ -f "$CR/previous" ] && [ -f "$CR/update-check.tsv" ] && [ ! -e "$ROOTDIR/previous.custom" ] && [ "$(readlink "$CUR")" = "$V4" ]; then ok B5-custom-root-update-rollback-prune-isolated; else no B5-custom-root "rc=$rc c1=$c1 c2=$c2 c3=$c3 | u1: $(echo "$o1" | tail -2) | u2: $(echo "$o2" | tail -2) | rb: $(echo "$o3" | tail -2) | $(echo "$out" | tail -2)"; fi
[ "$(retained)" = "$before_ret" ] && ok C9-retention-digest-unchanged-after-custom-root || no C9-retention-custom

# C7: doctor WARNs (update.available from the cache, update.pending, install.residue); none on a clean root
printf 'r5\n' > "$SRC/tests/t.sh"; release || true; upd --check >/dev/null 2>&1
out="$(run MERCURY_HOME="$H/.mercury" MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-doctor" --profile generic 2>&1)"
echo "$out" | grep -q 'WARN update.available' && echo "$out" | grep -q 'WARN install.residue' && ! echo "$out" | grep -q 'WARN update.pending' && ok C7-doctor-warns-available-and-residue || no C7-doctor "$(echo "$out" | grep -E 'update\.|residue' | head -4)"
rm -rf "$ROOTDIR/versions/.mercury-stage.abc"; sleep 300 & lp=$!; printf '%s\n' "$lp" > "$LIVE/mercury-live.pid"; run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --defer >/dev/null 2>&1; kill $lp 2>/dev/null; wait $lp 2>/dev/null
out="$(run MERCURY_HOME="$H/.mercury" MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-doctor" --profile generic 2>&1)"
echo "$out" | grep -q 'WARN update.pending' && ok C7-doctor-warns-pending || no C7-doctor-pending "$(echo "$out" | grep -E 'update\.' | head -3)"
run MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-update" --activate-pending >/dev/null 2>&1
out="$(run MERCURY_HOME="$H/.mercury" MERCURY_LIVE_DIR="$LIVE" "$TEST_SHELL" "$CUR/bin/mercury-doctor" --profile generic 2>&1)"
! echo "$out" | grep -qE 'WARN (update\.|install\.residue)' && ok C7-doctor-clean-after-activation || no C7-doctor-clean "$(echo "$out" | grep -E 'update\.|residue' | head -3)"

# C10: concurrency — a second update while the first holds the install lock is refused (gate via a slow doctor in the candidate? use the cache lock: hold it with perl)
printf 'r6\n' > "$SRC/tests/t.sh"; release || true
perl -MFcntl=:flock -e 'open(my $f,"+<",$ARGV[0]) or open($f,">",$ARGV[0]); flock($f,LOCK_EX) or die; sleep 5' "$ROOTDIR/dist.lock" & hp=$!; sleep 1
out="$(upd --check 2>&1)"; rc=$?; wait $hp 2>/dev/null
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'another operation holds' && ok C10-cache-lock-serializes-checks || no C10-cache-lock "rc=$rc $out"
# partial fetch: git killed mid-fetch -> cache stays usable; next check works
printf '#!/usr/bin/env bash\ncase " $* " in *" fetch "*) kill -KILL $$;; esac; exec %s "$@"\n' "$(command -v git)" > "$H/.local/bin/git"; chmod +x "$H/.local/bin/git"
out="$(upd --check 2>&1)"; rc=$?; rm -f "$H/.local/bin/git"
out2="$(upd --check 2>&1)"; rc2=$?
[ "$rc" -ne 0 ] && [ "$rc2" -eq 10 ] && ok C10-partial-fetch-recovers-on-next-check || no C10-partial-fetch "rc=$rc rc2=$rc2 $(echo "$out2" | tail -1)"

# ===== Revision round (jaiharness.slice3.validation.md B1-B5/N1): independent counterexamples as load-bearing
# cases after a working bootstrap. Fresh homes bootstrapped by the wrapper from the r1 clone; the channel
# head is the newest release, so one no-flag update yields two retained versions.
runh() { local h="$1"; shift; env -i PATH="$PATH" HOME="$h" TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
  GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t "$@"; }
newhome() { NH="$WORK/$1"; NR="$NH/.local/share/mercury"; mkdir -p "$NH/.local/bin"
  ( cd "$CLONE" && runh "$NH" "$TEST_SHELL" ./install.sh --bin-dir "$NH/.local/bin" --project "$WORK" > "$WORK/$1.install.log" 2>&1 ) || { no "newhome-$1" "$(tail -3 "$WORK/$1.install.log")"; return 1; }; }
nupd() { runh "$NH" "$TEST_SHELL" "$NR/current/bin/mercury-update" --defer "$@"; }
kill_shim() { # HOME LINK: SIGKILL the installer right after its rename onto LINK (the current commit point)
  printf '#!/usr/bin/env bash\nif [ "${1:-}" = -e ] && [ $# -eq 4 ]; then case "$2" in *"rename("*) if [ "$4" = "%s" ]; then "%s" "$@"; rc=$?; p=$PPID; top=""; while [ "$p" -gt 1 ]; do if ps -o args= -p "$p" | grep -q "install.sh"; then top=$p; p=$(ps -o ppid= -p "$p" | tr -d " "); else break; fi; done; [ -n "$top" ] && kill -KILL "$top"; exit $rc; fi;; esac; fi\nexec "%s" "$@"\n' "$2" "$(command -v perl)" "$(command -v perl)" > "$1/.local/bin/perl"; chmod +x "$1/.local/bin/perl"; }
LIVE2="$WORK/live2"; mkdir -p "$LIVE2"

# ===== S1 transition (N1 on the source host): a role=source root defers while a session is live — stage +
# pending like the channel path; --activate-pending when idle; --activate-now overrides. Red before the fix
# (the source-role path activated immediately while live).
if newhome rev-src; then
  nupd --save --role source --from "$SRC" >/dev/null 2>&1; grep -q '^role=source$' "$NR/update.conf" || no SRC-setup "$(cat "$NR/update.conf" 2>/dev/null)"
  printf 'src-live\n' > "$SRC/tests/t.sh"; cur0="$(readlink "$NR/current")"
  mkdir -p "$NH/.mercury/state/live"; sleep 300 & lps=$!; printf '%s\n' "$lps" > "$NH/.mercury/state/live/mercury-live.pid"
  out="$(nupd 2>&1)"; rc=$?; cand="$(sed -n 's/^candidate=//p' "$NR/pending" 2>/dev/null)"
  [ "$rc" -eq 0 ] && echo "$out" | grep -q 'result=staged' && [ -n "$cand" ] && [ "$(readlink "$NR/current")" = "$cur0" ] && grep -q src-live "$cand/tests/t.sh" 2>/dev/null && ok SRC-source-role-defers-while-live || no SRC-defer "rc=$rc cur=$(readlink "$NR/current") cand=$cand $(echo "$out" | tail -2)"
  out="$(nupd 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && echo "$out" | grep -q 'pending-exists\|already staged' && ok SRC-rerun-while-staged-is-no-op || no SRC-rerun "rc=$rc $(echo "$out" | tail -1)"
  kill $lps 2>/dev/null; wait $lps 2>/dev/null
  out="$(nupd --activate-pending 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$cand" ] && [ ! -e "$NR/pending" ] && ok SRC-staged-source-update-activates-when-idle || no SRC-activate "rc=$rc cur=$(readlink "$NR/current") $(echo "$out" | tail -1)"
  printf 'src-now\n' > "$SRC/tests/t.sh"; sleep 300 & lps=$!; printf '%s\n' "$lps" > "$NH/.mercury/state/live/mercury-live.pid"
  out="$(nupd --activate-now 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" != "$cand" ] && grep -q src-now "$(readlink "$NR/current")/tests/t.sh" 2>/dev/null && ok SRC-activate-now-overrides-deferral || no SRC-now "rc=$rc $(echo "$out" | tail -1)"
  kill $lps 2>/dev/null; wait $lps 2>/dev/null; rm -rf "$NH/.mercury/state/live"
fi

# ===== Transition R1 (jaiharness.s1.transition-validation.md): a session that becomes live DURING preparation or
# DURING the candidate's verification must leave current untouched (staged + pending) — on the source-role
# path and on the channel path. The gate lives inside the fixture launcher's prepare or doctor arm (armed by
# a per-case file so a gated stub baked into a release stays inert elsewhere); the live pid is published
# only once the gate is reached; the same liveness contract as the SRC cases.
late_live_case() { # NAME MODE(prepare|doctor) PATH(source|channel)
  local name="$1" mode="$2" path="$3"; local G="$WORK/ll-$name.gate" R="$WORK/ll-$name.resume" ARM="$WORK/ll-$name.arm"; rm -f "$G" "$R" "$ARM"
  cp -p "$SRC/bin/mercury" "$WORK/stub.orig"
  local gate="if [ -e '$ARM' ] && [ ! -e '$G' ]; then : > '$G'; end=\$((SECONDS+40)); while [ ! -e '$R' ]; do [ \"\$SECONDS\" -lt \"\$end\" ] || exit 92; sleep 0.05; done; fi; "
  if [ "$mode" = prepare ]; then A='      mkdir -p "$out"' B="      $gate"'mkdir -p "$out"' perl -pi -e 's/\Q$ENV{A}\E/$ENV{B}/' "$SRC/bin/mercury"
  else A='  doctor) shift; exec' B="  doctor) shift; $gate"'exec' perl -pi -e 's/\Q$ENV{A}\E/$ENV{B}/' "$SRC/bin/mercury"; fi
  grep -q "ll-$name.gate" "$SRC/bin/mercury" || no "$name-gate-install" "stub not gated"
  if newhome "$name"; then
    printf 'late-%s\n' "$name" > "$SRC/tests/t.sh"
    if [ "$path" = source ]; then nupd --save --role source --from "$SRC" >/dev/null 2>&1; else release || no "$name-release" "$(tail -2 "$WORK/release.log")"; fi
    local cur0; cur0="$(readlink "$NR/current")"; : > "$ARM"
    nupd --version "late-$name" > "$WORK/ll-$name.log" 2>&1 & local up=$!
    local w=0; while [ ! -e "$G" ] && kill -0 $up 2>/dev/null && [ "$w" -lt 1200 ]; do sleep 0.05; w=$((w+1)); done
    mkdir -p "$NH/.mercury/state/live"; sleep 300 & local lp=$!; printf '%s\n' "$lp" > "$NH/.mercury/state/live/mercury-live.pid"
    : > "$R"; wait $up; local rc=$?
    local cand; cand="$(sed -n 's/^candidate=//p' "$NR/pending" 2>/dev/null)"
    if [ -e "$G" ] && [ "$(readlink "$NR/current")" = "$cur0" ] && [ -n "$cand" ] && [ -d "$cand" ] && grep -q "late-$name" "$cand/tests/t.sh" 2>/dev/null && [ "$rc" -eq 0 ] && grep -q 'result=staged' "$WORK/ll-$name.log"; then ok "R1-late-live-$mode-$path-stages-and-preserves-current"; else no "R1-late-live-$mode-$path" "gate=$( [ -e "$G" ] && echo hit || echo MISSED) rc=$rc cur=$(readlink "$NR/current") cur0=$cur0 cand=$cand $(grep -E '^(UPDATE|INSTALL|install.sh:|mercury-update:)' "$WORK/ll-$name.log" | tail -2 | cut -c1-200)"; fi
    kill $lp 2>/dev/null; wait $lp 2>/dev/null
    local out; out="$(nupd --activate-pending 2>&1)"; rc=$?
    [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$cand" ] && ok "R1-late-live-$mode-$path-activates-when-idle" || no "R1-late-live-$mode-$path-activate" "rc=$rc $(echo "$out" | tail -1)"
    rm -rf "$NH/.mercury/state/live"
  fi
  cp -p "$WORK/stub.orig" "$SRC/bin/mercury"; rm -f "$ARM"
}
# R1 (jaiharness transition-r2 validation): a foreign process bound to THIS installation's trees, with NO local
# runtime pid or reservation (a coordinator or agent of another workspace), must defer the activation.
# (1) the installer's own liveness helpers, sourced and driven by a controlled `ps` (both path shapes, and
# the controls: unrelated process, maintenance tool, own ancestry, no ps -> fail-closed);
# (2) the full updater with a real harmless process carrying the installed current/bin path in its argv.
FUNCS_INST="$WORK/installer-live.sh"; { awk '/^installer_own_chain\(\)/,/^}/' "$ROOT/install.sh"; awk '/^installer_session_live\(\)/,/^}/' "$ROOT/install.sh"; } > "$FUNCS_INST"
live_probe() { # TABLE-FILE -> prints live|idle using the installer's helpers with ps replaced by the table
  # (SELFPID in a row stands for the probing shell's own pid, i.e. the installer's own ancestry)
  env -u MERCURY_LIVE_DIR bash -c '
    CURRENT_LINK="$1/current"; WORKSPACE_DIR="$2"; T="$3.self"; sed "s/^SELFPID /$$ /" "$3" > "$T"; source "$4"
    ps() { case " $* " in *" -eo pid=,args= "*) [ "${MTEST_PS_FAIL:-}" = 1 ] && return 1; cat "$T" ;; *" -o ppid= "*) printf "1\n" ;; *) return 1 ;; esac; }
    installer_session_live && echo live || echo idle' _ "$NR" "$NH/.mercury" "$1" "$FUNCS_INST" 2>/dev/null; }
if newhome rev-foreign; then
  T="$WORK/ps-table"; rm -rf "$NH/.mercury/state/live"
  printf '4242 bash %s/versions/v1/bin/mercury-live run\n' "$NR" > "$T"; [ "$(live_probe "$T")" = live ] && ok R1-foreign-versions-path-is-live || no R1-foreign-versions "$(live_probe "$T")"
  printf '4243 bash %s/current/bin/mercury-live run\n' "$NR" > "$T"; [ "$(live_probe "$T")" = live ] && ok R1-foreign-current-path-is-live || no R1-foreign-current "$(live_probe "$T")"
  printf '4244 sleep 300\n4245 bash /elsewhere/versions/x/bin/mercury-live run\n' > "$T"; [ "$(live_probe "$T")" = idle ] && ok R1-unrelated-processes-idle || no R1-unrelated "$(live_probe "$T")"
  printf '4246 bash %s/current/bin/mercury-doctor --profile generic\n' "$NR" > "$T"; [ "$(live_probe "$T")" = idle ] && ok R1-maintenance-tool-excluded || no R1-maintenance "$(live_probe "$T")"
  printf 'SELFPID bash %s/current/bin/mercury-live run\n' "$NR" > "$T"; [ "$(live_probe "$T")" = idle ] && ok R1-own-ancestry-excluded || no R1-own-ancestry "$(live_probe "$T")"
  [ "$(MTEST_PS_FAIL=1 live_probe "$T")" = live ] && ok R1-no-ps-fails-closed-live || no R1-no-ps "$(MTEST_PS_FAIL=1 live_probe "$T")"
  # full updater: a real harmless process carrying the installed current path; no pid file, no claim
  nupd --save --role source --from "$SRC" >/dev/null 2>&1; printf 'foreign\n' > "$SRC/tests/t.sh"; cur0="$(readlink "$NR/current")"
  ( exec -a "bash $NR/current/bin/mercury-live run" sleep 300 ) & fp=$!
  out="$(nupd --version late-foreign 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$cur0" ] && [ -f "$NR/pending" ] && echo "$out" | grep -q 'result=staged' && ok R1-foreign-bound-process-defers-full-update || no R1-foreign-full "rc=$rc cur=$(readlink "$NR/current") cur0=$cur0 pending=$( [ -f "$NR/pending" ] && echo yes) $(echo "$out" | tail -1 | cut -c1-160)"
  kill $fp 2>/dev/null; wait $fp 2>/dev/null
  out="$(nupd --activate-pending 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" != "$cur0" ] && ok R1-foreign-then-idle-activates || no R1-foreign-activate "rc=$rc $(echo "$out" | tail -1)"
fi

late_live_case ll-src-prepare prepare source
late_live_case ll-src-doctor doctor source
late_live_case ll-ch-doctor doctor channel
# a launch in progress (runtime reserved by a live launcher, coordinator not yet started) also defers
if newhome ll-claim; then
  nupd --save --role source --from "$SRC" >/dev/null 2>&1; printf 'late-claim\n' > "$SRC/tests/t.sh"; cur0="$(readlink "$NR/current")"
  mkdir -p "$NH/.mercury/state/live/launch.claim"; sleep 300 & lpc=$!; printf 'session: mercury-mercury\npid: %s\nlaunch_id: l-x\n' "$lpc" > "$NH/.mercury/state/live/launch.claim/claim"
  out="$(nupd --version late-claim 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$cur0" ] && [ -f "$NR/pending" ] && ok R1-reserved-runtime-counts-as-live || no R1-reserved-runtime "rc=$rc cur=$(readlink "$NR/current") $(echo "$out" | tail -1)"
  kill $lpc 2>/dev/null; wait $lpc 2>/dev/null; rm -rf "$NH/.mercury/state/live"
fi

# B1: preview options never activate, discard or save
if newhome rev-b1; then
  v1="$(readlink "$NR/current")"; nver="$(ls "$NR/versions" | wc -l | tr -d ' ')"
  out="$(nupd --dry-run 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$v1" ] && [ "$(ls "$NR/versions" | wc -l | tr -d ' ')" = "$nver" ] && echo "$out" | grep -q 'UPDATE_DRY_RUN PASS writes=cache' && ! echo "$out" | grep -q 'writes=0' && ok RB1-apply-dry-run-discloses-cache-write || no RB1-apply-dry-run "rc=$rc $(echo "$out" | grep -E 'writes|DRY' | tail -3)"
  nupd >/dev/null 2>&1; v2="$(readlink "$NR/current")"
  out="$(nupd --rollback --dry-run 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$v2" ] && [ "$(cat "$NR/previous")" = "$v1" ] && echo "$out" | grep -q 'ROLLBACK_DRY_RUN' && echo "$out" | grep -q 'writes=0' && ok RB1-rollback-dry-run-activates-nothing || no RB1-rollback-dry-run "rc=$rc cur=$(readlink "$NR/current") $(echo "$out" | tail -2)"
  sleep 300 & lpb=$!; printf '%s\n' "$lpb" > "$LIVE2/mercury-live.pid"
  runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --rollback >/dev/null 2>&1   # live -> staged pending (rollback to v1)
  [ -f "$NR/pending" ] || no RB1-setup-pending "no pending after live rollback"
  pend_sha="$(sha "$NR/pending" 2>/dev/null)"
  out="$(nupd --activate-pending --dry-run 2>&1)"; rc=$?; out2="$(nupd --activate-now --dry-run 2>&1)"; rc2=$?
  [ "$rc" -eq 0 ] && [ "$rc2" -eq 0 ] && [ "$(readlink "$NR/current")" = "$v2" ] && [ "$(sha "$NR/pending")" = "$pend_sha" ] && echo "$out" | grep -q 'ACTIVATE_DRY_RUN' && ok RB1-pending-dry-run-activates-nothing || no RB1-pending-dry-run "rc=$rc rc2=$rc2 cur=$(readlink "$NR/current") pending=$( [ -f "$NR/pending" ] && echo kept || echo GONE) $(echo "$out" | tail -2)"
  out="$(nupd --discard-pending --dry-run 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(sha "$NR/pending")" = "$pend_sha" ] && ok RB1-discard-dry-run-keeps-pending || no RB1-discard-dry-run "rc=$rc $(echo "$out" | tail -1)"
  conf_sha="$(sha "$NR/update.conf")"; run git -C "$REMOTE" tag head-tag main 2>/dev/null
  out="$(nupd --check --from "$REMOTE" --ref head-tag --save --dry-run 2>&1)"; rc=$?
  [ "$(sha "$NR/update.conf")" = "$conf_sha" ] && grep -q '^ref=main$' "$NR/update.conf" && ok RB1-save-dry-run-keeps-conf || no RB1-save-dry-run "rc=$rc $(cat "$NR/update.conf") $(echo "$out" | tail -1)"
  kill $lpb 2>/dev/null; wait $lpb 2>/dev/null
  nupd --discard-pending >/dev/null 2>&1
fi

# S1: the updater's live-session runtime is the WORKSPACE's <collab>/state/live (never a shared /tmp dir)
if [ -d "$NR" ]; then
  mkdir -p "$NH/.mercury/state/live"; sleep 300 & lpw=$!; printf '%s\n' "$lpw" > "$NH/.mercury/state/live/mercury-live.pid"
  out="$(nupd --rollback --dry-run 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && echo "$out" | grep -q 'mode=stage-pending' && ok S1-updater-live-runtime-is-workspace-scoped || no S1-updater-live "rc=$rc $(echo "$out" | tail -1)"
  kill $lpw 2>/dev/null; wait $lpw 2>/dev/null; rm -rf "$NH/.mercury/state/live"
fi

# B2: every pending operation runs under the install owner lock with normalized identities
if newhome rev-b2; then
  v1="$(readlink "$NR/current")"; nupd >/dev/null 2>&1; v2="$(readlink "$NR/current")"
  printf 'r7\n' > "$SRC/tests/t.sh"; release || no RB2-release7 "$(tail -3 "$WORK/release.log")"; nupd >/dev/null 2>&1; v3="$(readlink "$NR/current")"
  [ "$v3" != "$v2" ] && [ "$v2" != "$v1" ] || no RB2-setup-three-versions "v1=$v1 v2=$v2 v3=$v3"
  sleep 300 & lpb=$!; printf '%s\n' "$lpb" > "$LIVE2/mercury-live.pid"
  perl -MFcntl=:flock -e 'open(my $f,"+<",$ARGV[0]) or open($f,">",$ARGV[0]); flock($f,LOCK_EX) or die; sleep 6' "$NR/.install.lock" & hp=$!; sleep 1
  out="$(runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --rollback 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && [ ! -e "$NR/pending" ] && echo "$out" | grep -qi 'another operation holds' && ok RB2-live-rollback-respects-install-lock || no RB2-rollback-lock "rc=$rc pending=$( [ -e "$NR/pending" ] && echo CREATED) $(echo "$out" | tail -1)"
  wait $hp 2>/dev/null
  runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --rollback >/dev/null 2>&1
  [ -f "$NR/pending" ] || no RB2-setup-pending "no pending after live rollback"
  perl -MFcntl=:flock -e 'open(my $f,"+<",$ARGV[0]) or open($f,">",$ARGV[0]); flock($f,LOCK_EX) or die; sleep 6' "$NR/.install.lock" & hp=$!; sleep 1
  out="$(nupd --discard-pending 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && [ -f "$NR/pending" ] && ok RB2-discard-pending-respects-install-lock || no RB2-discard-lock "rc=$rc pending=$( [ -f "$NR/pending" ] && echo kept || echo GONE) $(echo "$out" | tail -1)"
  wait $hp 2>/dev/null
  nupd --discard-pending >/dev/null 2>&1
  # relative --to from inside versions/: the record and prune must agree on the physical identity
  out="$(cd "$NR/versions" && runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --rollback --to "./$(basename "$v1")" 2>&1)"; rc=$?
  cand="$(sed -n 's/^candidate=//p' "$NR/pending" 2>/dev/null)"
  [ "$rc" -eq 0 ] && [ "$cand" = "$v1" ] && ok RB2-relative-to-recorded-as-physical-path || no RB2-relative-to "rc=$rc cand=$cand $(echo "$out" | tail -1)"
  kill $lpb 2>/dev/null; wait $lpb 2>/dev/null
  out="$(nupd --prune --keep 0 --confirm 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ -d "$v1" ] && [ -f "$NR/pending" ] && [ -d "$v2" ] && [ -d "$v3" ] && ok RB2-prune-keeps-pending-target || no RB2-prune-pending "rc=$rc v1=$( [ -d "$v1" ] && echo kept || echo DELETED) $(echo "$out" | grep -E 'DELETE|KEEP' | head -3)"
  nupd --discard-pending >/dev/null 2>&1
fi

# B3: SIGKILL right after the current commit of a PENDING activation; the plain retry finishes idempotently
if newhome rev-b3; then
  v1="$(readlink "$NR/current")"
  sleep 300 & lpb=$!; printf '%s\n' "$lpb" > "$LIVE2/mercury-live.pid"
  runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --defer >/dev/null 2>&1
  kill $lpb 2>/dev/null; wait $lpb 2>/dev/null
  cand="$(sed -n 's/^candidate=//p' "$NR/pending" 2>/dev/null)"
  [ -n "$cand" ] || no RB3-setup "no pending staged"
  kill_shim "$NH" "$NR/current"
  out="$(nupd --activate-now 2>&1)"; krc=$?; rm -f "$NH/.local/bin/perl"; sleep 2
  out2="$(nupd --activate-pending 2>&1)"; rc=$?
  [ "$krc" -ne 0 ] && [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$cand" ] && [ ! -e "$NR/pending" ] && [ ! -e "$NR/.install-transaction" ] && [ "$(cat "$NR/previous")" = "$v1" ] && ok RB3-pending-activation-retry-after-current-commit || no RB3-retry "krc=$krc rc=$rc cur=$(readlink "$NR/current") pending=$( [ -e "$NR/pending" ] && echo kept) $(echo "$out2" | tail -2)"
  # the stale-other-current protection is intact: a record expecting a different current is still refused
  printf 'candidate=%s\nexpected_current=%s\ninventory_hash=%s\nchannel_commit=x\nrelease=x\nstate_schema=1\nts=x\n' "$v1" "$WORK/never/current" "$(run "$NR/current/bin/mercury-package" hash --skip-marker "$v1" 2>/dev/null | sed -n 's/^inventory_hash=//p')" > "$NR/pending"
  out="$(nupd --activate-pending 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && [ "$(readlink "$NR/current")" = "$cand" ] && [ -f "$NR/pending" ] && ok RB3-stale-other-current-still-refused || no RB3-stale "rc=$rc $(echo "$out" | tail -1)"
  rm -f "$NR/pending"
fi

# B4: an installed command binds to ITS OWN installation by default (custom root + custom bin dir)
NH="$WORK/rev-b4"; mkdir -p "$NH"; CR2="$WORK/rev-b4/custom root"; CB2="$WORK/rev-b4/custom commands"; mkdir -p "$CB2"
( cd "$CLONE" && runh "$NH" "$TEST_SHELL" ./install.sh --current-link "$CR2/current" --install-dir "$CR2/versions/custom-v1" --bin-dir "$CB2" --project "$WORK" > "$WORK/rev-b4.install.log" 2>&1 ) || no RB4-setup "$(tail -3 "$WORK/rev-b4.install.log")"
out="$(cd /tmp && runh "$NH" "$TEST_SHELL" "$CR2/current/bin/mercury-update" --check 2>&1)"; rc=$?
[ "$rc" -eq 10 ] && [ -f "$CR2/update-check.tsv" ] && [ -d "$CR2/dist" ] && [ ! -e "$NH/.local/share/mercury" ] && ok RB4-custom-updater-defaults-to-own-root-no-flags || no RB4-custom-check "rc=$rc $(echo "$out" | tail -1)"
out="$(runh "$NH" MERCURY_HOME="$NH/.mercury" "$TEST_SHELL" "$CR2/current/bin/mercury-doctor" --profile generic 2>&1)"
echo "$out" | grep -q 'WARN update.available' && ok RB4-custom-doctor-reads-own-root || no RB4-custom-doctor "$(echo "$out" | grep 'update\.' | head -2)"
# dual root: default HOME root AND the custom root; the custom tree's updater must not touch the default
if newhome rev-b4; then
  d_before="$(readlink "$NR/current")"; c_before="$(readlink "$CR2/current")"
  out="$(cd /tmp && runh "$NH" "$TEST_SHELL" "$CR2/current/bin/mercury-update" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$d_before" ] && [ "$(readlink "$CR2/current")" != "$c_before" ] && [ "$(readlink "$CB2/mercury")" = "$CR2/current/bin/mercury" ] && [ ! -e "$NH/.local/bin/mercury-update.new" ] && ok RB4-custom-updater-updates-own-installation-only || no RB4-dual-root "rc=$rc default=$(readlink "$NR/current") custom=$(readlink "$CR2/current") $(echo "$out" | tail -2)"
  out="$(runh "$NH" "$TEST_SHELL" "$NR/current/bin/mercury-doctor" --profile generic 2>&1)"
  ! echo "$out" | grep -q 'WARN update.available' && ok RB4-default-doctor-unaffected-by-custom-check || no RB4-default-doctor "$(echo "$out" | grep 'update\.' | head -2)"
  out="$(cd /tmp && runh "$NH" "$TEST_SHELL" "$CR2/current/bin/mercury-update" --installed "$NR/current" --bin-dir "$NH/.local/bin" --check 2>&1)"; rc=$?
  [ "$rc" -eq 10 ] && echo "$out" | grep -q "installed=$NR/" && ok RB4-explicit-override-honored || no RB4-override "rc=$rc $(echo "$out" | tail -1)"
fi

# B5: a rebuilt (deleted) cache never disables rewind protection; a different channel needs --allow-rewind
if newhome rev-b5; then
  nupd >/dev/null 2>&1; v2="$(readlink "$NR/current")"; head_now="$(run git -C "$REMOTE" rev-parse main)"
  rm -rf "$NR/dist"; run git -C "$REMOTE" update-ref refs/heads/main "$R1"
  out="$(nupd --check 2>&1)"; rc=$?
  [ "$rc" -eq 3 ] && echo "$out" | grep -qi 'rewind' && [ "$(readlink "$NR/current")" = "$v2" ] && ok RB5-fresh-cache-rewind-refused || no RB5-fresh-cache "rc=$rc $(echo "$out" | tail -1)"
  run git -C "$REMOTE" update-ref refs/heads/main "$head_now"
  out="$(nupd --check 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && ok RB5-rebuilt-cache-up-to-date-after-restore || no RB5-restore "rc=$rc $(echo "$out" | tail -1)"
  # an unrelated channel (independent history): refused as rewind/different channel, allowed explicitly
  REMOTE2="$WORK/remote2.git"; DIST2="$WORK/dist2"; run git init -q --bare "$REMOTE2"; run git -C "$REMOTE2" symbolic-ref HEAD refs/heads/main; run git clone -q "$REMOTE2" "$DIST2" 2>/dev/null
  ( cd "$DIST2" && printf 'MIT\n' > LICENSE && printf '# d2\n' > README.md && run git add -A && run git commit -q -m init2 && run git branch -q -M main && run git push -q origin main 2>/dev/null )
  printf 'other\n' > "$SRC/tests/t.sh"
  run MERCURY_DIST_DIR="$DIST2" MERCURY_CURRENT_LINK="$WORK/none/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale > "$WORK/release2.log" 2>&1 && ( cd "$DIST2" && run MERCURY_DIST_REMOTE_ALLOWLIST="$REMOTE2" git push -q origin main --follow-tags 2>/dev/null ) || no RB5-release2 "$(tail -3 "$WORK/release2.log")"
  rm -rf "$NR/dist"
  out="$(nupd --check --from "$REMOTE2" 2>&1)"; rc=$?
  [ "$rc" -eq 3 ] && ok RB5-different-channel-refused-without-allow-rewind || no RB5-other-channel "rc=$rc $(echo "$out" | tail -1)"
  out="$(nupd --check --from "$REMOTE2" --allow-rewind 2>&1)"; rc=$?
  [ "$rc" -eq 10 ] && ok RB5-different-channel-allowed-explicitly || no RB5-other-channel-allow "rc=$rc $(echo "$out" | tail -1)"
fi

# N1: no scratch leak across the lock exec; a freshly created cache is private
if newhome rev-n1; then
  before_n="$(ls -d "$WORK"/tmp/mercury-update.* 2>/dev/null | wc -l | tr -d ' ')"
  nupd --check >/dev/null 2>&1; nupd --check >/dev/null 2>&1
  after_n="$(ls -d "$WORK"/tmp/mercury-update.* 2>/dev/null | wc -l | tr -d ' ')"
  [ "$before_n" = "$after_n" ] && ok RN1-check-leaves-no-scratch || no RN1-scratch "before=$before_n after=$after_n"
  [ "$(stat -c %a "$NR/dist")" = 700 ] && ok RN1-fresh-cache-is-private-0700 || no RN1-cache-mode "mode=$(stat -c %a "$NR/dist")"
fi

# B2 race (jaiharness.slice3.revalidation.md): a stage-only install whose status was gated AFTER the updater's
# pending preflight must not replace a rollback record staged meanwhile; it fails, preserves that record
# byte-for-byte, rolls back only its own candidate, and the staged rollback still activates when idle.
if newhome rev-race; then
  v1="$(readlink "$NR/current")"; nupd >/dev/null 2>&1; v2="$(readlink "$NR/current")"
  printf 'race\n' > "$SRC/tests/t.sh"; release || no RACE-release "$(tail -3 "$WORK/release.log")"
  GATE="$WORK/race-gate"; RESUME="$WORK/race-resume"; rm -f "$GATE" "$RESUME"
  printf '#!/usr/bin/env bash\ncase " $* " in *"mercury-status-class."*) : > "%s"; end=$((SECONDS+40)); while [ ! -e "%s" ]; do [ "$SECONDS" -lt "$end" ] || exit 92; sleep 0.05; done;; esac\nexec "%s" "$@"\n' "$GATE" "$RESUME" "$(command -v mktemp)" > "$NH/.local/bin/mktemp"; chmod +x "$NH/.local/bin/mktemp"
  sleep 300 & lpb=$!; printf '%s\n' "$lpb" > "$LIVE2/mercury-live.pid"
  runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --defer > "$WORK/race-update.log" 2>&1 & up=$!
  waited=0; while [ ! -e "$GATE" ] && kill -0 $up 2>/dev/null && [ "$waited" -lt 400 ]; do sleep 0.1; waited=$((waited+1)); done
  out="$(runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --rollback --to "$v1" 2>&1)"; rrc=$?
  before_bytes="$(sha "$NR/pending" 2>/dev/null)"; : > "$RESUME"; wait $up; urc=$?; rm -f "$NH/.local/bin/mktemp"
  if [ -e "$GATE" ] && [ "$rrc" -eq 0 ] && [ "$urc" -ne 0 ] && [ "$(sha "$NR/pending")" = "$before_bytes" ] && [ "$(sed -n 's/^candidate=//p' "$NR/pending")" = "$v1" ] && [ "$(readlink "$NR/current")" = "$v2" ] && [ -d "$v1" ] && [ -d "$v2" ] && [ "$(ls "$NR/versions" | wc -l | tr -d ' ')" = 2 ] && [ ! -e "$NR/.install-transaction" ] && grep -q 'PENDING refused' "$WORK/race-update.log"; then ok RACE-gated-stage-preserves-intervening-rollback-record; else no RACE-gated-stage "gate=$( [ -e "$GATE" ] && echo hit || echo MISSED) rrc=$rrc urc=$urc cand=$(sed -n 's/^candidate=//p' "$NR/pending" 2>/dev/null) cur=$(readlink "$NR/current") versions=$(ls "$NR/versions" | tr '\n' ' ') $(grep -v '^PASS' "$WORK/race-update.log" | tail -2)"; fi
  kill $lpb 2>/dev/null; wait $lpb 2>/dev/null
  out="$(nupd --activate-pending 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$v1" ] && [ ! -e "$NR/pending" ] && ok RACE-staged-rollback-still-activates || no RACE-activate "rc=$rc cur=$(readlink "$NR/current") $(echo "$out" | tail -1)"
  # ordinary stage-only success and retry are intact
  sleep 300 & lpb=$!; printf '%s\n' "$lpb" > "$LIVE2/mercury-live.pid"
  out="$(runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --defer 2>&1)"; rc=$?; cand="$(sed -n 's/^candidate=//p' "$NR/pending" 2>/dev/null)"
  out2="$(runh "$NH" MERCURY_LIVE_DIR="$LIVE2" "$TEST_SHELL" "$NR/current/bin/mercury-update" --defer 2>&1)"; rc2=$?
  [ "$rc" -eq 0 ] && echo "$out" | grep -q 'result=staged' && [ -n "$cand" ] && [ "$rc2" -eq 0 ] && echo "$out2" | grep -q 'pending-exists' && [ "$(sed -n 's/^candidate=//p' "$NR/pending")" = "$cand" ] && ok RACE-ordinary-stage-only-and-rerun-intact || no RACE-ordinary "rc=$rc rc2=$rc2 $(echo "$out" | tail -1) $(echo "$out2" | tail -1)"
  kill $lpb 2>/dev/null; wait $lpb 2>/dev/null
  out="$(nupd --activate-pending 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$cand" ] && ok RACE-ordinary-activation-intact || no RACE-ordinary-activate "rc=$rc $(echo "$out" | tail -1)"
fi

# C11 (REAL): the real source tree released into a disposable distribution, bootstrapped by the real wrapper,
# then a second real release (touched copy) applied by the INSTALLED updater through the unchanged real chain
# (prebuilt export with local installer gates), then a real rollback. Skip with MERCURY_CONSUMER_SKIP_REAL=1.
if [ "${MERCURY_CONSUMER_SKIP_REAL:-0}" != 1 ]; then
  RR="$WORK/real-remote.git"; RD="$WORK/real-dist"; run git init -q --bare "$RR"; run git -C "$RR" symbolic-ref HEAD refs/heads/main; run git clone -q "$RR" "$RD" 2>/dev/null
  ( cd "$RD" && printf 'MIT\n' > LICENSE && printf '# real\n' > README.md && run git add -A && run git commit -q -m init && run git branch -q -M main && run git push -q origin main 2>/dev/null )
  rrelease() { run MERCURY_DIST_DIR="$RD" MERCURY_CURRENT_LINK="$WORK/none/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$1" --confirm --allow-stale > "$WORK/real-release.log" 2>&1 && ( cd "$RD" && run MERCURY_DIST_REMOTE_ALLOWLIST="$RR" git push -q origin main --follow-tags 2>/dev/null ); }
  if rrelease "$ROOT"; then
    NH="$WORK/real-home"; NR="$NH/.local/share/mercury"; mkdir -p "$NH/.local/bin"; RC="$WORK/real-clone"; run git clone -q "$RR" "$RC" 2>/dev/null
    if ( cd "$RC" && runh "$NH" "$TEST_SHELL" ./install.sh --bin-dir "$NH/.local/bin" --project "$WORK" > "$WORK/real-bootstrap.log" 2>&1 ); then
      rv1="$(readlink "$NR/current")"
      out="$(nupd --check 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && ok C11-real-bootstrap-check-up-to-date || no C11-real-check "rc=$rc $(echo "$out" | tail -1)"
      RS2="$WORK/real-src2"; cp -a "$ROOT" "$RS2"; printf '#!/usr/bin/env bash\n# consumer probe (shipped test file)\nexit 0\n' > "$RS2/tests/zz-consumer-probe.sh"; chmod +x "$RS2/tests/zz-consumer-probe.sh"
      if rrelease "$RS2"; then
        rsha="$(run git -C "$RD" rev-parse HEAD)"
        out="$(nupd 2>&1)"; rc=$?; rv2="$(readlink "$NR/current")"
        [ "$rc" -eq 0 ] && [ "$rv2" != "$rv1" ] && grep -q "^channel_commit: $rsha$" "$rv2/.mercury-install-root" && [ -f "$rv2/tests/zz-consumer-probe.sh" ] && [ -x "$rv2/bin/mercury" ] && grep -q 'result=success' "$NR/update.log" && [ "$(readlink "$NH/.local/bin/mercury")" = "$NR/current/bin/mercury" ] && ok C11-real-source-channel-apply-through-real-chain || no C11-real-apply "rc=$rc rv1=$rv1 rv2=$rv2 $(echo "$out" | grep -vE '^(INCLUDE|EXCLUDE|ADDED|LINK_OK|COVERAGE_)' | tail -4)"
        out="$(nupd --rollback 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ "$(readlink "$NR/current")" = "$rv1" ] && ok C11-real-rollback || no C11-real-rollback "rc=$rc $(echo "$out" | tail -2)"
      else no C11-real-release2 "$(grep -vE '^(INCLUDE|EXCLUDE|ADDED|LINK_OK)' "$WORK/real-release.log" | tail -4)"; fi
    else no C11-real-bootstrap "$(tail -3 "$WORK/real-bootstrap.log")"; fi
  else no C11-real-release1 "$(grep -vE '^(INCLUDE|EXCLUDE|ADDED|LINK_OK)' "$WORK/real-release.log" | tail -4)"; fi
fi

# Managed private release: real wrapper and channel updater, synthetic cloud hook.
mkdir -p "$SRC/packaging/cloud"
printf '{}\n' > "$SRC/packaging/cloud/lab-profile.json"
cat > "$SRC/bin/mercury-cloud" <<'CLOUD'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$HOME/cloud-hooks"
[ ! -e "$HOME/fail-cloud" ]
CLOUD
chmod +x "$SRC/bin/mercury-cloud"
if release; then
  NH="$WORK/managed-home"; NR="$NH/.local/share/mercury"; mkdir -p "$NH/.local/bin"
  MC="$WORK/managed-clone"; run git clone -q "$REMOTE" "$MC" 2>/dev/null
  touch "$NH/fail-cloud"
  out="$(cd "$MC" && runh "$NH" "$TEST_SHELL" ./install.sh --project "$WORK" 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && [ -L "$NR/current" ] && ! echo "$out" | grep -q 'INSTALL PASS' && ok CLOUD-wrapper-failure-preserves-app || no CLOUD-wrapper-failure "$rc $(echo "$out" | tail -2)"
  rm -f "$NH/fail-cloud" "$NH/cloud-hooks"
  out="$(nupd 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(cat "$NH/cloud-hooks" 2>/dev/null)" = activate-lab ] && ok CLOUD-current-update-retries-setup || no CLOUD-current-update-retry "$rc $(echo "$out" | tail -3)"
  rm -f "$NH/cloud-hooks"
  out="$(nupd --check 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ ! -e "$NH/cloud-hooks" ] && ok CLOUD-current-check-does-not-activate || no CLOUD-current-check "$rc $out"
  out="$(nupd --dry-run 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ ! -e "$NH/cloud-hooks" ] && ok CLOUD-current-dry-run-does-not-activate || no CLOUD-current-dry-run "$rc $out"
  out="$(cd "$MC" && runh "$NH" "$TEST_SHELL" ./install.sh --project "$WORK" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$(cat "$NH/cloud-hooks" 2>/dev/null)" = activate-lab ] && ok CLOUD-identical-wrapper-retries-setup || no CLOUD-wrapper-retry "$rc $(echo "$out" | tail -2)"
else no CLOUD-private-release "$(tail -3 "$WORK/release.log")"; fi

printf '\n== %d passed, %d failed ==\n' "$pass" "$fail"; [ "$fail" -eq 0 ]
