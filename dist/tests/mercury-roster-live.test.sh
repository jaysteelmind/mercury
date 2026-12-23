#!/usr/bin/env bash
# 2026-12-09 — protocol_version: 1: agentchange S2b — the coordinator reads WHO sits WHERE from the team roster.
# SHIPPED hermetic test. Proves: an untouched project keeps today's pair (implicit roster); with a roster of
# alpha (claude kind, left) and zeta (codex kind, right) every identity/routing path follows the roster:
# peer, kind lookups both ways, pane resolution by seat, pipe tags, presence-trigger sources, baton guards,
# team-status summary, supervised per-participant watchers; the C1 submission helpers (Claude wake,
# owned-draft cleanup, feedback dismissal, Codex generated-draft verification, Codex goal resume) act for
# the roster participant, not the literal default id; an unreadable roster keeps the last good snapshot,
# and with none no pane is ready. Temp HOME/COLLAB, tmux and mercury-team shimmed; never this host's runtime.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_AGENT MERCURY_LAUNCH_ID MERCURY_CLAUDE_PANE MERCURY_CODEX_PANE MERCURY_LEFT_PANE MERCURY_RIGHT_PANE
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
LIVE_SRC="${MERCURY_LIVE_SRC:-$ROOT/bin/mercury-live}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { pass=$((pass+1)); printf 'PASS %s\n' "$1"; }
no() { fail=$((fail+1)); printf 'FAIL %s%s\n' "$1" "${2:+ -- $(printf '%s' "$2" | tr '\n' ' ' | cut -c1-600)}"; }
has() { printf '%s\n' "$1" | grep -qx -- "$2"; }
FUNCS="$WORK/live-functions.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" \
  | sed 's/^set -euo pipefail/# neutralized for hermetic sourcing/' > "$FUNCS"

# A collab with (team) or without (plain) state/team.json, and a fake mercury-team printing $MTEST_ROSTER_FILE.
mkcollab() { mkdir -p "$WORK/$1/state" "$WORK/$1/log" "$WORK/$1/live" "$WORK/$1/bin"; [ "${2:-}" = team ] && printf '{}\n' > "$WORK/$1/state/team.json"
  cat > "$WORK/$1/bin/mercury-team" <<'SH'
#!/bin/sh
[ "$1" = roster ] || exit 2
[ -f "$MTEST_ROSTER_FILE" ] || exit 1
cat "$MTEST_ROSTER_FILE"
SH
  chmod +x "$WORK/$1/bin/mercury-team"; }
roster_json() { # LEFT_ID LEFT_KIND RIGHT_ID RIGHT_KIND REVISION
  printf '{"schema":1,"roster_revision":%s,"seats":{"left":{"participant":"%s","kind":"%s","incarnation":1},"right":{"participant":"%s","kind":"%s","incarnation":1}},"known":[],"next_incarnation":{"left":2,"right":2},"receipts":[]}\n' "$5" "$1" "$2" "$3" "$4"; }
run_live() { # COLLAB_NAME SCRIPT [ENV=VAL ...]
  local c="$WORK/$1" script="$2"; shift 2
  env -i HOME="$WORK" PATH="$PATH" LANG=C.UTF-8 LC_ALL=C.UTF-8 MERCURY_HOME="$c" MERCURY_COLLAB="$c" \
    MERCURY_LIVE_DIR="$c/live" MTEST_WORK="$c" MTEST_ROSTER_FILE="$c/roster.json" "$@" \
    "$TEST_SHELL" -c '
      set -u; source "$1" >/dev/null 2>&1
      LIVE_SELF_DIR="$MTEST_WORK/bin"
      CAPTURE="$MTEST_WORK/screen.txt"; SENDLOG="$MTEST_WORK/sends"; : > "$SENDLOG"
      tmux() { case "$1" in
        display-message) printf "0\n";;
        capture-pane) cat "$CAPTURE";;
        send-keys) printf "SEND %s\n" "$*" >> "$SENDLOG";;
        pipe-pane) printf "PIPE %s\n" "$*" >> "$SENDLOG";;
        list-panes) [ -n "${MTEST_PANES:-}" ] || return 0
          case "$*" in *pane_left*) printf "%%1\t0\t0\talpha\n%%2\t80\t0\tzeta\n";; *) printf "%%1\talpha\n%%2\tzeta\n";; esac;;
        *) :;; esac; }
      screen() { printf "%s\n" "$@" > "$CAPTURE"; }
      roster_json() { printf "{\"schema\":1,\"roster_revision\":%s,\"seats\":{\"left\":{\"participant\":\"%s\",\"kind\":\"%s\",\"incarnation\":1},\"right\":{\"participant\":\"%s\",\"kind\":\"%s\",\"incarnation\":1}}}\n" "$5" "$1" "$2" "$3" "$4"; }
      eval "$2"
    ' _ "$FUNCS" "$script" 2>&1
}

mkcollab drain
# Reload preparation runs only in this disposable supervisor. Real queue
# and reconciliation loops must reach a boundary before the supervisor wins.
out="$(run_live drain '
  set -e
  type reload_pause >/dev/null
  reload_prepare
  POLL_SECONDS=.03; BATON_RECONCILE_SECONDS=.03
  trap "kill \$(jobs -p) 2>/dev/null || true; wait; reload_cleanup" EXIT
  shutdown_active() { [ -e "$LIVE_DIR/stopping" ]; }
  participant_kind_into() { kind=codex; }
  flush_agent_queue() {
    if [ -e "$LIVE_DIR/item" ]; then
      touch "$LIVE_DIR/started"
      while [ ! -e "$LIVE_DIR/finish" ]; do sleep .02; done
      echo delivered >> "$LIVE_DIR/result"
      rm "$LIVE_DIR/item"
    fi
  }
  baton_reconcile_tick() { echo tick >> "$LIVE_DIR/ticks"; }
  sup_register queue-test "watch_agent_queue test" ""
  sup_register baton-reconcile watch_baton_reconcile ""
  HANDOFF_STABLE_SECONDS=.02
  print_handoff_summary() { :; }
  dispatch_baton() { echo "$2" >> "$LIVE_DIR/dispatched"; }
  echo "task_id: initial" > "$COLLAB/HANDOFF.md"
  sup_register handoff watch_handoff ""
  touch "$LIVE_DIR/item"
  sup_spawn 0; sup_spawn 1; sup_spawn 2
  for n in {1..100}; do [ ! -e "$LIVE_DIR/started" ] || break; sleep .02; done
  test -e "$LIVE_DIR/started"
  if reload_pause 4; then exit 1; fi
  test ! -f "$LIVE_DIR/result"
  echo busy-refused
  before=$(wc -l < "$LIVE_DIR/ticks")
  sleep .25; test "$(wc -l < "$LIVE_DIR/ticks")" -gt "$before"
  echo timeout-resumed
  touch "$LIVE_DIR/finish"
  reload_pause 50
  test "$(cat "$LIVE_DIR/result")" = delivered
  echo delivery-complete
  touch "$LIVE_DIR/item"
  echo "task_id: changed" > "$COLLAB/HANDOFF.md"
  test ! -e "$LIVE_DIR/dispatched"
  before=$(wc -l < "$LIVE_DIR/ticks")
  sleep .25; test "$(wc -l < "$LIVE_DIR/ticks")" -eq "$before"
  test -e "$LIVE_DIR/item"
  test ! -e "$LIVE_DIR/dispatched"
  echo all-paused
  # Model a new handoff watcher inheriting the same durable cursor.
  kill "${SUP_PIDS[2]}"; wait "${SUP_PIDS[2]}" || true
  reload_resume
  sup_spawn 2
  for n in {1..100}; do [ -e "$LIVE_DIR/item" ] || break; sleep .02; done
  test "$(wc -l < "$LIVE_DIR/result")" -eq 2
  echo resumed-once
  for n in {1..150}; do [ ! -s "$LIVE_DIR/dispatched" ] || break; sleep .02; done
  reload_pause 50
  test "$(cat "$LIVE_DIR/dispatched")" = "$(current_fingerprint)"
  echo handoff-once
  reload_resume
  reload_pause 50; reload_resume
  touch "$LIVE_DIR/stopping"
  if reload_pause 4; then exit 1; fi
  rm "$LIVE_DIR/stopping"
  kill "${SUP_PIDS[2]}"; wait "${SUP_PIDS[2]}" || true
  if reload_pause 4; then exit 1; fi
  echo shutdown-and-death-refused
  # A disabled restart predicate is no proof that a worker has exited.
  SUP_PREDS[2]=false
  SUP_PIDS[2]=""
  sup_register presence-trigger "sleep 10" false
  sup_spawn 3
  if reload_pause 4; then exit 1; fi
  echo unparked-refused
')"
for check in busy-refused timeout-resumed delivery-complete all-paused resumed-once handoff-once shutdown-and-death-refused unparked-refused; do
  has "$out" "$check" && ok "reload-$check" || no "reload-$check" "$out"
done

# ---- L1: implicit roster (no team.json) is today's pair ----
mkcollab plain
out="$(run_live plain '
  other_agent claude-code; other_agent codex; other_agent zeta || printf "zeta-none\n"
  participant_kind_into k claude-code && printf "kind=%s\n" "$k"
  kind_participant_into p codex && printf "codex-is=%s\n" "$p"
  roster_active_ids_into ids && printf "ids=%s\n" "$ids"')"
{ has "$out" codex && has "$out" claude-code && has "$out" zeta-none && has "$out" kind=claude && has "$out" codex-is=codex \
  && has "$out" 'ids=codex claude-code'; } && ok L1-implicit-roster-is-todays-pair || no L1-implicit-roster-is-todays-pair "$out"

# ---- L2: a roster of alpha/zeta drives identity and routing ----
mkcollab team team; roster_json alpha claude zeta codex 3 > "$WORK/team/roster.json"
out="$(run_live team '
  other_agent alpha; other_agent zeta; other_agent codex || printf "codex-retired\n"; other_agent claude-code || printf "claude-code-retired\n"
  participant_kind_into k zeta && printf "zeta-kind=%s\n" "$k"
  kind_participant_into p claude && printf "claude-is=%s\n" "$p"
  kind_participant_into p codex && printf "codex-kind-is=%s\n" "$p"
  roster_active_ids_into ids && printf "ids=%s\n" "$ids"
  roster_seat_of_into s zeta && printf "zeta-seat=%s\n" "$s"')"
{ has "$out" zeta && has "$out" alpha && has "$out" codex-retired && has "$out" claude-code-retired && has "$out" zeta-kind=codex \
  && has "$out" claude-is=alpha && has "$out" codex-kind-is=zeta && has "$out" 'ids=zeta alpha' && has "$out" zeta-seat=right; } \
  && ok L2-roster-drives-peer-and-kind-lookups || no L2-roster-drives-peer-and-kind-lookups "$out"
out="$(run_live team 'resolve_agent_pane zeta; resolve_agent_pane alpha' MERCURY_RIGHT_PANE=%9 MERCURY_LEFT_PANE=%7)"
[ "$(printf '%s\n' "$out" | tr '\n' ' ')" = "%9 %7 " ] && ok L2-pane-by-seat-env || no L2-pane-by-seat-env "$out"
out="$(run_live team 'resolve_agent_pane zeta; resolve_agent_pane alpha' MERCURY_CODEX_PANE=%8 MERCURY_CLAUDE_PANE=%6)"
[ "$(printf '%s\n' "$out" | tr '\n' ' ')" = "%8 %6 " ] && ok L2-pane-by-legacy-seat-env || no L2-pane-by-legacy-seat-env "$out"
out="$(run_live team 'resolve_agent_pane zeta; resolve_agent_pane alpha; resolve_agent_pane codex || printf "none\n"' \
  MTEST_PANES=1)"
[ "$(printf '%s\n' "$out" | tr '\n' ' ')" = "%2 %1 none " ] && ok L2-pane-by-title-and-unknown-refused || no L2-pane-by-title-and-unknown-refused "$out"
out="$(run_live team 'setup_pipes; cat "$SENDLOG"' MERCURY_RIGHT_PANE=%9 MERCURY_LEFT_PANE=%7)"
{ printf '%s\n' "$out" | grep -q 'pipe-pane -t %7 .*\[alpha\]' && printf '%s\n' "$out" | grep -q 'pipe-pane -t %9 .*\[zeta\]' \
  && ! printf '%s\n' "$out" | grep -q '\[codex\]\|\[claude-code\]'; } && ok L2-pipe-tags-follow-roster || no L2-pipe-tags-follow-roster "$out"
out="$(run_live team '
  roster_line_source_into src "12:00:01 [zeta] › hello" && printf "src=%s\n" "$src"
  roster_line_source_into src "12:00:01 [codex] › hello" || printf "codex-line-ignored\n"
  roster_is_active alpha && printf "alpha-active\n"; roster_is_active codex || printf "codex-inactive\n"')"
{ has "$out" src=zeta && has "$out" codex-line-ignored && has "$out" alpha-active && has "$out" codex-inactive; } \
  && ok L2-presence-source-and-baton-guard-follow-roster || no L2-presence-source-and-baton-guard-follow-roster "$out"
out="$(run_live team "printf '%s' '{\"revision\":4,\"phase\":\"formed\",\"lead\":\"zeta\",\"reviewer\":\"alpha\",\"work_mode\":\"dual\",\"active_agent\":\"unassigned\",\"mode_revision\":0}' | team_status_summary; echo
  printf '%s' '{\"revision\":4,\"phase\":\"formed\",\"lead\":\"codex\",\"reviewer\":\"alpha\"}' | team_status_summary; echo")"
{ has "$out" '4 formed zeta alpha dual unassigned 0' && has "$out" '4 formed - - dual unassigned 0'; } \
  && ok L2-team-summary-roles-from-roster || no L2-team-summary-roles-from-roster "$out"
out="$(run_live team 'sup_register() { printf "REG %s %s\n" "$1" "$2"; }; register_participant_watchers')"
{ has "$out" 'REG log-zeta watch_log_shard zeta' && has "$out" 'REG queue-alpha watch_agent_queue alpha' \
  && ! printf '%s\n' "$out" | grep -q 'codex\|claude-code'; } && ok L2-watchers-per-roster-participant || no L2-watchers-per-roster-participant "$out"

# ---- L3: refresh, keep-last-good, fail closed without a snapshot ----
mkcollab team3 team; roster_json alpha claude zeta codex 3 > "$WORK/team3/roster.json"
out="$(run_live team3 '
  roster_refresh; other_agent alpha
  printf "%s" "$(cat "$MTEST_ROSTER_FILE")" | sed "s/\"zeta\"/\"eta\"/; s/\"roster_revision\":3/\"roster_revision\":4/" > "$MTEST_ROSTER_FILE.new"; mv "$MTEST_ROSTER_FILE.new" "$MTEST_ROSTER_FILE"
  roster_refresh; other_agent alpha
  rm -f "$MTEST_ROSTER_FILE"; roster_refresh; other_agent alpha || printf "withdrawn\n"

  roster_json alpha claude zeta codex 5 > "$MTEST_ROSTER_FILE"; roster_refresh; other_agent alpha
  [ -f "$LIVE_DIR/roster.last-good" ] && printf "diagnostic-kept\n"')"
[ "$(printf '%s\n' "$out" | tr '\n' ' ')" = "zeta eta withdrawn zeta diagnostic-kept " ] \
  && ok L3-refresh-failure-withdraws-and-recovers || no L3-refresh-failure-withdraws-and-recovers "$out"
mkcollab broken team
out="$(run_live broken 'other_agent claude-code || printf "no-peer\n"; screen "❯"; pane_ready_for_auto_input fixture claude-code; printf "rc=%s reason=%s\n" "$?" "$PANE_READY_REASON"')"
{ has "$out" no-peer && printf '%s\n' "$out" | grep -q '^rc=1 '; } && ok L3-unreadable-roster-without-snapshot-fails-closed \
  || no L3-unreadable-roster-without-snapshot-fails-closed "$out"

# ---- L4: C1 — submission helpers act for the roster participant (Codex s1 probes) ----
C1='
  # UI/routing unit uses inert endpoint; real admission is covered by agent-change input integration.
  live_delivery_check() { return 0; }
  live_input_key() { local pane="$2"; shift 3; local action="$1"; shift; if [ "$action" = text ]; then tmux send-keys -t "$pane" -l "$1"; else tmux send-keys -t "$pane" "$@"; fi; }
  sleep() { :; }; record_submission_time() { :; }; remember_claude_wake() { :; }; forget_claude_wake() { :; }
  workflow_enabled() { return 1; }; team_delivery_gate() { return 0; }; shutdown_active() { return 1; }
  workflow_delivery_gate() { printf "GATE %s\n" "$3"; return 0; }
  codex_submit_retry_count() { printf 0; }; codex_submit_settle_seconds() { printf "SETTLE\n" >> "$SENDLOG"; printf 0; }
  dispatch_log() { printf "LOG %s\n" "$*"; }'
out="$(run_live team "$C1"'
  CURRENT=idle
  tmux() { case "$1" in display-message) printf "0\n";; capture-pane)
      case "$CURRENT" in idle) printf "❯ \n──────────\n";; draft) printf "❯ Mercury wake: read /fixture/inbox.md\n──────────\n";; *) printf "Working\n";; esac;;
    send-keys) case "$*" in *" -l "*) CURRENT=draft;; *" C-m") CURRENT=submitted;; esac;; esac; }
  submit_claude_wake alpha fixture-pane "Mercury wake: read /fixture/inbox.md" fixture-cap default - fixture-token
  printf "submit-rc=%s\n" "$?"')"
{ has "$out" submit-rc=0 && has "$out" 'GATE alpha'; } && ok L4-claude-wake-for-renamed-participant || no L4-claude-wake-for-renamed-participant "$out"
out="$(run_live team "$C1"'
  screen "› Mercury wake: read /fixture/inbox.md"
  ensure_codex_generated_prompt_submitted zeta fixture-pane fixture-token; printf "verify-rc=%s\n" "$?"; cat "$SENDLOG"')"
{ has "$out" verify-rc=1 && printf '%s\n' "$out" | grep -q 'SEND send-keys -t fixture-pane C-u'; } \
  && ok L4-codex-draft-verification-for-renamed-participant || no L4-codex-draft-verification-for-renamed-participant "$out"
out="$(run_live team "$C1"'
  CURRENT=draft
  tmux() { case "$1" in display-message) printf "0\n";; capture-pane)
      case "$CURRENT" in draft) printf "❯ Mercury wake: read /fixture/inbox.md\n──────────\n";; *) printf "❯ \n──────────\n";; esac;;
    send-keys) printf "SEND %s\n" "$*" >> "$SENDLOG"; case "$*" in *C-u*) CURRENT=idle;; esac;; esac; }
  owned_claude_wake() { printf "Mercury wake: read /fixture/inbox.md"; }
  cleanup_claude_wake_locked alpha fixture-pane fixture-token; cat "$SENDLOG"')"
{ printf '%s\n' "$out" | grep -q 'C-e C-u' && has "$out" 'LOG wake-draft-cleared agent=alpha reason=owned-unsent-input'; } \
  && ok L4-owned-draft-cleanup-for-renamed-participant || no L4-owned-draft-cleanup-for-renamed-participant "$out"
out="$(run_live team "$C1"'
  screen "❯ " "──────────" "Bug report drafted: fixture" "1 to review · 2 to send · 0 to dismiss"
  tmux() { case "$1" in display-message) printf "0\n";; capture-pane) cat "$CAPTURE";;
    send-keys) printf "SEND %s\n" "$*" >> "$SENDLOG"; printf "❯ \n──────────\n" > "$CAPTURE";; esac; }
  dismiss_claude_feedback alpha fixture-pane "" fixture-token; printf "dismiss-rc=%s\n" "$?"')"
{ has "$out" dismiss-rc=0 && has "$out" 'LOG feedback-dismissed agent=alpha reason=authorized-delivery'; } \
  && ok L4-feedback-dismissal-for-renamed-participant || no L4-feedback-dismissal-for-renamed-participant "$out"
out="$(run_live team "$C1"'
  codex_resume_blocked_goal_enabled() { return 0; }; pane_codex_goal_blocked_resume_ready() { return 0; }
  reserve_codex_goal_resume() { return 0; }; ensure_codex_goal_resume_submitted() { return 0; }
  submit_text_to_agent() { printf "SUBMIT-AS %s %s\n" "$1" "$3" >> "$SENDLOG"; }
  maybe_resume_codex_goal zeta fixture-pane fixture-token >/dev/null; cat "$SENDLOG"')"
has "$out" 'SUBMIT-AS zeta /goal resume' && ok L4-goal-resume-submits-as-roster-participant || no L4-goal-resume-submits-as-roster-participant "$out"

# ---- L5: no hard-coded participant allow-list or pair loop is left in coordinator routing ----
left="$(grep -nE 'claude-code\|codex\)|codex\|claude-code\)|for agent in (codex claude-code|claude-code codex)|"\[(codex|claude-code)\]"|\[codex\] \\\$line|\[claude-code\] \\\$line|qw\(codex claude-code\)|pane_ready_for_auto_input "\$pane" claude-code|generated_prompt_draft "\$pane" codex|submit_text_to_agent codex ' "$FUNCS" | grep -v '^[0-9]*:[[:space:]]*#')"
[ -z "$left" ] && ok L5-no-hard-coded-pair-in-routing || no L5-no-hard-coded-pair-in-routing "$left"

printf '\nroster-live: %s passed, %s failed\n' "$pass" "$fail"
# R1 (codex s2b review): the same contract through the REAL roster reader in a disposable home.
python3 "$ROOT/tests/fixtures/roster-live-real.py" "$ROOT" || fail=$((fail+1))
[ "$fail" -eq 0 ]
[ "$fail" -eq 0 ] || exit 1
python3 "$ROOT/tests/fixtures/live-reload.py" "$ROOT"
