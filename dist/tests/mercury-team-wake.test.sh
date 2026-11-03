#!/usr/bin/env bash
# 2026-09-21 — protocol_version: 1
set -euo pipefail

# Ambient workflow mode must not change this test: workflow mode rewrites the pickup and team-notification
# paths these tests exercise (baton_picked_up delegates to `workflow received`; poll_team_state takes its
# workflow branch), so an agent pane running the suite saw different results.
unset MERCURY_WORKFLOW
# 2026-09-22 — protocol_version: 1: negated greps never trip set -e; assert absence explicitly.
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
export HOME="$WORK/home" MERCURY_HOME="$WORK/home/.mercury" MERCURY_COLLAB="$WORK/home/.mercury/projects/test"
export MERCURY_LIVE_DIR="$MERCURY_COLLAB/state/live" MERCURY_PROJECT_ID=test MERCURY_TELEMETRY_DISABLE=1 MERCURY_FORENSICS=0
mkdir -p "$MERCURY_COLLAB/state/live" "$WORK/bin"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$ROOT/bin/mercury-live" > "$WORK/functions"
source "$WORK/functions"
LIVE_SELF_DIR="$WORK/bin"
printf '#!/usr/bin/env bash\ncat "$HOME/status.json"\n' > "$LIVE_SELF_DIR/mercury-team"
chmod +x "$LIVE_SELF_DIR/mercury-team"
printf 'PRIVATE sealed solution\n' > "$COLLAB/state/team.json"
deliver_or_queue_prompt() { printf '%s\n' "$*" >> "$HOME/sent"; }
printf '{"revision":1,"phase":"submissions"}\n' > "$HOME/status.json"
declare -F poll_team_state >/dev/null || { echo 'FAIL missing team wake polling'; exit 1; }
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
if grep -q PRIVATE "$HOME/sent"; then echo "FAIL unexpected match: grep -q PRIVATE \"\$HOME/sent\""; exit 1; fi
grep -q 'mercury team status' "$HOME/sent"
grep -q 'handoff$' "$HOME/sent"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
printf '{"revision":2,"phase":"scoring"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
grep -q 'expected phase=scoring revision=2' "$HOME/sent"
printf 'invalid\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
AUTO_HANDOFF=0
printf '{"revision":3,"phase":"formed"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
AUTO_HANDOFF=1
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 6
# 2026-09-22 — protocol_version: 1: role changes tell each agent its own new role.
: > "$HOME/sent"
printf '{"revision":4,"phase":"formed","lead":"claude-code","reviewer":"jaiharness"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
grep '^jaiharness ' "$HOME/sent" | grep -q 'you (jaiharness) are now the REVIEWER'
grep '^claude-code ' "$HOME/sent" | grep -q 'you (claude-code) are now the LEAD'
grep -q 'lead=claude-code reviewer=jaiharness' "$HOME/sent"
# Formation may come from agreeing competition ballots, not the Operator: never claim provenance.
if grep -qi 'operator made' "$HOME/sent"; then echo "FAIL unexpected match: grep -qi 'operator made' \"\$HOME/sent\""; exit 1; fi
if grep -q 'Competition authorizes' "$HOME/sent"; then echo "FAIL unexpected match: grep -q 'Competition authorizes' \"\$HOME/sent\""; exit 1; fi
grep -q 'mercury team status' "$HOME/sent"
grep -q 'handoff$' "$HOME/sent"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
printf '{"revision":5,"phase":"formed","lead":"jaiharness","reviewer":"claude-code"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
grep '^jaiharness ' "$HOME/sent" | tail -n 1 | grep -q 'now the LEAD'
printf '{"revision":6,"phase":"unassigned","lead":"unassigned","reviewer":"unassigned"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 6
tail -n 2 "$HOME/sent" | grep -c 'roles are now unassigned' | grep -qx 2
if grep -qi 'operator made' "$HOME/sent"; then echo "FAIL unexpected match: grep -qi 'operator made' \"\$HOME/sent\""; exit 1; fi
: > "$HOME/sent"; rm -f "$LIVE_DIR"/last-team-*
printf '{"revision":0,"phase":"unassigned","lead":"unassigned","reviewer":"unassigned"}\n' > "$HOME/status.json"
poll_team_state
test ! -s "$HOME/sent"
printf '{"revision":7,"phase":"formed","lead":"jaiharness","reviewer":"jaiharness"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
if grep -q 'are now the' "$HOME/sent"; then echo "FAIL unexpected match: grep -q 'are now the' \"\$HOME/sent\""; exit 1; fi
grep -q 'expected phase=formed revision=7' "$HOME/sent"
echo 'PASS phase changes wake both agents once without blind content; malformed state ignored; disable respected'
echo 'PASS role changes give each agent its own role once; cleared roles wake both; initial state stays silent; invalid roles get the generic prompt'
# 2026-09-23 — protocol_version: 1: single mode has explicit, revision-checked notifications.
: > "$HOME/sent"
AUTO_HANDOFF=0
printf '{"revision":8,"phase":"formed","lead":"jaiharness","reviewer":"claude-code","work_mode":"single","active_agent":"claude-code","mode_revision":8}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
grep '^jaiharness ' "$HOME/sent" | grep -q 'STAND DOWN'
grep -q 'assignment$' "$HOME/sent"
grep '^claude-code ' "$HOME/sent" | grep -q 'work independently'
grep '^claude-code ' "$HOME/sent" | grep -q 'without peer review'
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
printf '{"revision":9,"phase":"formed","lead":"jaiharness","reviewer":"claude-code","work_mode":"dual","active_agent":"unassigned","mode_revision":9}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
tail -n 2 "$HOME/sent" | grep -q 'Dual-agent mode'
# Real delivery gate rejects automatic work to either agent in solo, before pane/inbox writes.
printf '{"revision":10,"phase":"formed","lead":"jaiharness","reviewer":"claude-code","work_mode":"single","active_agent":"claude-code","mode_revision":10}\n' > "$HOME/status.json"
for a in jaiharness claude-code; do
 if send_prompt_to_agent "$a" 'OLD WORK' 'test' old - handoff; then echo 'FAIL solo dispatched work'; exit 1; else test "$?" -eq 5; fi
 if send_prompt_to_agent "$a" 'STALE MODE' 'test' team:9:formed - handoff; then echo 'FAIL stale mode dispatched'; exit 1; else test "$?" -eq 5; fi
done
# Priority notices replace stale team notices and get ahead of old ordinary work.
queue_prompt jaiharness 'old ordinary work' - old handoff
queue_prompt jaiharness 'old mode' - team:9:formed handoff
queue_prompt jaiharness 'current mode' - team:10:formed handoff
head -n 1 "$(queue_file jaiharness)" | grep -q 'current mode'
test "$(wc -l < "$(queue_file jaiharness)")" -eq 2
if grep -q 'old mode' "$(queue_file jaiharness)"; then echo 'FAIL obsolete mode retained'; exit 1; fi
resolve_agent_pane() { printf '%%1\n'; }
pane_looks_busy() { return 0; }
maybe_resume_jaiharness_goal() { echo resumed > "$HOME/resumed"; }
if send_prompt_to_agent jaiharness 'stand down' 'test' team:10:formed - assignment; then echo 'FAIL busy notice delivered'; exit 1; else test "$?" -eq 2; fi
test ! -e "$HOME/resumed"
# Obsolete queued notices are dropped at use time, never sent after a newer switch.
printf '{"revision":11,"phase":"formed","work_mode":"single","active_agent":"jaiharness","mode_revision":11}\n' > "$HOME/status.json"
flush_agent_queue jaiharness
if grep -q 'current mode' "$(queue_file jaiharness)"; then echo 'FAIL stale notice not dropped'; exit 1; fi
flush_agent_queue jaiharness
test ! -s "$(queue_file jaiharness)"
printf 'invalid\n' > "$HOME/status.json"
if send_prompt_to_agent jaiharness 'bad state' 'test' old - handoff; then exit 1; else test "$?" -eq 2; fi
printf '{"revision":11,"phase":"formed","work_mode":"single","active_agent":"jaiharness","mode_revision":11}\n' > "$HOME/status.json"
shutdown_active() { return 1; }
acquire_plan_lock() { echo touched >> "$HOME/plan-touched"; return 1; }
# The walker must park before it allocates/advances any plan state.
mkdir -p "$COLLAB/plans"
printf 'quick\n' > "$COLLAB/state/active-plan"
AUTO_HANDOFF=1
plan_autonomy_on() { return 0; }
active_plan_status() { printf "active\n"; }
phase_walker_tick
 test ! -e "$HOME/plan-touched"
echo 'PASS single/dual notifications, stand-down delivery gate, stale notices and parked walker'
# Solo does not repeatedly arm or redispatch a review baton behind the delivery gate.
printf 'protocol_version: 1\ntask_id: solo\nfrom: operator\nto: jaiharness\nstatus: ready\n' > "$COLLAB/HANDOFF.md"
read_stable_handoff_snapshot() { echo touched > "$HOME/read-baton"; return 1; }
dispatch_baton "$COLLAB/HANDOFF.md" 'solo|operator|jaiharness|ready|now|hash'
baton_reconcile_tick
test ! -e "$HOME/read-baton"
printf '{"revision":12,"phase":"formed","work_mode":"dual","active_agent":"unassigned","mode_revision":12}\n' > "$HOME/status.json"
team_delivery_gate old handoff
echo 'PASS dual delivery resumes and solo leaves baton reconciliation parked'
python3 "$ROOT/tests/fixtures/assignment-wake.py" "$ROOT"

