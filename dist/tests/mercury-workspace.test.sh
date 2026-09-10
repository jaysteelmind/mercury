#!/usr/bin/env bash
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

# W1: failed initialization cannot become a ready registry row or brief; retry must work.
out="$(run env MERCURY_INIT_BIN=/usr/bin/false "$ROOT/bin/mercury" add-project \
  Alpha "$WORK/alpha" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && ! grep -q '^Alpha' "$REG" 2>/dev/null && [ ! -e "$BRIEFS/alpha.md" ]; then
  ok W1-failed-init-not-registered
else no W1-failed-init-not-registered "rc=$rc $out"; fi
out="$(reg Alpha "$WORK/alpha" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ -f "$WORK/alpha/STARTUP.md" ] && grep -q '^Alpha' "$REG"; then
  ok W1-retry-after-init-failure
else no W1-retry-after-init-failure "rc=$rc $out"; fi

# W2: nonexistent code directory is not silently advertised as ready.
out="$(reg Missing "$WORK/missing-collab" "$WORK/missing-repo" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && ! grep -q '^Missing' "$REG" 2>/dev/null && [ ! -e "$BRIEFS/missing.md" ]; then
  ok W2-missing-repo-refused-before-registration
else no W2-missing-repo-refused-before-registration "rc=$rc $out"; fi

# W3: init returning zero without making a workspace is also a failed registration.
out="$(run env MERCURY_INIT_BIN=/usr/bin/true "$ROOT/bin/mercury" add-project \
  Empty "$WORK/empty-collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && ! grep -q '^Empty' "$REG" 2>/dev/null; then
  ok W3-empty-successful-init-rejected
else no W3-empty-successful-init-rejected "rc=$rc $out"; fi

# W4: project identity is discoverable in the collab without inherited environment.
out="$(reg Identity "$WORK/identity collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
record="$WORK/identity collab/project.md"
if [ "$rc" -eq 0 ] && [ -f "$record" ] && \
  grep -qF "repo_dir: $WORK/repo with spaces" "$record" && \
  grep -qF "collab_dir: $WORK/identity collab" "$record"; then
  ok W4-self-describing-collaboration
else no W4-self-describing-collaboration "rc=$rc $out"; fi

# W5: unknown files in a nonempty target are never overwritten or registered as ready.
mkdir -p "$WORK/occupied"; printf 'keep\n' > "$WORK/occupied/private"
out="$(reg Occupied "$WORK/occupied" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(cat "$WORK/occupied/private")" = keep ] && \
  ! grep -q '^Occupied' "$REG" 2>/dev/null; then
  ok W5-nonworkspace-preserved-and-refused
else no W5-nonworkspace-preserved-and-refused "rc=$rc $out"; fi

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
refresh_target="$WORK/refresh"
run env MERCURY_HOME="$refresh_target" "$ROOT/bin/mercury-init" > "$WORK/init.log" 2>&1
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

# W9: a completed scaffold can follow startup's required reads without fabricating active work.
baseline_target="$WORK/baseline"
run env MERCURY_HOME="$baseline_target" "$ROOT/bin/mercury-init" > "$WORK/baseline.log" 2>&1
complete=1
for rel in HANDOFF.md memory/INDEX.codex.md memory/INDEX.claude-code.md log/handoff.codex.md log/handoff.claude-code.md; do
  [ -f "$baseline_target/$rel" ] || complete=0
done
if [ "$complete" -eq 1 ] && grep -q '^task_id: none$' "$baseline_target/HANDOFF.md" && \
  grep -q '^to: none$' "$baseline_target/HANDOFF.md" && \
  run env MERCURY_HOME="$baseline_target" "$ROOT/bin/mercury-memory" verify > "$WORK/memory.log" 2>&1; then
  ok W9-neutral-complete-startup-state
else no W9-neutral-complete-startup-state "$(cat "$WORK/baseline.log")"; fi

# codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1
mkdir -p "$TEST_HOME/code"
out="$(reg Portable "$WORK/portable" "$TEST_HOME/code" 2>&1)"; rc=$?
record="$WORK/portable/project.md"
if [ "$rc" -eq 0 ] && grep -qx 'record: project' "$record" && \
  grep -qx 'project_id: portable' "$record" && grep -qx 'state: ready' "$record" && \
  grep -qx 'repo_dir: $HOME/code' "$record" && grep -q '^finalized: ' "$record"; then
  ok W10-project-record-schema-and-portable-repo
else no W10-project-record-schema-and-portable-repo "rc=$rc $out"; fi
out="$(run env MERCURY_AGENT=codex MERCURY_HOME="$WORK/portable" MERCURY_PROJECT="$TEST_HOME/code" \
  "$ROOT/bin/mercury" whoami 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -qxF "record=$record"; then
  ok W11-whoami-record-path
else no W11-whoami-record-path "$out"; fi
ln -s "$WORK/alpha" "$WORK/alpha-alias"
out="$(reg Alias "$WORK/alpha-alias" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && ! grep -q '^Alias' "$REG"; then
  ok W12-collaboration-alias-collision-refused
else no W12-collaboration-alias-collision-refused "$out"; fi

# codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1
# A late metadata failure must undo a newly created collab and preserve unrelated state.
printf 'keep\n' > "$WORK/blocked-brief-directory"
out="$(run env MERCURY_PROJECT_BRIEF_DIR="$WORK/blocked-brief-directory" \
  "$ROOT/bin/mercury" add-project Late "$WORK/late-collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ ! -e "$WORK/late-collab" ] && ! grep -q '^Late' "$REG" && \
  [ "$(cat "$WORK/blocked-brief-directory")" = keep ]; then
  ok W13-late-failure-rolls-back-scaffold
else no W13-late-failure-rolls-back-scaffold "rc=$rc $out"; fi
out="$(reg Late "$WORK/late-collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && grep -q '^Late' "$REG"; then
  ok W14-late-failure-retries-cleanly
else no W14-late-failure-retries-cleanly "$out"; fi

# codex — 2026-09-09T19:01:00-05:00 — protocol_version: 1
out="$(run "$ROOT/bin/mercury-init" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ -f "$TEST_HOME/collab/HANDOFF.md" ]; then
  ok W15-default-fresh-init
else no W15-default-fresh-init "$out"; fi

# codex — 2026-09-09T19:03:00-05:00 — protocol_version: 1
cat > "$WORK/gated-init" <<'GATE'
#!/usr/bin/env bash
[ -z "${MERCURY_TRANSACTION_FD:-}${MERCURY_TRANSACTION_OWNER:-}" ] || exit 89
"$MERCURY_TEST_INIT_REAL" || exit 1
printf '%s\n' "$PPID" > "$MERCURY_TEST_INIT_GATE.ready"
n=0
while [ ! -e "$MERCURY_TEST_INIT_GATE" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n+1)); done
GATE
chmod +x "$WORK/gated-init"
gate="$WORK/init-gate"
run env MERCURY_INIT_BIN="$WORK/gated-init" MERCURY_TEST_INIT_REAL="$ROOT/bin/mercury-init" \
  MERCURY_TEST_INIT_GATE="$gate" "$ROOT/bin/mercury" add-project Crash "$WORK/crash-collab" \
  "$WORK/repo with spaces" > "$WORK/crash.log" 2>&1 &
job=$!
n=0
while [ ! -f "$gate.ready" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n+1)); done
if [ -f "$gate.ready" ]; then
  out="$(reg Racing "$WORK/racing-collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
  if [ "$rc" -ne 0 ] && [ ! -e "$WORK/racing-collab" ]; then
    ok W16-concurrent-registration-refused
  else no W16-concurrent-registration-refused "$out"; fi
  kill -KILL "$(cat "$gate.ready")" 2>/dev/null || true
  : > "$gate"; wait "$job" 2>/dev/null || true
  sleep 0.15
  out="$(reg Crash "$WORK/crash-collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
  if [ "$rc" -eq 0 ] && grep -q '^Crash' "$REG" && [ -f "$WORK/crash-collab/project.md" ] && \
    [ -z "$(find "$WORK" -maxdepth 1 -name '.mercury-stage.*' -print)" ]; then
    ok W17-interrupted-registration-recovers
  else no W17-interrupted-registration-recovers "$out"; fi
else
  no W16-concurrent-registration-refused 'init never reached gate'
  no W17-interrupted-registration-recovers 'init never reached gate'
  : > "$gate"; wait "$job" 2>/dev/null || true
fi

# codex — 2026-09-09T19:29:00-05:00 — protocol_version: 1; registry shares B2 ownership guards.
mkdir "$REG.transaction"
printf 'keep\n' > "$REG.transaction/private"
out="$(reg Foreign "$WORK/foreign-collab" "$WORK/repo with spaces" 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(cat "$REG.transaction/private" 2>/dev/null)" = keep ] && \
  [ ! -e "$WORK/foreign-collab" ] && ! grep -q '^Foreign' "$REG"; then
  ok W18-foreign-registry-journal-preserved
else no W18-foreign-registry-journal-preserved "$out"; fi
out="$(run env MERCURY_AGENT=codex MERCURY_HOME="$WORK/legacy" "$ROOT/bin/mercury" whoami 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -qx 'record='; then
  ok W19-whoami-missing-record-empty
else no W19-whoami-missing-record-empty "$out"; fi

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
