#!/usr/bin/env bash
# 2026-09-09T18:25:00-05:00 — protocol_version: 1
# Execute the real installer transaction with a fixture application/checker; all targets temporary.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
TEST_HOME="$WORK/home"; APP="$WORK/app"; PREFIX="$WORK/install"
WS="$WORK/workspace"; USER_BIN="$WORK/user-bin"
mkdir -p "$TEST_HOME" "$APP/bin" "$APP/packaging" "$PREFIX/versions/old" "$WS/bin" "$WS/tests" "$USER_BIN"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n%s\n' "$1" "${2:-}"; fail=$((fail+1)); }
cat > "$APP/bin/mercury" <<'APP'
#!/usr/bin/env bash
# Test fixture; 2026-09-09; protocol_version: 1
case "$1" in
  package) printf 'COVERAGE PASS\n' ;;
  init) printf 'overwritten\n' > "$MERCURY_HOME/tests/user-test" ;;
  doctor)
    [ -z "${MERCURY_TRANSACTION_FD:-}${MERCURY_TRANSACTION_OWNER:-}" ] || exit 89
    if [ -n "${TEST_LINGER_FILE:-}" ]; then
      sleep 15 </dev/null >/dev/null 2>&1 &
      printf '%s\n' "$!" > "$TEST_LINGER_FILE"
    fi
    if [ -n "${TEST_OBSTRUCT_LINK:-}" ]; then
      rm -f "$TEST_OBSTRUCT_LINK"
      printf 'external obstruction\n' > "$TEST_OBSTRUCT_LINK"
    fi
    if [ -n "${TEST_DOCTOR_GATE:-}" ]; then
      printf '%s\n' "$PPID" > "$TEST_DOCTOR_GATE.ready"
      n=0
      while [ ! -e "$TEST_DOCTOR_GATE" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n+1)); done
    fi
    [ "${TEST_FAIL_DOCTOR:-0}" != 1 ] ;;
  *) exit 0 ;;
esac
APP
cp "$APP/bin/mercury" "$APP/bin/mercurynew"
chmod +x "$APP/bin/mercury" "$APP/bin/mercurynew"
printf 'ship\tprefix\tbin/\tfixture\n' > "$APP/packaging/manifest.tsv"
printf 'protocol_version: 1\nversion: old\n' > "$PREFIX/versions/old/.mercury-install-root"
printf 'old-app\n' > "$PREFIX/versions/old/sentinel"
ln -s "$PREFIX/versions/old" "$PREFIX/current"
printf 'startup\n' > "$WS/STARTUP.md"; printf '1\n' > "$WS/PROTOCOL_VERSION"
cp "$APP/bin/mercury" "$WS/bin/mercury"
printf 'user-owned\n' > "$WS/tests/user-test"
install_run() {
  env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" \
    LANG=C LC_NUMERIC="${TEST_NUMERIC:-C}" MERCURY_TELEMETRY_DISABLE=1 TEST_FAIL_DOCTOR="${TEST_FAIL_DOCTOR:-0}" \
    TEST_LINGER_FILE="${TEST_LINGER_FILE:-}" TEST_KILL_JOURNAL="${TEST_KILL_JOURNAL:-0}" TEST_REAL_MKDIR="${real_mkdir:-/usr/bin/mkdir}" \
    TEST_REAL_PERL="${real_perl:-/usr/bin/perl}" TEST_KILL_CURRENT="${TEST_KILL_CURRENT:-}" TEST_KILL_VERSION="${TEST_KILL_VERSION:-}" \
    TEST_OBSTRUCT_LINK="${TEST_OBSTRUCT_LINK:-}" TEST_DOCTOR_GATE="${TEST_DOCTOR_GATE:-}" \
    "$TEST_SHELL" "$ROOT/install.sh" --install --confirm --source "$APP" \
    --current-link "$PREFIX/current" --bin-dir "$USER_BIN" --workspace "$WS" \
    --project "$WORK" "$@"
}

# A broken locale inherited over SSH must not create fake project fields.
fixture="$WORK/records/projects/mercury"
mkdir -p "$fixture"
cat > "$fixture/project.md" <<'RECORD'
protocol_version: 1
record: project
project_id: mercury
project_name: Mercury
state: ready
repo_dir: $MERCURY_HOME
created: 2026-12-20T10:00:00Z
created_by: init
finalized: 2026-12-20T10:00:00Z
RECORD
broken_locale() {
  env -i PATH="$PATH" HOME="$TEST_HOME" LANG=C LC_NUMERIC=mercury_unavailable.UTF-8 "$TEST_SHELL" "$@"
}
validate_fixture() {
  broken_locale -c '. "$1"; mercury_project_validate "$2" mercury' _ "$ROOT/bin/mercury-resolve.sh" "$fixture"
}
out="$(validate_fixture 2>&1)"; rc=$?
if [ "$rc" = 0 ] && [ -z "$out" ]; then ok locale-valid-record; else no locale-valid-record "$out"; fi
out="$(broken_locale "$ROOT/bin/mercury" update --role source --from "$ROOT" --save --dry-run 2>&1)"; rc=$?
if [ "$rc" = 0 ] && [[ "$out" == *'CHANNEL_DRY_RUN'* && "$out" != *'perl: warning:'* ]]; then ok locale-update-quiet; else no locale-update-quiet "$out"; fi
out="$(broken_locale -c '. "$1"; mercury_record_header() { printf "perl: warning one\nperl: warning two\n" >&2; cat "$1"; }; mercury_project_validate "$2" mercury' _ "$ROOT/bin/mercury-resolve.sh" "$fixture" 2>&1)"; rc=$?
if [ "$rc" = 0 ] && [[ "$out" == *"warning two"* ]]; then ok header-keeps-diagnostics-separate; else no header-keeps-diagnostics-separate "$out"; fi
printf 'project_id: mercury\n' | cat - "$fixture/project.md" > "$fixture/bad"
mv "$fixture/bad" "$fixture/project.md"
out="$(validate_fixture 2>&1)"; rc=$?
if [ "$rc" != 0 ] && [[ "$out" == *'duplicate header key: project_id'* ]]; then ok locale-duplicate-real-field; else no locale-duplicate-real-field "$out"; fi

# Check the shared resolver used by the launcher, doctor and subcommands.
# Broken settings must be repaired before invoking a normal Perl helper.
probe_locale() {
  env -i PATH="$PATH" HOME="$TEST_HOME" "$@" "$TEST_SHELL" -c '
    . "$1"; mercury_resolve || exit
    perl -e 1 || exit
    printf "%s/%s/%s" "${LC_ALL-}" "${LANG-}" "${LC_NUMERIC-}"
  ' _ "$ROOT/bin/mercury-resolve.sh"
}
expected_locale=C
if [ "$(env LC_ALL=C.UTF-8 locale charmap 2>/dev/null || :)" = UTF-8 ]; then expected_locale=C.UTF-8; fi
for kind in LANG LC_ALL LC_NUMERIC LC_TIME LC_MESSAGES; do
  out="$(probe_locale LANG=C "$kind=mercury_missing.UTF-8" 2>&1)"; rc=$?
  if [ "$rc" -eq 0 ] && [[ "$out" != *'perl: warning:'* && "$out" == *"$expected_locale/"* ]]; then
    ok "locale-fallback-$kind"
  else no "locale-fallback-$kind" "$out"; fi
done
out="$(probe_locale LANG=C LC_NUMERIC=POSIX 2>&1)"
if [ "$out" = '/C/POSIX' ]; then ok locale-preserve-valid; else no locale-preserve-valid "$out"; fi
out="$(probe_locale LANG=C LC_ALL=C LC_NUMERIC=mercury_missing.UTF-8 2>&1)"
if [ "$out" = 'C/C/mercury_missing.UTF-8' ]; then ok locale-respect-valid-override; else no locale-respect-valid-override "$out"; fi
out="$(broken_locale "$ROOT/bin/mercury" --check --profile generic 2>&1)"; rc=$?
if [ "$rc" = 0 ] && [[ "$out" != *'perl: warning:'* ]]; then ok locale-generic-check; else no locale-generic-check "$out"; fi

# U1: direct repeated install may never delete the currently running marked directory.
out="$(install_run --install-dir "$PREFIX/versions/old" --version old 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ -f "$PREFIX/versions/old/sentinel" ]; then
  ok U1-active-version-replacement-refused
else no U1-active-version-replacement-refused "rc=$rc $out"; fi

# Restore fixture after testing the old destructive behavior, not any real installation.
printf 'old-app\n' > "$PREFIX/versions/old/sentinel"
ln -sfn "$PREFIX/versions/old" "$PREFIX/current"
printf 'user-owned\n' > "$WS/tests/user-test"

# U2: successful app upgrade preserves an existing workspace byte-for-byte at the modified sentinel.
out="$(TEST_NUMERIC=mercury_unavailable.UTF-8 install_run --install-dir "$PREFIX/versions/good" --version good 2>&1)"; rc=$?
if [[ "$out" != *'perl: warning:'* ]]; then ok locale-install-quiet; else no locale-install-quiet 'unexpected Perl warning'; fi
if [ "$rc" -eq 0 ] && [ "$(cat "$WS/tests/user-test")" = user-owned ] && \
  [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/good" ]; then
  ok U2-update-does-not-refresh-workspace
else no U2-update-does-not-refresh-workspace "rc=$rc $out"; fi

# U3: candidate check failure cannot change current or workspace, and leaves no final failed version.
ln -sfn "$PREFIX/versions/old" "$PREFIX/current"
printf 'user-owned\n' > "$WS/tests/user-test"
out="$(TEST_FAIL_DOCTOR=1 install_run --install-dir "$PREFIX/versions/bad" --version bad 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/old" ] && \
  [ "$(cat "$WS/tests/user-test")" = user-owned ] && [ ! -e "$PREFIX/versions/bad" ]; then
  ok U3-failed-check-preserves-app-and-state
else no U3-failed-check-preserves-app-and-state "rc=$rc $out"; fi

# U4: version labels cannot escape versions/. Use dry-run so even old code never touches that target.
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" "$TEST_SHELL" "$ROOT/install.sh" --dry-run --source "$APP" \
  --version ../../escape 2>&1)"; rc=$?
if [ "$rc" -ne 0 ]; then ok U4-version-traversal-refused; else no U4-version-traversal-refused "$out"; fi

# U5/U6: two real installer processes cannot activate concurrently; SIGTERM must release ownership
# and preserve the previous app/state after the bounded checker has returned.
ln -sfn "$PREFIX/versions/old" "$PREFIX/current"
printf 'user-owned\n' > "$WS/tests/user-test"
gate="$WORK/doctor-gate"
TEST_DOCTOR_GATE="$gate" install_run --install-dir "$PREFIX/versions/waiting" --version waiting > "$WORK/waiting.log" 2>&1 &
job=$!
n=0
while [ ! -f "$gate.ready" ] && [ "$n" -lt 80 ]; do sleep 0.05; n=$((n+1)); done
if [ -f "$gate.ready" ]; then
  out="$(install_run --install-dir "$PREFIX/versions/racer" --version racer 2>&1)"; rc=$?
  if [ "$rc" -ne 0 ] && [ ! -e "$PREFIX/versions/racer" ]; then
    ok U5-concurrent-activation-refused
  else no U5-concurrent-activation-refused "rc=$rc $out"; fi
  kill -TERM "$(cat "$gate.ready")" 2>/dev/null || true
  : > "$gate"
  wait "$job" 2>/dev/null; rc=$?
  if [ "$rc" -ne 0 ] && [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/old" ] && \
    [ "$(cat "$WS/tests/user-test")" = user-owned ] && [ ! -e "$PREFIX/versions/waiting" ]; then
    ok U6-cancel-preserves-app-and-state
  else no U6-cancel-preserves-app-and-state "rc=$rc $(cat "$WORK/waiting.log")"; fi
else
  no U5-concurrent-activation-refused 'checker never reached gate'
  no U6-cancel-preserves-app-and-state 'checker never reached gate'
  : > "$gate"; wait "$job" 2>/dev/null || true
fi

# U7: a state-only collaboration remains reusable after app copies have been retired.
rm -rf "$WS/bin"
printf 'protocol\n' > "$WS/PROTOCOL.md"
out="$(install_run --install-dir "$PREFIX/versions/binless" --version binless 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ ! -e "$WS/bin" ] && [ "$(cat "$WS/tests/user-test")" = user-owned ]; then
  ok U7-binless-workspace-preserved
else no U7-binless-workspace-preserved "rc=$rc $out"; fi

# U8: an explicit destination inside workspace data cannot turn an app install into a state write.
mkdir -p "$WS/bin"; cp "$APP/bin/mercury" "$WS/bin/mercury"
out="$(install_run --install-dir "$WS/nested-app" --version nested 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$WS/nested-app" ]; then
  ok U8-workspace-destination-overlap-refused
else no U8-workspace-destination-overlap-refused "rc=$rc $out"; fi

# 2026-09-09T19:03:27-05:00 — protocol_version: 1
# U9: SIGKILL bypasses shell traps; the next operation recovers the owned candidate.
ln -sfn "$PREFIX/versions/old" "$PREFIX/current"
gate="$WORK/kill-gate"
TEST_DOCTOR_GATE="$gate" install_run --install-dir "$PREFIX/versions/killed" --version killed > "$WORK/killed.log" 2>&1 &
job=$!
n=0
while [ ! -f "$gate.ready" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n+1)); done
if [ -f "$gate.ready" ]; then
  kill -KILL "$(cat "$gate.ready")" 2>/dev/null || true
  : > "$gate"
  wait "$job" 2>/dev/null || true
  # Wait for the short-lived checker to release any inherited descriptor as well.
  sleep 0.15
  out="$(install_run --install-dir "$PREFIX/versions/recovered" --version recovered 2>&1)"; rc=$?
  if [ "$rc" -eq 0 ] && [ ! -e "$PREFIX/versions/killed" ] && \
    [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/recovered" ] && \
    [ "$(cat "$WS/tests/user-test")" = user-owned ]; then
    ok U9-crash-recovered-under-lock
  else no U9-crash-recovered-under-lock "rc=$rc $out"; fi
else
  no U9-crash-recovered-under-lock "checker never reached gate"
  : > "$gate"; wait "$job" 2>/dev/null || true
fi

# U10: resolving a symlinked parent must not bypass source/workspace retention.
ln -s "$WS" "$WORK/workspace-alias"
out="$(install_run --install-dir "$WORK/workspace-alias/hidden-app" --version alias 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$WS/hidden-app" ]; then
  ok U10-alias-overlap-refused
else no U10-alias-overlap-refused "rc=$rc $out"; fi

# 2026-09-09T19:03:00-05:00 — protocol_version: 1
old_current="$(readlink "$PREFIX/current")"
old_command="$(readlink "$USER_BIN/mercury")"
out="$(TEST_OBSTRUCT_LINK="$USER_BIN/mercurynew" install_run --install-dir "$PREFIX/versions/link-fail" --version link-fail 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(readlink "$PREFIX/current")" = "$old_current" ] && \
  [ "$(readlink "$USER_BIN/mercury")" = "$old_command" ] && [ ! -e "$PREFIX/versions/link-fail" ] && \
  [ "$(cat "$USER_BIN/mercurynew")" = 'external obstruction' ]; then
  ok U11-partial-command-publication-rolled-back
else no U11-partial-command-publication-rolled-back "$out"; fi

# 2026-09-09T19:07:00-05:00 — protocol_version: 1
# Kill immediately after the atomic current rename. That publication is the commit point; a
# subsequent install must not delete the version a newly launched process could already be using.
rm -f "$USER_BIN/mercurynew"
ln -s "$PREFIX/current/bin/mercurynew" "$USER_BIN/mercurynew"
mkdir -p "$TEST_HOME/.local/bin"
real_perl="$(command -v perl)"
cat > "$TEST_HOME/.local/bin/perl" <<'SHIM'
#!/usr/bin/env bash
last=""; for arg in "$@"; do last="$arg"; done
if [ "$last" = "${TEST_KILL_CURRENT:-}" ] && [ "$1" = -e ]; then
  "$TEST_REAL_PERL" "$@" || exit $?
  if [ "$(readlink "$TEST_KILL_CURRENT")" = "$TEST_KILL_VERSION" ]; then kill -KILL "$PPID"; fi
  exit 0
fi
exec "$TEST_REAL_PERL" "$@"
SHIM
chmod +x "$TEST_HOME/.local/bin/perl"
out="$(TEST_KILL_CURRENT="$PREFIX/current" TEST_KILL_VERSION="$PREFIX/versions/activated" \
  install_run --install-dir "$PREFIX/versions/activated" --version activated 2>&1)"; killed_rc=$?
rm "$TEST_HOME/.local/bin/perl"
activated_before="$(readlink "$PREFIX/current")"
recover_out="$(install_run --install-dir "$PREFIX/versions/after-activation" --version after-activation 2>&1)"; rc=$?
if [ "$killed_rc" -ne 0 ] && [ "$activated_before" = "$PREFIX/versions/activated" ] && \
  [ "$rc" -eq 0 ] && [ -f "$PREFIX/versions/activated/.mercury-install-root" ]; then
  ok U12-current-publication-is-commit-point
else no U12-current-publication-is-commit-point "killed_rc=$killed_rc rc=$rc $out $recover_out"; fi

# 2026-09-09T19:29:00-05:00 — protocol_version: 1; U0 B1/B2 regression tests.
out="$(TEST_LINGER_FILE="$WORK/lingering.pid" install_run --install-dir "$PREFIX/versions/linger" --version linger 2>&1)"; rc1=$?
out2="$(install_run --install-dir "$PREFIX/versions/after-linger" --version after-linger 2>&1)"; rc2=$?
if [ -f "$WORK/lingering.pid" ]; then kill "$(cat "$WORK/lingering.pid")" 2>/dev/null || true; fi
if [ "$rc1" -eq 0 ] && [ "$rc2" -eq 0 ]; then ok U13-lingering-tool-child-does-not-hold-lock
else no U13-lingering-tool-child-does-not-hold-lock "first=$rc1 next=$rc2 $out $out2"; fi

cat > "$WORK/lock-probe" <<'PROBE'
#!/usr/bin/env bash
set -euo pipefail
. "$1"
mercury_lock_enter "$2" "$BASH" "$0" "$@"
if [ "${3:-parent}" = child ]; then exit 0; fi
if "$BASH" "$0" "$1" "$2" child; then exit 42; fi
PROBE
out="$("$TEST_SHELL" "$WORK/lock-probe" "$ROOT/bin/mercury-install-state.sh" "$WORK/probe.lock" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ]; then ok U14-child-cannot-reenter-parent-lock
else no U14-child-cannot-reenter-parent-lock "rc=$rc $out"; fi

mkdir "$PREFIX/.install-transaction"
printf 'keep\n' > "$PREFIX/.install-transaction/private"
old_current="$(readlink "$PREFIX/current")"
out="$(install_run --install-dir "$PREFIX/versions/foreign" --version foreign 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(cat "$PREFIX/.install-transaction/private" 2>/dev/null)" = keep ] && \
  [ "$(readlink "$PREFIX/current")" = "$old_current" ] && printf '%s\n' "$out" | grep -qF "$PREFIX/.install-transaction"; then
  ok U15-foreign-journal-refused-and-preserved
else no U15-foreign-journal-refused-and-preserved "$out"; fi
rm -rf "$PREFIX/.install-transaction"

# Kill journal initialization before its format marker. The unclaimed stage remains distinguishable.
real_mkdir="$(command -v mkdir)"
cat > "$TEST_HOME/.local/bin/mkdir" <<'SHIM'
#!/usr/bin/env bash
if [ "${TEST_KILL_JOURNAL:-0}" = 1 ]; then
  for arg in "$@"; do
    case "$arg" in */.mercury-journal.*/owned) kill -KILL "$PPID"; exit 137 ;; esac
  done
fi
exec "$TEST_REAL_MKDIR" "$@"
SHIM
chmod +x "$TEST_HOME/.local/bin/mkdir"
out="$(TEST_KILL_JOURNAL=1 install_run --install-dir "$PREFIX/versions/journal-kill" --version journal-kill 2>&1)"; killed_rc=$?
rm "$TEST_HOME/.local/bin/mkdir"
retained="$(find "$PREFIX" -maxdepth 1 -name '.mercury-journal.*' -type d -print)"
if [ ! -e "$PREFIX/.install-transaction" ]; then unpublished=1; else unpublished=0; fi
out2="$(install_run --install-dir "$PREFIX/versions/after-journal-kill" --version after-journal-kill 2>&1)"; rc=$?
if [ "$killed_rc" -ne 0 ] && [ "$unpublished" -eq 1 ] && [ -n "$retained" ] && [ -d "$retained" ] && [ "$rc" -eq 0 ]; then
  ok U16-interrupted-journal-initialization-retained
else no U16-interrupted-journal-initialization-retained "killed=$killed_rc next=$rc $out $out2"; fi

# An enrolled service refreshes only after publication. An ordinary update enrolls nobody.
cat > "$APP/bin/mercury-cloud" <<'CLOUD'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$HOME/cloud-hooks"
CLOUD
chmod +x "$APP/bin/mercury-cloud"
out="$(install_run --install-dir "$PREFIX/versions/cloud-unenrolled" --version cloud-unenrolled 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ]; then ok U17-no-implicit-cloud-enrollment
else no U17-no-implicit-cloud-enrollment "$rc $out"; fi
mkdir -p "$TEST_HOME/.config/mercury"
printf '{}\n' > "$TEST_HOME/.config/mercury/cloud.json"
out="$(install_run --install-dir "$PREFIX/versions/cloud-enrolled" --version cloud-enrolled 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = install-service ]; then ok U18-enrolled-cloud-refresh-after-activation
else no U18-enrolled-cloud-refresh-after-activation "$rc $out"; fi
rm -f "$TEST_HOME/cloud-hooks"
out="$(TEST_FAIL_DOCTOR=1 install_run --install-dir "$PREFIX/versions/cloud-failed" --version cloud-failed 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ]; then ok U19-failed-install-never-refreshes-cloud
else no U19-failed-install-never-refreshes-cloud "$rc $out"; fi

rm -f "$TEST_HOME/.config/mercury/cloud.json"
printf '{}\n' > "$TEST_HOME/.config/mercury/cloud-bootstrap.json"
out="$(install_run --install-dir "$PREFIX/versions/cloud-bootstrap" --version cloud-bootstrap 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = install-service ]; then ok U20-managed-grant-starts-service-after-activation
else no U20-managed-grant-starts-service-after-activation "$rc $out"; fi
rm -f "$TEST_HOME/cloud-hooks"
out="$(TEST_FAIL_DOCTOR=1 install_run --install-dir "$PREFIX/versions/cloud-bootstrap-failed" --version cloud-bootstrap-failed 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ]; then ok U21-failed-install-never-consumes-grant
else no U21-failed-install-never-consumes-grant "$rc $out"; fi

# A bundled lab profile triggers prospective activation, only after successful publication.
rm -f "$TEST_HOME/.config/mercury/cloud-bootstrap.json" "$TEST_HOME/cloud-hooks"
mkdir -p "$APP/packaging/cloud"
for helper in mercury-package mercury-install-state.sh mercury-resolve.sh; do cp -p "$ROOT/bin/$helper" "$APP/bin/$helper"; done
cp -p "$ROOT/packaging/project-record.pl" "$APP/packaging/project-record.pl"
printf '{}\n' > "$APP/packaging/cloud/lab-profile.json"
printf 'ship\tprefix\tpackaging/\tfixture\n' >> "$APP/packaging/manifest.tsv"
out="$(install_run --install-dir "$PREFIX/versions/cloud-lab" --version cloud-lab 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = activate-lab ]; then ok U22-bundled-lab-automatically-activates
else no U22-bundled-lab-automatically-activates "$rc $out"; fi
rm -f "$TEST_HOME/cloud-hooks"
out="$(TEST_FAIL_DOCTOR=1 install_run --install-dir "$PREFIX/versions/cloud-lab-failed" --version cloud-lab-failed 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ]; then ok U23-failed-install-never-activates-lab
else no U23-failed-install-never-activates-lab "$rc $out"; fi
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" "$TEST_SHELL" "$ROOT/install.sh" --dry-run --source "$APP" --version cloud-lab-dry 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ]; then ok U24-dry-run-never-activates-lab
else no U24-dry-run-never-activates-lab "$rc $out"; fi

# A required local setup failure happens after publication: retain the app, fail honestly,
# and let exactly the same verified installer retry without replacing any program bytes.
cat >> "$APP/bin/mercury-cloud" <<'CLOUD'
[ ! -e "$HOME/fail-cloud" ]
CLOUD
touch "$TEST_HOME/fail-cloud"
out="$(install_run --install-dir "$PREFIX/versions/cloud-partial" --version cloud-partial 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/cloud-partial" ] &&
   ! printf '%s' "$out" | grep -q 'INSTALL PASS'; then ok U25-cloud-failure-preserves-published-app-and-fails
else no U25-cloud-failure-preserves-published-app-and-fails "$rc $out"; fi
rm -f "$TEST_HOME/fail-cloud" "$TEST_HOME/cloud-hooks"
out="$(install_run --install-dir "$PREFIX/versions/cloud-partial" --version cloud-partial 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = activate-lab ] &&
   [ "$(cat "$WS/tests/user-test")" = user-owned ]; then ok U26-identical-install-retries-cloud-setup
else no U26-identical-install-retries-cloud-setup "$rc $out"; fi
printf '\n# altered payload\n' >> "$APP/bin/mercury-cloud"
rm -f "$TEST_HOME/cloud-hooks"
out="$(install_run --install-dir "$PREFIX/versions/cloud-partial" --version cloud-partial 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ]; then ok U27-modified-retry-cannot-run-setup
else no U27-modified-retry-cannot-run-setup "$rc $out"; fi

# Authorization is a separate, recoverable outcome after app commitment.
cat >> "$APP/bin/mercury-cloud" <<'CLOUD'
[ ! -e "$HOME/auth-needed" ] || exit 20
CLOUD
touch "$TEST_HOME/auth-needed"
out="$(install_run --install-dir "$PREFIX/versions/cloud-auth" --version cloud-auth 2>&1)"; rc=$?
if [ "$rc" -eq 20 ] && [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/cloud-auth" ] &&
   printf '%s' "$out" | grep -q 'cloud=authorization-pending'; then ok U28-authorization-pending-is-distinct-and-retains-app
else no U28-authorization-pending-is-distinct-and-retains-app "$rc $out"; fi
rm -f "$TEST_HOME/cloud-hooks"
out="$(install_run --complete-cloud "$PREFIX/versions/cloud-auth" 2>&1)"; rc=$?
if [ "$rc" -eq 20 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = complete-setup ]; then ok U29-completion-keeps-unavailable-authorization-pending
else no U29-completion-keeps-unavailable-authorization-pending "$rc $out"; fi
rm -f "$TEST_HOME/auth-needed" "$TEST_HOME/cloud-hooks"
out="$(install_run --complete-cloud "$PREFIX/versions/cloud-auth" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = complete-setup ] &&
   [ "$(cat "$WS/tests/user-test")" = user-owned ]; then ok U30-completion-reuses-verified-current-app
else no U30-completion-reuses-verified-current-app "$rc $out"; fi
rm -f "$TEST_HOME/cloud-hooks"
out="$(install_run --complete-cloud "$PREFIX/versions/cloud-lab" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ] &&
   [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/cloud-auth" ]; then ok U31-completion-never-activates-another-version
else no U31-completion-never-activates-another-version "$rc $out"; fi
printf '\n# changed installed bytes\n' >> "$PREFIX/versions/cloud-auth/bin/mercury-cloud"
out="$(install_run --complete-cloud "$PREFIX/versions/cloud-auth" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ] &&
   printf '%s' "$out" | grep -q 'integrity check failed'; then ok U32-completion-revalidates-current-inventory
else no U32-completion-revalidates-current-inventory "$rc $out"; fi
out="$(install_run --stage-only --install-dir "$PREFIX/versions/cloud-staged" --version cloud-staged 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ] &&
   [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/cloud-auth" ]; then ok U33-staging-never-starts-cloud-authorization
else no U33-staging-never-starts-cloud-authorization "$rc $out"; fi

# A Git checkout made under umask 002 has 664 data and 775 programs. Exercise
# the real profile reader after the real installer, with a synthetic credential.
for module in managed common enrollment local cloud_control; do
  cp "$ROOT/packaging/cloud/$module.py" "$APP/packaging/cloud/$module.py"
done
python3 - "$APP/packaging/cloud/lab-profile.json" <<'PY'
import json,sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({'schema':'mercury-cloud-lab-v1',
    'lab_id':'a'*32,'token':'a'*32+'.'+'b'*64,'endpoint':'https://fixture.invalid',
    'sources':[{'kind':'audit'},{'kind':'legacy-telemetry'}],'managed':True})+'\n')
PY
cat > "$APP/bin/mercury-cloud" <<'CLOUD'
#!/usr/bin/env bash
set -eu
app="$(cd "$(dirname "$0")/.." && pwd)"
PYTHONDONTWRITEBYTECODE=1 python3 - "$app/packaging/cloud" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from managed import read_profile
read_profile(Path(sys.argv[1])/'lab-profile.json')
PY
printf '%s\n' "$*" >> "$HOME/cloud-hooks"
CLOUD
chmod 775 "$APP/bin/mercury-cloud"
ln -s lab-profile.json "$APP/packaging/cloud/profile-alias"
group_writable_tree() {
  python3 - "$1" <<'PY'
from pathlib import Path
import sys
root=Path(sys.argv[1])
for p in [root,*root.rglob('*')]:
    if not p.is_symlink():p.chmod(0o775 if p.is_dir() or p.stat().st_mode&0o100 else 0o664)
PY
}
tree_snapshot() {
  python3 - "$1" <<'PY'
from pathlib import Path
import hashlib,json,sys
root=Path(sys.argv[1]);out={}
for p in [root,*root.rglob('*')]:
    out[str(p.relative_to(root))]=[p.lstat().st_mode,
        str(p.readlink()) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'directory']
print(json.dumps(out,sort_keys=True))
PY
}
canonical_tree() {
  python3 - "$1" <<'PY'
from pathlib import Path
import stat,sys
root=Path(sys.argv[1]);bad=[]
for p in [root,*root.rglob('*')]:
    if p.is_symlink():continue
    mode=stat.S_IMODE(p.stat().st_mode)
    if mode!=(0o755 if p.is_dir() or mode&0o100 else 0o644):bad.append(str(p.relative_to(root)))
if bad:print('noncanonical permissions: '+', '.join(bad))
sys.exit(bool(bad))
PY
}
group_writable_tree "$APP"
chmod 660 "$WS/tests/user-test"
source_before="$(tree_snapshot "$APP")"
rm -f "$TEST_HOME/cloud-hooks"
out="$(umask 002; install_run --install-dir "$PREFIX/versions/permissions" --version permissions 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$TEST_HOME/cloud-hooks" 2>/dev/null)" = activate-lab ]; then
  ok U34-umask002-real-lab-profile-accepted
else no U34-umask002-real-lab-profile-accepted "$rc $out"; fi
if canonical_tree "$PREFIX/versions/permissions"; then ok U35-installed-files-and-directories-canonical
else no U35-installed-files-and-directories-canonical; fi
if [ "$(tree_snapshot "$APP")" = "$source_before" ] &&
   [ "$(cat "$WS/tests/user-test")" = user-owned ] &&
   [ "$(perl -e 'printf "%o", (stat($ARGV[0]))[2]&07777' "$WS/tests/user-test")" = 660 ]; then
  ok U36-normalization-preserves-checkout-and-user-data
else no U36-normalization-preserves-checkout-and-user-data; fi

# Already-published versions from older installers retain the same canonical
# inventory despite bad write bits. A verified retry must repair modes, not bytes.
for operation in retry activate complete; do
  group_writable_tree "$PREFIX/versions/permissions"
  rm -f "$TEST_HOME/cloud-hooks"
  case "$operation" in
    retry) out="$(install_run --install-dir "$PREFIX/versions/permissions" --version permissions 2>&1)"; rc=$? ;;
    activate) out="$(install_run --activate "$PREFIX/versions/permissions" 2>&1)"; rc=$? ;;
    complete) out="$(install_run --complete-cloud "$PREFIX/versions/permissions" 2>&1)"; rc=$? ;;
  esac
  if [ "$rc" -eq 0 ] && [ -s "$TEST_HOME/cloud-hooks" ] && canonical_tree "$PREFIX/versions/permissions" &&
     [ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/permissions" ]; then
    ok "U37-$operation-repairs-verified-current-permissions"
  else no "U37-$operation-repairs-verified-current-permissions" "$rc $out"; fi
done

# An edited profile or an external hardlink must never be blessed by chmod.
profile="$PREFIX/versions/permissions/packaging/cloud/lab-profile.json"
printf '\n' >> "$profile"; chmod 664 "$profile"
rm -f "$TEST_HOME/cloud-hooks"
out="$(install_run --install-dir "$PREFIX/versions/permissions" --version permissions 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ] &&
   [ "$(perl -e 'printf "%o", (stat($ARGV[0]))[2]&07777' "$profile")" = 664 ]; then
  ok U38-changed-bytes-refused-before-mode-repair
else no U38-changed-bytes-refused-before-mode-repair "$rc $out"; fi
cp "$APP/packaging/cloud/lab-profile.json" "$profile"; chmod 664 "$profile"
ln "$profile" "$WORK/external-profile"
out="$(install_run --install-dir "$PREFIX/versions/permissions" --version permissions 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$TEST_HOME/cloud-hooks" ] &&
   [ "$(perl -e 'printf "%o", (stat($ARGV[0]))[2]&07777' "$WORK/external-profile")" = 664 ]; then
  ok U39-hardlinked-profile-refused-without-changing-external-file
else no U39-hardlinked-profile-refused-without-changing-external-file "$rc $out"; fi
rm -f "$WORK/external-profile"
before="$(tree_snapshot "$PREFIX/versions/permissions")"
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" "$TEST_SHELL" "$ROOT/install.sh" --dry-run --source "$APP" \
  --install-dir "$PREFIX/versions/permissions" --version permissions --current-link "$PREFIX/current" \
  --bin-dir "$USER_BIN" --workspace "$WS" --project "$WORK" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(tree_snapshot "$PREFIX/versions/permissions")" = "$before" ]; then
  ok U40-dry-run-never-repairs-permissions
else no U40-dry-run-never-repairs-permissions "$rc $out"; fi

# U41: a channel update repairs a malformed ID bucket in an existing private store.
audit="$TEST_HOME/.local/share/mercury/audit"
mkdir -p "$(dirname "$audit")"
store="$ROOT/packaging/audit/store.pl"
boundary="$(perl "$store" init "$audit" && perl "$store" ensure-vocabulary-boundary "$audit")"
bucket="$audit/ids/$(printf %.2s "$boundary").idx"
if [ -n "$boundary" ] && [ -f "$bucket" ]; then
  printf '%065d' 0 > "$bucket"
  out="$(install_run --install-dir "$PREFIX/versions/repair" --version repair --channel-commit "$(printf '%040d' 1)" 2>&1)"; rc=$?
  if [ "$rc" = 0 ] && [ "$(cat "$bucket")" = "$boundary" ] && perl "$store" verify "$audit" >/dev/null &&
     [ "$(perl "$store" vocabulary-boundary "$audit" | grep -c "$boundary")" = 1 ]; then
    ok U41-channel-repairs-malformed-audit-ID-index
  else no U41-channel-repairs-malformed-audit-ID-index "$out"; fi
else no U41-create-private-store; fi

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
