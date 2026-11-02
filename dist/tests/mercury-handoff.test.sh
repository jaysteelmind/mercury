#!/usr/bin/env bash
# SHIPPED generic hermetic test of the closed-loop baton machinery (20260703-mercury-handoff-review).
# Runs from the frozen/exported tree during GENERIC_SMOKE, so every install proves the handoff machinery
# on a clean tree — with no live-workspace or real-state assumptions. Fully self-pinning: HOME + MERCURY_HOME +
# MERCURY_COLLAB point at fresh temp dirs BEFORE sourcing, so it can never touch real state (the harness
# real-state-clobber lesson, applied to a shipped artifact).
set -uo pipefail

# Resolve bin/mercury-live relative to THIS test (tests/ and bin/ are siblings in source AND the export).
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
LIVE_SRC="${MERCURY_LIVE_SRC:-$SELF_DIR/../bin/mercury-live}"
[ -f "$LIVE_SRC" ] || { printf 'FAIL cannot find mercury-live at %s\n' "$LIVE_SRC"; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }

# Snapshot anything the real user might have, to prove immutability even if a bug leaks the pin.
REAL_GUARD="$HOME/.config/mercury/projects.tsv"; REAL_TREE="$HOME/.mercury/projects"   # S3b: records tree too
real_state() { # legacy registry + the FULL owned record tree: every path (dirs, files, links), file modes/sizes and contents; absence explicit
  if [ -f "$REAL_GUARD" ]; then cksum "$REAL_GUARD" 2>/dev/null | awk '{print $1":"$2}'; else printf 'registry-absent\n'; fi
  if [ -d "$REAL_TREE" ]; then
    (cd "$REAL_TREE" && find . -print0 2>/dev/null | LC_ALL=C sort -z | tr '\0' '\n'
     find . -type f -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 cksum 2>/dev/null | awk '{print $1":"$2":"$3}'
     find . -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 ls -ld 2>/dev/null | awk '{print $1" "$5" "$NF}')
  else printf 'tree-absent\n'; fi
}
REAL_BEFORE="$(real_state)"

TMP_COLLAB="$(mktemp -d)"; TMP_LIVE="$(mktemp -d)"; TMP_HOME="$TMP_COLLAB/home"
mkdir -p "$TMP_HOME/.config/mercury" "$TMP_COLLAB/log"
: > "$TMP_HOME/.config/mercury/projects.tsv"   # empty registry = fresh install
export HOME="$TMP_HOME"
export MERCURY_HOME="$TMP_COLLAB" MERCURY_COLLAB="$TMP_COLLAB"
export MERCURY_LIVE_DIR="$TMP_LIVE" LIVE_DIR="$TMP_LIVE"
export MERCURY_PROJECTS_FILE="$TMP_HOME/.config/mercury/projects.tsv"
# Ambient workflow mode must not change this test: it exercises the legacy log-shard pickup path, which
# workflow mode bypasses (baton_picked_up delegates to `workflow received`).
unset MERCURY_WORKFLOW

FUNCS="$TMP_LIVE/funcs.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" \
  | sed 's/^set -euo pipefail/# neutralized for hermetic sourcing/' > "$FUNCS"
# shellcheck disable=SC1090
source "$FUNCS"
[ "$COLLAB" = "$TMP_COLLAB" ] && ok "env pinned to temp ($COLLAB)" || bad "COLLAB leaked to $COLLAB"
# override log_shard to the temp tree (production points into $COLLAB/log anyway).
log_shard() { printf '%s/log/handoff.%s.md\n' "$COLLAB" "$1"; }

# --- closed-loop machinery ---
# Realistic task ids (long date-slugs, as in production) — pickup proof is a substring match, so the
# test uses ids that cannot spuriously collide, documenting the real usage contract.
TID="20260703-alpha-plan"
printf 'old\n' > "$(log_shard jaiharness)"; base=$(line_count "$(log_shard jaiharness)")
baton_picked_up "$TID|c|jaiharness|needs-validation|t|h" jaiharness "$base" && bad "pickup-false-positive" || ok "pickup-none-before-line"
printf 'jaiharness: PRESENCE working on %s now\n' "$TID" >> "$(log_shard jaiharness)"
baton_picked_up "$TID|c|jaiharness|needs-validation|t|h" jaiharness "$base" && ok "pickup-after-baseline" || bad "pickup-after-baseline"
: > "$(log_shard jaiharness)"; printf 'a\n' > "$(log_shard jaiharness)"; printf 'jaiharness: touched 20260703-beta-plan\n' >> "$(log_shard jaiharness)"
baton_picked_up "$TID|c|jaiharness|needs-validation|t|h" jaiharness 1 && bad "other-task-pickup" || ok "other-task-not-pickup"

write_baton_ledger "fpA|c|jaiharness|ready|t|h" jaiharness 2 123 5 sent; read_baton_ledger
{ [ "$L_FP" = "fpA|c|jaiharness|ready|t|h" ] && [ "$L_ATTEMPTS" = 2 ] && [ "$L_STATE" = sent ]; } && ok "ledger-roundtrip" || bad "ledger-roundtrip"
clear_baton_ledger; read_baton_ledger && bad "clear-ledger" || ok "clear-ledger"

dispatch_log "shipped-test-marker"; grep -q "shipped-test-marker" "$LIVE_DIR/dispatch.log" && ok "dispatch-log-durable" || bad "dispatch-log-durable"

c=1; for st in ready needs-validation needs-revision; do is_actionable_status "$st" || c=0; done
for st in done in-progress blocked ""; do is_actionable_status "$st" && c=0; done
[ $c -eq 1 ] && ok "actionable-status-contract" || bad "actionable-status-contract"

prev=0; mono=1; bnd=1
for att in 0 1 2 3 4 5 6; do s=$att; [ $s -gt 4 ] && s=4; bo=$((45*(1<<s))); [ $bo -gt 600 ] && bo=600; [ $bo -lt $prev ] && mono=0; [ $bo -gt 600 ] && bnd=0; prev=$bo; done
{ [ $mono -eq 1 ] && [ $bnd -eq 1 ] && [ $prev -eq 600 ]; } && ok "backoff-bounded-monotonic" || bad "backoff"

# stale-lock-no-hang
QUEUE_LOCK_STALE_SECONDS=1; mkdir -p "$(queue_lock_dir jaiharness)"; touch -t 202001010000 "$(queue_lock_dir jaiharness)" 2>/dev/null || true
t0=$(date +%s); ( queue_prompt jaiharness "x" "-" "" default ); t1=$(date +%s)
[ $((t1-t0)) -le 8 ] && ok "stale-lock-no-hang" || bad "stale-lock HUNG $((t1-t0))s"

# FRESH-INSTALL IDLE PROOF (LOAD-BEARING, jaiharness F2): actually RUN a reconcile tick with no HANDOFF, no
# plan, empty registry, empty ledger, and assert it dispatched NOTHING. This exercises the real
# reconciler code path, so a future bug that dispatches on empty state fails HERE.
clear_baton_ledger
rm -f "$COLLAB/HANDOFF.md" "$LIVE_DIR/dispatch.log"
: > "$COLLAB/log/handoff.claude-code.md"; : > "$COLLAB/log/handoff.jaiharness.md"
AUTO_HANDOFF=1 baton_reconcile_tick
{ [ ! -f "$LIVE_DIR/dispatch.log" ] || [ ! -s "$LIVE_DIR/dispatch.log" ]; } && ok "idle-tick-no-dispatch" || { printf 'DISPATCH ON EMPTY: %s\n' "$(cat "$LIVE_DIR/dispatch.log")"; bad "idle-tick-dispatched"; }
[ ! -f "$(baton_ledger_file)" ] && ok "idle-tick-no-ledger" || bad "idle-tick-wrote-ledger"

# POSITIVE control: with an ACTIONABLE HANDOFF present, a tick MUST arm the ledger (proves the tick is
# live, so idle-tick-no-dispatch above is a real negative, not a dead call).
cat > "$COLLAB/HANDOFF.md" <<HDF
## Current baton
task_id: 20260703-idleproof
from: claude-code
to: jaiharness
status: needs-validation
updated: 2026-07-03T00:00:00Z
HDF
AUTO_HANDOFF=1 baton_reconcile_tick
[ -f "$(baton_ledger_file)" ] && ok "active-tick-arms-ledger" || bad "active-tick-did-not-arm"
grep -q "reconcile-armed" "$LIVE_DIR/dispatch.log" && ok "active-tick-logged" || bad "active-tick-not-logged"
rm -f "$COLLAB/HANDOFF.md"; clear_baton_ledger

# --- presence-trigger hygiene (20260714-presence-trigger-fixes) ---
# Vectors modeled byte-for-byte on real pane-mirror captures: a genuine submission echoes the prompt
# text in palette colors (SGR 38;5;231) and never contains SGR-dim; placeholder hints, ghost previews,
# and transcript-history glyph decorations are all SGR-dim (ESC[2m).
E=$'\033'
RAW_REAL="13:43:18 [claude-code] ${E}[48;5;237m${E}[38;5;239m❯ ${E}[38;5;231mi want to check something carefully${E}[39m"
RAW_HINT="19:25:20 [claude-code] ❯ ${E}[2mTry \"edit <filepath> to...\"${E}[22m"
RAW_GHOST="20:03:45 [claude-code] ❯ ${E}[2mi${E}[5Gtested${E}[12Git${E}[22m"
RAW_HIST="13:53:58 [jaiharness] ${E}[39;49m${E}[K${E}[1m${E}[2m› ${E}[22m${E}[22mrun the suites again please"
RAW_JAIHARNESS="13:40:00 [jaiharness] › fix the walker bug please"
t_strip() { printf '%s\n' "$1" | strip_ansi; }
is_presence_trigger_line claude-code "$(t_strip "$RAW_REAL")" "$RAW_REAL" && ok "trigger-real-submission" || bad "trigger-real-submission-rejected"
is_presence_trigger_line claude-code "$(t_strip "$RAW_HINT")" "$RAW_HINT" && bad "trigger-dim-hint-accepted" || ok "trigger-dim-hint-rejected"
is_presence_trigger_line claude-code "$(t_strip "$RAW_GHOST")" "$RAW_GHOST" && bad "trigger-dim-ghost-accepted" || ok "trigger-dim-ghost-rejected"
is_presence_trigger_line jaiharness "$(t_strip "$RAW_HIST")" "$RAW_HIST" && bad "trigger-history-redraw-accepted" || ok "trigger-history-redraw-rejected"
# The jaiharness CLI echoes no prompt glyph; its Operator prompts reach presence only through agent markers.
is_presence_trigger_line jaiharness "$(t_strip "$RAW_JAIHARNESS")" "$RAW_JAIHARNESS" && bad "trigger-jaiharness-transcript-accepted" || ok "trigger-jaiharness-transcript-ignored"
is_mercury_generated_input "You are jaiharness in the Mercury collaboration. Read /tmp/x/STARTUP.md in full and follow it before doing anything else." \
  && ok "launch-prompt-is-generated-input" || bad "launch-prompt-not-generated-input"

# Startup resume clamp: panes.log is cumulative across sessions while the saved offset dies with the
# previous watcher; a stale saved offset must only move the start FORWARD (pre-startup backlog is dead).
RS="$TMP_LIVE/resume.state"
rm -f "$RS";           [ "$(presence_watch_resume_line "$RS" 500)" = 500 ] && ok "resume-no-state" || bad "resume-no-state"
printf '100\n' > "$RS"; [ "$(presence_watch_resume_line "$RS" 500)" = 500 ] && ok "resume-stale-clamped" || bad "resume-stale-NOT-clamped"
printf '700\n' > "$RS"; [ "$(presence_watch_resume_line "$RS" 500)" = 700 ] && ok "resume-forward-kept" || bad "resume-forward-kept"
printf 'junk\n' > "$RS"; [ "$(presence_watch_resume_line "$RS" 500)" = 500 ] && ok "resume-garbage-clamped" || bad "resume-garbage-clamped"

# Content dedup: transcript redraws re-render past prompts at NEW offsets, so the offset-keyed
# fingerprint can never dedup them; the content ring fires each distinct prompt at most once.
presence_trigger_content_seen claude-code "❯ same prompt" && bad "dedup-first-already-seen" || ok "dedup-first-unseen"
presence_trigger_content_seen claude-code "❯ same prompt" && ok "dedup-repeat-seen" || bad "dedup-repeat-NOT-seen"
presence_trigger_content_seen claude-code "❯ different prompt" && bad "dedup-new-content-blocked" || ok "dedup-new-content-passes"

# real-state immutability
REAL_AFTER="$(real_state)"
[ "$REAL_BEFORE" = "$REAL_AFTER" ] && ok "real-registry-immutable" || bad "REAL REGISTRY MUTATED (a live Mercury session owns the real home; the build gate pins HOME via bin/mercury-smoke.sh)"

rm -rf "$TMP_COLLAB" "$TMP_LIVE"
printf '\n== mercury-handoff shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
