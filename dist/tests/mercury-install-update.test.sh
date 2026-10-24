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
    MERCURY_TELEMETRY_DISABLE=1 TEST_FAIL_DOCTOR="${TEST_FAIL_DOCTOR:-0}" \
    TEST_LINGER_FILE="${TEST_LINGER_FILE:-}" TEST_KILL_JOURNAL="${TEST_KILL_JOURNAL:-0}" TEST_REAL_MKDIR="${real_mkdir:-/usr/bin/mkdir}" \
    TEST_REAL_PERL="${real_perl:-/usr/bin/perl}" TEST_KILL_CURRENT="${TEST_KILL_CURRENT:-}" TEST_KILL_VERSION="${TEST_KILL_VERSION:-}" \
    TEST_OBSTRUCT_LINK="${TEST_OBSTRUCT_LINK:-}" TEST_DOCTOR_GATE="${TEST_DOCTOR_GATE:-}" \
    "$TEST_SHELL" "$ROOT/install.sh" --install --confirm --source "$APP" \
    --current-link "$PREFIX/current" --bin-dir "$USER_BIN" --workspace "$WS" \
    --project "$WORK" "$@"
}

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
out="$(install_run --install-dir "$PREFIX/versions/good" --version good 2>&1)"; rc=$?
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

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
