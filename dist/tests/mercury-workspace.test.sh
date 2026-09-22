#!/usr/bin/env bash
# codex — 2026-09-22 — protocol_version: 1: shared physical repositories are valid.
# codex — 2026-09-18 — protocol_version: 1: v2 registration failures and explicit recovery
# codex — 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# codex — 2026-09-09T18:25:00-05:00 — protocol_version: 1
# Real registration/init failure tests in a disposable HOME; no tmux or agent launch.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
TEST_HOME="$WORK/home"; REG="$TEST_HOME/.config/mercury/projects.tsv"
BRIEFS="$TEST_HOME/.config/mercury/projects"
mkdir -p "$TEST_HOME" "$WORK/repo with spaces"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n%s\n' "$1" "${2:-}"; fail=$((fail+1)); }
run() {
  env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" \
    MERCURY_SOURCE_ROOT="$ROOT" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
    "$@"
}
reg() { run "$ROOT/bin/mercury" add-project "$@"; }

run "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
P="$TEST_HOME/.mercury/projects"
for n in empty identity occupied late crash racing foreign; do mkdir -p "$WORK/repo-$n"; done
# W1: failed initialization never publishes a ready record; a retry succeeds.
out="$(run env MERCURY_INIT_BIN=/usr/bin/false "$ROOT/bin/mercury" add-project Alpha "$WORK/repo with spaces" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$P/alpha" ] && ok W1-failed-init-not-registered || no W1-failed-init-not-registered "$out"
out="$(reg Alpha "$WORK/repo with spaces" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$P/alpha/project.md" ] && [ ! -e "$P/alpha/bin" ] && ok W1-retry-after-init-failure || no W1-retry-after-init-failure "$out"
# W2: a missing repository cannot become ready.
out="$(reg Missing "$WORK/missing-repo" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$P/missing" ] && ok W2-missing-repo-refused-before-registration || no W2-missing-repo-refused-before-registration "$out"
# W3: zero exit without a baseline is still a failure.
out="$(run env MERCURY_INIT_BIN=/usr/bin/true "$ROOT/bin/mercury" add-project Empty "$WORK/repo-empty" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$P/empty" ] && ok W3-empty-successful-init-rejected || no W3-empty-successful-init-rejected "$out"
# W4: record carries identity without relying on inherited environment.
out="$(reg Identity "$WORK/repo-identity" 2>&1)"; rc=$?; record="$P/identity/project.md"
[ "$rc" -eq 0 ] && grep -qx 'project_id: identity' "$record" && grep -qxF "repo_dir: $WORK/repo-identity" "$record" && ok W4-self-describing-collaboration || no W4-self-describing-collaboration "$out"
# W5: an occupied destination remains Operator data, never scaffolded around.
mkdir -p "$P/occupied"; printf 'keep\n' > "$P/occupied/private"
out="$(reg Occupied "$WORK/repo-occupied" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(cat "$P/occupied/private")" = keep ] && [ ! -f "$P/occupied/project.md" ] && ok W5-nonworkspace-preserved-and-refused || no W5-nonworkspace-preserved-and-refused "$out"

# W6: direct failed init leaves no partial workspace; a repaired source can retry.
mkdir -p "$WORK/broken-app"
cp -pR "$ROOT/bin" "$ROOT/templates" "$ROOT/tests" "$ROOT/packaging" "$WORK/broken-app/"
cp -p "$ROOT/install.sh" "$WORK/broken-app/install.sh"
rm "$WORK/broken-app/bin/mercury-intake"
out="$(run env MERCURY_SOURCE_ROOT="$WORK/broken-app" MERCURY_HOME="$WORK/partial" \
  "$WORK/broken-app/bin/mercury-init" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$WORK/partial" ]; then
  ok W6-direct-init-failure-no-partial-workspace
else no W6-direct-init-failure-no-partial-workspace "rc=$rc $out"; fi

# W7: the recovery command has an explicit target, independent of an inherited home binding.
out="$(run env MERCURY_HOME="$WORK/wrong-home" "$ROOT/bin/mercury-init" "$WORK/explicit target" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ -f "$WORK/explicit target/STARTUP.md" ] && [ ! -e "$WORK/wrong-home" ]; then
  ok W7-explicit-init-target
else no W7-explicit-init-target "rc=$rc $out"; fi

# W8: explicit refresh keeps source-only publishing tools, custom helpers and local instructions.
# codex — 2026-09-18 — protocol_version: 1: real pre-v2 initializer for retained legacy fixtures.
. "$ROOT/tests/fixtures/older-initializers/legacy-app.sh"
LEGACY_APP="$WORK/legacy-fixture-app"
mercury_test_legacy_app "$ROOT" "$LEGACY_APP" || exit 2
LEGACY_INIT="$LEGACY_APP/bin/mercury-init"
refresh_target="$WORK/refresh"
run env MERCURY_SOURCE_ROOT="$LEGACY_APP" MERCURY_HOME="$refresh_target" "$LEGACY_INIT" > "$WORK/init.log" 2>&1
mkdir -p "$refresh_target/packaging/frozen-repo"
printf 'publisher\n' > "$refresh_target/packaging/frozen-repo/tool"
printf 'helper\n' > "$refresh_target/bin/user-helper"
printf 'custom startup\n' > "$refresh_target/STARTUP.md"
printf 'custom protocol\n' > "$refresh_target/PROTOCOL.md"
printf 'custom readme\n' > "$refresh_target/README.md"
out="$(run env MERCURY_HOME="$refresh_target" "$ROOT/bin/mercury-init" "$refresh_target/" --refresh 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ "$(cat "$refresh_target/packaging/frozen-repo/tool" 2>/dev/null)" = publisher ] && \
  [ "$(cat "$refresh_target/bin/user-helper" 2>/dev/null)" = helper ] && \
  [ "$(cat "$refresh_target/STARTUP.md")" = 'custom startup' ] && \
  [ "$(cat "$refresh_target/PROTOCOL.md")" = 'custom protocol' ] && \
  [ "$(cat "$refresh_target/README.md")" = 'custom readme' ]; then
  ok W8-refresh-preserves-owned-files
else no W8-refresh-preserves-owned-files "rc=$rc $out"; fi

# codex — 2026-09-20 — protocol_version: 1: verify the actual v2 collaboration memory scope.
# W9: a completed scaffold can follow startup's required reads without fabricating active work.
baseline_target="$WORK/baseline"
run env MERCURY_HOME="$baseline_target" "$ROOT/bin/mercury-init" > "$WORK/baseline.log" 2>&1
baseline_collab="$baseline_target/projects/mercury"
complete=1
for rel in HANDOFF.md memory/INDEX.codex.md memory/INDEX.claude-code.md log/handoff.codex.md log/handoff.claude-code.md; do
  [ -f "$baseline_collab/$rel" ] || complete=0
done
if [ "$complete" -eq 1 ] && grep -q '^task_id: none$' "$baseline_collab/HANDOFF.md" && \
  grep -q '^to: none$' "$baseline_collab/HANDOFF.md" && \
  run env MERCURY_HOME="$baseline_target" MERCURY_COLLAB="$baseline_collab" "$ROOT/bin/mercury-memory" verify > "$WORK/memory.log" 2>&1; then
  ok W9-neutral-complete-startup-state
else no W9-neutral-complete-startup-state "$(cat "$WORK/baseline.log")"; fi

# W10/W11: portable self-describing record and its pane binding.
mkdir -p "$TEST_HOME/code"
out="$(reg Portable "$TEST_HOME/code" 2>&1)"; rc=$?; record="$P/portable/project.md"
[ "$rc" -eq 0 ] && grep -qx 'record: project' "$record" && grep -qx 'project_id: portable' "$record" && grep -qx 'state: ready' "$record" && grep -qx 'repo_dir: $HOME/code' "$record" && grep -q '^finalized: ' "$record" && ok W10-project-record-schema-and-portable-repo || no W10-project-record-schema-and-portable-repo "$out"
out="$(run env MERCURY_AGENT=codex MERCURY_HOME="$TEST_HOME/.mercury" MERCURY_COLLAB="$P/portable" MERCURY_PROJECT_ID=portable "$ROOT/bin/mercury" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -qxF "record=$record" && ok W11-whoami-record-path || no W11-whoami-record-path "$out"
# W12: physical repository aliases retain distinct project identities.
ln -s "$WORK/repo with spaces" "$WORK/repo-alias"
out="$(reg Alias "$WORK/repo-alias" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -qx 'project_id: alias' "$P/alias/project.md" && [ -f "$P/alias/HANDOFF.md" ] && ok W12-shared-repo-alias-accepted || no W12-shared-repo-alias-accepted "$out"
# W13/14: fail the final publication after the baseline is built, then retry.
mkdir -p "$TEST_HOME/.local/bin"
cat > "$TEST_HOME/.local/bin/perl" <<'STUB'
#!/usr/bin/env bash
case "$*" in *'mercury: publish:'*) exit 77;; esac
exec /usr/bin/perl "$@"
STUB
chmod +x "$TEST_HOME/.local/bin/perl"
out="$(reg Late "$WORK/repo-late" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$P/late" ] && [ -z "$(find "$P" -maxdepth 1 -name '.stage-late.*' -print)" ] && [ "$(cat "$P/occupied/private")" = keep ] && ok W13-late-failure-rolls-back-scaffold || no W13-late-failure-rolls-back-scaffold "$out"
rm "$TEST_HOME/.local/bin/perl"
out="$(reg Late "$WORK/repo-late" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$P/late/project.md" ] && ok W14-late-failure-retries-cleanly || no W14-late-failure-retries-cleanly "$out"
# W15: fresh home init explicitly requests the operational layout.
out="$(run "$ROOT/bin/mercury-init" "$WORK/fresh-home" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$WORK/fresh-home/projects/mercury/project.md" ] && ok W15-default-fresh-init || no W15-default-fresh-init "$out"
# W16/17: home lock protects concurrent publication; killed publisher leaves recognizable claims.
cat > "$WORK/gated-init" <<'GATE'
#!/usr/bin/env bash
[ -z "${MERCURY_TRANSACTION_FD:-}${MERCURY_TRANSACTION_OWNER:-}" ] || exit 89
"$MERCURY_TEST_INIT_REAL" || exit 1
printf '%s\n' "$PPID" > "$MERCURY_TEST_INIT_GATE.ready"
n=0
while [ ! -e "$MERCURY_TEST_INIT_GATE" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n+1)); done
GATE
chmod +x "$WORK/gated-init"; gate="$WORK/init-gate"
run env MERCURY_INIT_BIN="$WORK/gated-init" MERCURY_TEST_INIT_REAL="$ROOT/bin/mercury-init" MERCURY_TEST_INIT_GATE="$gate" "$ROOT/bin/mercury" add-project Crash "$WORK/repo-crash" > "$WORK/crash.log" 2>&1 & job=$!
n=0; while [ ! -f "$gate.ready" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n+1)); done
if [ -f "$gate.ready" ]; then
 out="$(run env MERCURY_LOCK_WAIT_SECONDS=0 "$ROOT/bin/mercury" add-project Racing "$WORK/repo-racing" 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && [ ! -e "$P/racing" ] && ok W16-concurrent-registration-refused || no W16-concurrent-registration-refused "$out"
 kill -KILL "$(cat "$gate.ready")" 2>/dev/null; : > "$gate"; wait "$job" 2>/dev/null || true
 out="$(reg Crash "$WORK/repo-crash" 2>&1)"; rc=$?
 if [ "$rc" -ne 0 ] && [ -d "$P/crash" ] && [ ! -f "$P/crash/project.md" ] && printf '%s' "$out" | grep -q 'claimed'; then
  # The explicit recovery message permits removing only this empty claim; retain the abandoned hidden stage.
  rmdir "$P/crash"; out="$(reg Crash "$WORK/repo-crash" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ -f "$P/crash/project.md" ] && [ -n "$(find "$P" -maxdepth 1 -name '.stage-crash.*' -print)" ] && ok W17-interrupted-registration-recovers-explicitly || no W17-interrupted-registration-recovers-explicitly "$out"
 else no W17-interrupted-registration-recovers-explicitly "$out"; fi
else
 no W16-concurrent-registration-refused 'init never reached gate'; no W17-interrupted-registration-recovers-explicitly 'init never reached gate'; : > "$gate"; wait "$job" 2>/dev/null || true
fi
# W18: a foreign legacy journal is preserved and cannot steer v2 registration.
mkdir -p "$REG.transaction"; printf 'keep\n' > "$REG.transaction/private"
out="$(reg Foreign "$WORK/repo-foreign" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(cat "$REG.transaction/private")" = keep ] && [ -f "$P/foreign/project.md" ] && ok W18-foreign-registry-journal-preserved || no W18-foreign-registry-journal-preserved "$out"
# W19: whoami can still inspect an explicit legacy bound home for recovery.
out="$(run env MERCURY_AGENT=codex MERCURY_HOME="$WORK/legacy" "$ROOT/bin/mercury" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -qx 'record=' && ok W19-whoami-missing-record-empty || no W19-whoami-missing-record-empty "$out"
printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
