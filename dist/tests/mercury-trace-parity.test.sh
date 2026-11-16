#!/usr/bin/env bash
# Symi-authored S0 oracle: freeze normalized coordination behavior before S1 moves runtime constants.
# protocol_version: 1; date: 2026-08-27T21:54:00-0500
set -uo pipefail

# Ambient workflow mode must not change this test: it compares normalized coordinator behavior against a
# frozen oracle, and workflow mode rewrites the pickup and team-notification paths (baton_picked_up
# delegates to `workflow received`; poll_team_state takes its workflow branch), so the trace drifts.
unset MERCURY_WORKFLOW

SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
LIVE_SRC="${MERCURY_LIVE_SRC:-$SELF_DIR/../bin/mercury-live}"
FIXTURE="${MERCURY_TRACE_FIXTURE:-$SELF_DIR/fixtures/mercury-trace-parity.expected}"
[ -f "$LIVE_SRC" ] || { printf 'FAIL missing mercury-live: %s\n' "$LIVE_SRC"; exit 2; }

ROOT="$(mktemp -d)"; trap 'rm -rf "$ROOT"' EXIT INT TERM
export HOME="$ROOT/home" MERCURY_HOME="$ROOT/collab" MERCURY_COLLAB="$ROOT/collab"
export MERCURY_LIVE_DIR="$ROOT/live" LIVE_DIR="$ROOT/live"
export HANDOFF_STABLE_SECONDS=0 HANDOFF_STABLE_TRIES=1 PLAN_LOCK_WAIT_SECONDS=0
mkdir -p "$HOME" "$MERCURY_COLLAB/log" "$MERCURY_COLLAB/plans" "$MERCURY_COLLAB/state/plans" "$LIVE_DIR"
: > "$MERCURY_COLLAB/log/handoff.claude-code.md"; : > "$MERCURY_COLLAB/log/handoff.symi.md"

FUNCS="$ROOT/functions.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" \
  | sed 's/^set -euo pipefail/# neutralized for hermetic sourcing/' > "$FUNCS"
# shellcheck disable=SC1090
source "$FUNCS"
m_emit() { :; }
log_shard() { printf '%s/log/handoff.%s.md\n' "$COLLAB" "$1"; }

TRACE="$ROOT/trace"
section() { printf '@@ %s\n' "$1" >> "$TRACE"; }
norm_file() {
  [ -f "$1" ] || return 0
  sed -E \
    -e "s#${MERCURY_COLLAB//\#/\\#}#<COLLAB>#g" \
    -e "s#${LIVE_DIR//\#/\\#}#<LIVE>#g" \
    -e "s#${HOME//\#/\\#}#<HOME>#g" \
    -e 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:+-]+[[:space:]]+/TIME /' \
    -e 's/updated: .*/updated: TIME/' \
    -e 's/\|[0-9]+:([0-9]+)(\s|$)/|N:\1\2/g' \
    -e 's/[0-9]{10,}/N/g' "$1" >> "$TRACE"
}

# Idle and active reconcile traces.
section reconcile-idle
AUTO_HANDOFF=1; rm -f "$COLLAB/HANDOFF.md" "$LIVE_DIR/dispatch.log" "$(baton_ledger_file)"
baton_reconcile_tick
[ ! -e "$(baton_ledger_file)" ] && printf 'ledger=absent\n' >> "$TRACE"
[ ! -s "$LIVE_DIR/dispatch.log" ] && printf 'dispatch=empty\n' >> "$TRACE"
cat > "$COLLAB/HANDOFF.md" <<'EOF'
task_id: trace-task
from: claude-code
to: symi
status: needs-validation
updated: 2026-01-01T00:00:00Z
EOF
section reconcile-active
baton_reconcile_tick
norm_file "$LIVE_DIR/dispatch.log"
sed -E -e 's/\|[0-9]+:([0-9]+)(\s|$)/|N:\1\2/g' -e 's/[0-9]{10,}/N/g' "$(baton_ledger_file)" >> "$TRACE"

# Queue append, flush, cap, and gate/timeout vocabulary.
section queue-append
queue_prompt symi 'queued body' - trace-cap handoff
sed $'s/\t/|/g' "$(queue_file symi)" >> "$TRACE"
send_prompt_to_agent() { LAST_INBOX_FILE=""; return 0; }
flush_agent_queue symi >/dev/null
[ ! -s "$(queue_file symi)" ] && printf 'queue=flushed\n' >> "$TRACE"
section cap-gate-timeout
dispatch_log 'cap-suppressed agent=symi label=trace transport=handoff'
dispatch_log 'gate-blocked agent=symi queued=1 for=30s reason=trace'
mkdir -p "$(plan_lock_dir traceplan)"
PLAN_LOCK_WAIT_SECONDS=0 acquire_plan_lock traceplan || true
tail -n 3 "$LIVE_DIR/dispatch.log" | while IFS= read -r line; do printf '%s\n' "${line#*$'\t'}"; done >> "$TRACE"

# One-phase walker: happy handoff to validation, revision, then successful artifact-gated completion.
cat > "$COLLAB/plans/traceplan.md" <<'EOF'
plan_id: traceplan
title: Trace Plan
autonomy: on
## Phase 1
phase_id: 1
title: Trace Phase
implementer: claude-code
validator: symi
acceptance: trace acceptance
max_revision_rounds: 2
validation_artifact: reviews/trace.md
EOF
printf 'traceplan\n' > "$COLLAB/state/active-plan"
rm -rf "$(plan_lock_dir traceplan)"; rm -f "$COLLAB/HANDOFF.md" "$LIVE_DIR/dispatch.log"
section walker-bootstrap
phase_walker_tick; phase_walker_tick
norm_file "$COLLAB/HANDOFF.md"
cat > "$COLLAB/HANDOFF.md" <<'EOF'
plan_id: traceplan
phase_id: 1
phase_generation: 1
from: claude-code
to: coordinator
status: needs-validation
updated: fixed
EOF
printf 'picked traceplan:1:1\n' >> "$COLLAB/log/handoff.claude-code.md"
phase_walker_tick
cat > "$COLLAB/HANDOFF.md" <<'EOF'
plan_id: traceplan
phase_id: 1
phase_generation: 2
from: symi
to: coordinator
status: needs-revision
updated: fixed
EOF
printf 'picked traceplan:1:2\n' >> "$COLLAB/log/handoff.symi.md"
section walker-revision
phase_walker_tick
norm_file "$COLLAB/HANDOFF.md"
cat > "$COLLAB/HANDOFF.md" <<'EOF'
plan_id: traceplan
phase_id: 1
phase_generation: 3
from: claude-code
to: coordinator
status: needs-validation
updated: fixed
EOF
printf 'picked traceplan:1:3\n' >> "$COLLAB/log/handoff.claude-code.md"
phase_walker_tick
cat > "$COLLAB/HANDOFF.md" <<'EOF'
plan_id: traceplan
phase_id: 1
phase_generation: 4
from: symi
to: coordinator
status: done
updated: fixed
EOF
printf 'picked traceplan:1:4\n' >> "$COLLAB/log/handoff.symi.md"
mkdir -p "$COLLAB/reviews"; : > "$COLLAB/reviews/trace.md"
phase_walker_tick
section walker-events
norm_file "$COLLAB/state/plans/traceplan.events.log"
printf '@@ walker-final\nstatus=%s\n' "$(active_plan_status traceplan)" >> "$TRACE"

if [ "${MERCURY_TRACE_RECORD:-0}" = 1 ]; then
  cat "$TRACE"
  exit 0
fi
[ -f "$FIXTURE" ] || { printf 'FAIL missing fixture: %s\n' "$FIXTURE"; exit 1; }
if cmp -s "$FIXTURE" "$TRACE"; then
  printf 'PASS trace-parity normalized coordinator behavior matches frozen S0 oracle\n'
  exit 0
fi
printf 'FAIL trace-parity drift\n'
diff -u "$FIXTURE" "$TRACE" || true
exit 1
