#!/usr/bin/env bash
# 2026-11-02 — protocol_version: 1: shipped-test hermeticity (F6 ambient workflow mode, F7 live real home).
# The handoff, walker, plan-control, team-wake and first-contact tests are SHIPPED artifacts the build gate
# runs on a clean export tree. Two ambient conditions must not change their result:
#   F6 — an inherited MERCURY_WORKFLOW=1. These tests exercise the legacy log-shard pickup path and the
#        non-workflow team-notification path, which workflow mode bypasses (baton_picked_up delegates to
#        `workflow received`; poll_team_state takes its workflow branch), so an agent pane saw 24/4, 8/31,
#        49/6 and a hard failure instead of 28/0, 39/0, 55/0 and a pass.
#   F7 — a live Mercury home. The real-state immutability guard snapshots the FULL $HOME/.mercury/projects
#        tree, so a running session writing state/live/panes.log, state/<agent>-home/ or a log shard always
#        tripped it and the gate could never pass while Mercury was live. The gate now runs these tests
#        through bin/mercury-smoke.sh, which pins HOME to the fresh-install fake home.
# A third leak, same class as F6: first-contact inherited MERCURY_PROJECT_ID and refused its own fixture
# record as a relabel. Its binding scrub now covers the whole binding, not just the four path vars.
# Hermetic: every HOME this test uses is a fresh temp dir; it never reads or writes the real home.
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SELF_DIR/.." && pwd)"
HANDOFF="$SELF_DIR/mercury-handoff.test.sh"
WALKER="$SELF_DIR/mercury-walker.test.sh"
CTL="$SELF_DIR/mercury-plan-control.test.sh"
TEAMWAKE="$SELF_DIR/mercury-team-wake.test.sh"
FIRST="$SELF_DIR/mercury-first-contact.test.sh"
TRACE="$SELF_DIR/mercury-trace-parity.test.sh"
RUNNER="$ROOT/bin/mercury-smoke.sh"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }

failed_count() { sed -n 's/.*[0-9][0-9]* passed, \([0-9][0-9]*\) failed.*/\1/p' | tail -1; }
expect_zero() {  # label, captured output
  local n; n="$(printf '%s\n' "$2" | failed_count)"
  if [ -z "$n" ]; then bad "$1 (no summary line)"; return; fi
  [ "$n" = 0 ] && ok "$1" || bad "$1 (failed=$n)"
}
expect_ok() {  # label, exit code (for tests that report by exit status only)
  [ "$2" = 0 ] && ok "$1" || bad "$1 (rc=$2)"
}
expect_guard_trip() {  # label, captured output
  printf '%s\n' "$2" | grep -q 'REAL REGISTRY MUTATED' && ok "$1" || bad "$1"
}

# The walker's 1s-per-tick stable HANDOFF read dominates runtime and is irrelevant to these properties.
run_direct() {  # test_path, home, [env assignments...]
  local t="$1" home="$2"; shift 2
  env -u MERCURY_WORKFLOW -u MERCURY_PROFILE -u MERCURY_DEFAULT_PROFILE -u MERCURY_VERIFY_MODE \
      -u MERCURY_DOCTOR_MODE -u MERCURY_SOURCE_ROOT \
      HOME="$home" MERCURY_HANDOFF_STABLE_SECONDS=0 \
      MERCURY_LIVE_SRC="$ROOT/bin/mercury-live" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
      MERCURY_PLAN_BIN="$ROOT/bin/mercury-plan" MERCURY_DOCTOR_SRC="$ROOT/bin/mercury-doctor" \
      "$@" bash "$t" 2>&1
}
run_direct_rc() {  # test_path, home, [env assignments...] -> exit code, output discarded
  local t="$1" home="$2"; shift 2
  env -u MERCURY_WORKFLOW -u MERCURY_PROFILE -u MERCURY_DEFAULT_PROFILE -u MERCURY_VERIFY_MODE \
      -u MERCURY_DOCTOR_MODE -u MERCURY_SOURCE_ROOT \
      HOME="$home" MERCURY_HANDOFF_STABLE_SECONDS=0 \
      MERCURY_LIVE_SRC="$ROOT/bin/mercury-live" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
      MERCURY_PLAN_BIN="$ROOT/bin/mercury-plan" MERCURY_DOCTOR_SRC="$ROOT/bin/mercury-doctor" \
      "$@" bash "$t" >/dev/null 2>&1
}
run_gate() {  # test_path, gate_home, ambient_home
  env HOME="$3" MERCURY_HANDOFF_STABLE_SECONDS=0 \
      bash "$RUNNER" "$2" "$1" \
      MERCURY_LIVE_SRC="$ROOT/bin/mercury-live" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
      MERCURY_PLAN_BIN="$ROOT/bin/mercury-plan" MERCURY_DOCTOR_SRC="$ROOT/bin/mercury-doctor" 2>&1
}

# --- F6: ambient workflow mode must not change the result ---
q_home="$WORK/home-quiescent"; mkdir -p "$q_home/.config/mercury"; : > "$q_home/.config/mercury/projects.tsv"
expect_zero "handoff-ignores-ambient-workflow" "$(run_direct "$HANDOFF" "$q_home" MERCURY_WORKFLOW=1)"
expect_zero "walker-ignores-ambient-workflow"  "$(run_direct "$WALKER"  "$q_home" MERCURY_WORKFLOW=1)"
expect_zero "plan-control-ignores-ambient-workflow" "$(run_direct "$CTL" "$q_home" MERCURY_WORKFLOW=1)"
run_direct_rc "$TEAMWAKE" "$q_home" MERCURY_WORKFLOW=1; expect_ok "team-wake-ignores-ambient-workflow" $?
run_direct_rc "$TRACE" "$q_home" MERCURY_WORKFLOW=1; expect_ok "trace-parity-ignores-ambient-workflow" $?
# Same class, different variable: an inherited binding must not make first-contact refuse its own fixture.
run_direct_rc "$FIRST" "$q_home" MERCURY_PROJECT_ID=mercury MERCURY_SESSION=mercury-mercury MERCURY_LAUNCH_ID=l-test
expect_ok "first-contact-ignores-ambient-binding" $?

# --- F7: a live real home must not trip the guard when the gate runs the test ---
live_home="$WORK/home-live"
rec="$live_home/.mercury/projects/mercury"
mkdir -p "$rec/state/live" "$rec/log" "$live_home/.config/mercury"
printf 'protocol_version: 1\nproject_id: mercury\n' > "$rec/project.md"
: > "$live_home/.config/mercury/projects.tsv"
live_writer() {  # what a running session writes continuously: runtime state and its own log shard
  while :; do
    printf 'pane line\n' >> "$rec/state/live/panes.log"
    printf 'jaiharness: working\n' >> "$rec/log/handoff.jaiharness.md"
    sleep 0.05
  done
}
live_writer & writer=$!
# Counterfactual: run directly against the live home and the guard trips — this is the gate failure F7.
expect_guard_trip "live-home-trips-guard-without-runner" "$(run_direct "$HANDOFF" "$live_home")"
# The gate's runner pins HOME to a quiescent fake home, so the live ambient home cannot trip it.
gate_home="$WORK/home-gate"
mkdir -p "$gate_home/.config/mercury" "$gate_home/.mercury/projects/mercury"
: > "$gate_home/.config/mercury/projects.tsv"
printf 'protocol_version: 1\nproject_id: mercury\n' > "$gate_home/.mercury/projects/mercury/project.md"
expect_zero "handoff-gate-runner-pins-home"       "$(run_gate "$HANDOFF" "$gate_home" "$live_home")"
expect_zero "walker-gate-runner-pins-home"        "$(run_gate "$WALKER"  "$gate_home" "$live_home")"
expect_zero "plan-control-gate-runner-pins-home"  "$(run_gate "$CTL"     "$gate_home" "$live_home")"
kill "$writer" 2>/dev/null; wait "$writer" 2>/dev/null

# --- F7b: the guard is still load-bearing through the runner (a record mutation is caught) ---
gate_writer() { while :; do printf 'mutated\n' >> "$gate_home/.mercury/projects/mercury/project.md"; sleep 0.02; done; }
gate_writer & gw=$!
expect_guard_trip "gate-runner-guard-catches-record-mutation" "$(run_gate "$HANDOFF" "$gate_home" "$live_home")"
kill "$gw" 2>/dev/null; wait "$gw" 2>/dev/null

# --- F7c: the gate routes each guarded shipped test through that runner ---
# Assert the smoke_step invocation itself, not a file-wide count: a comment mentioning the runner must not
# be able to satisfy this check (review finding T1).
gate_step_uses_runner() {  # step_name
  awk -v step="$1" '
    index($0, "smoke_step " step " ") { inblock = 1 }
    inblock { buf = buf $0 "\n"; if ($0 ~ /\|\| return/) { print buf; exit } }
  ' "$ROOT/bin/mercury-package" | grep -q 'mercury-smoke.sh'
}
for step in mercury-handoff mercury-walker mercury-plan-control; do
  gate_step_uses_runner "$step" && ok "gate-routes-$step-through-runner" || bad "gate-routes-$step-through-runner"
done

printf '\n== mercury-test-hermeticity: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
