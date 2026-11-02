#!/usr/bin/env bash
# Hermetic FSM test of the Mercury phase walker (slice 3). Drives phase_walker_tick directly (no tmux/
# agents), simulating agent HANDOFF transitions + pickup markers, and asserts criteria 1-7 + happy path
# + replay. Sources the functions region of the candidate mercury-live.
# SHIPPED generic hermetic test of the phase walker (slice 3). Self-pinning temp workspace; resolves
# mercury-live relative to itself so it runs from the frozen/exported tree with no real-state assumptions.
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
LIVE_SRC="${MERCURY_LIVE_SRC:-$SELF_DIR/../bin/mercury-live}"
PLAN_BIN="${MERCURY_PLAN_BIN:-$SELF_DIR/../bin/mercury-plan}"
[ -f "$LIVE_SRC" ] || { printf 'FAIL cannot find mercury-live at %s\n' "$LIVE_SRC"; exit 2; }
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
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }

TMPC="$(mktemp -d)"; TMPL="$(mktemp -d)"
export HOME="$TMPC/home"; mkdir -p "$HOME"
export MERCURY_HOME="$TMPC/ws" MERCURY_COLLAB="$TMPC/ws" MERCURY_LIVE_DIR="$TMPL" LIVE_DIR="$TMPL"
# Ambient workflow mode must not change this test: it exercises the legacy log-shard pickup path, which
# workflow mode bypasses (baton_picked_up delegates to `workflow received`).
unset MERCURY_WORKFLOW
mkdir -p "$TMPC/ws/plans" "$TMPC/ws/state/plans" "$TMPC/ws/log"
export PHASE_WALKER_SECONDS=1 PLAN_LOCK_WAIT_SECONDS=2 PLAN_LOCK_STALE_SECONDS=60 PHASE_STALL_SECONDS=1800

FUNCS="$TMPL/funcs.sh"
awk '/^case /{exit} {print}' "$LIVE_SRC" | sed 's/^set -euo pipefail/# neutralized/' > "$FUNCS"
# shellcheck disable=SC1090
source "$FUNCS"

writeplan() {  # id, max
  cat > "$MERCURY_COLLAB/plans/$1.md" <<EOF
plan_id: $1
title: Test Plan
autonomy: on
## Phase 1
phase_id: 1
title: First
implementer: claude-code
validator: jaiharness
acceptance: phase 1 acceptance
max_revision_rounds: $2
## Phase 2
phase_id: 2
title: Second
implementer: claude-code
validator: jaiharness
acceptance: phase 2 acceptance
max_revision_rounds: $2
EOF
  printf '%s\n' "$1" > "$MERCURY_COLLAB/state/active-plan"
}
# simulate an agent writing a completion transition to HANDOFF
agent_txn() {  # from to status plan phase gen
  cat > "$MERCURY_COLLAB/HANDOFF.md" <<EOF
## Current baton
task_id: $4
plan_id: $4
phase_id: $5
phase_generation: $6
from: $1
to: $2
status: $3
updated: 2026-07-03T00:00:0$RANDOM
EOF
}
mark() { printf 'agent line: worked on %s\n' "$2" >> "$MERCURY_COLLAB/log/handoff.$1.md"; }
tick() { AUTO_HANDOFF=1 phase_walker_tick; }
pstate() { awk -F'\t' -v p="$1" '$1==p{print $2;exit}' "$MERCURY_COLLAB/state/plans/testplan.state.tsv" 2>/dev/null; }
pgen()   { awk -F'\t' -v p="$1" '$1==p{print $3;exit}' "$MERCURY_COLLAB/state/plans/testplan.state.tsv" 2>/dev/null; }
prounds(){ awk -F'\t' -v p="$1" '$1==p{print $5;exit}' "$MERCURY_COLLAB/state/plans/testplan.state.tsv" 2>/dev/null; }
pactive(){ awk -F'\t' '$1=="_plan"{print $3;exit}' "$MERCURY_COLLAB/state/plans/testplan.state.tsv" 2>/dev/null; }
pstatus(){ awk -F'\t' '$1=="_plan"{print $2;exit}' "$MERCURY_COLLAB/state/plans/testplan.state.tsv" 2>/dev/null; }
hfield() { field_value "$MERCURY_COLLAB/HANDOFF.md" "$1"; }
events() { cat "$MERCURY_COLLAB/state/plans/testplan.events.log" 2>/dev/null; }
reset_plan() { rm -f "$MERCURY_COLLAB/state/plans/testplan.state.tsv" "$MERCURY_COLLAB/state/plans/testplan.events.log" "$MERCURY_COLLAB/HANDOFF.md" "$MERCURY_COLLAB/log/handoff.claude-code.md" "$MERCURY_COLLAB/log/handoff.jaiharness.md"; : > "$MERCURY_COLLAB/log/handoff.claude-code.md"; : > "$MERCURY_COLLAB/log/handoff.jaiharness.md"; }
# artplan helpers (B1: a one-phase plan that DECLARES a required validation artifact).
astate() { awk -F'\t' -v p="$1" '$1==p{print $2;exit}' "$MERCURY_COLLAB/state/plans/artplan.state.tsv" 2>/dev/null; }
astatus(){ awk -F'\t' '$1=="_plan"{print $2;exit}' "$MERCURY_COLLAB/state/plans/artplan.state.tsv" 2>/dev/null; }
aevents(){ cat "$MERCURY_COLLAB/state/plans/artplan.events.log" 2>/dev/null; }
nfields(){ printf '%s' "$1" | awk -F'|' '{print NF}'; }
field_n() { printf '%s' "$1" | awk -F'|' -v n="$2" '{print $n}'; }

# ===== IDLE PROOF: no active plan -> tick does nothing =====
rm -f "$MERCURY_COLLAB/state/active-plan"
tick
[ ! -f "$MERCURY_COLLAB/state/plans/testplan.state.tsv" ] && ok "idle-no-active-plan" || bad "idle-wrote-state"

# ===== HAPPY PATH =====
writeplan testplan 2; reset_plan; printf 'testplan\n' > "$MERCURY_COLLAB/state/active-plan"
tick  # bootstrap + dispatch phase1 impl
[ "$(pstatus)" = "started" ] && ok "hp-bootstrap-started" || bad "hp-bootstrap-started ($(pstatus))"
{ [ "$(pstate 1)" = "impl-dispatched" ] && [ "$(hfield to)" = "claude-code" ] && [ "$(hfield status)" = "ready" ] && [ "$(hfield phase_id)" = "1" ] && [ "$(hfield phase_generation)" = "1" ]; } && ok "hp-phase1-impl-dispatched" || bad "hp-phase1-impl-dispatched (state=$(pstate 1) to=$(hfield to))"
grep -q "plan-started" <<<"$(events)" && ok "hp-event-plan-started" || bad "hp-event-plan-started"

agent_txn claude-code coordinator needs-validation testplan 1 1; mark claude-code "testplan:1:1"
tick  # accept impl -> dispatch validation
{ [ "$(pstate 1)" = "awaiting-validation" ] && [ "$(pgen 1)" = "2" ] && [ "$(hfield to)" = "jaiharness" ] && [ "$(hfield phase_generation)" = "2" ]; } && ok "hp-accept-impl-dispatch-validation" || bad "hp-accept-impl (state=$(pstate 1) gen=$(pgen 1) to=$(hfield to))"
grep -q "phase-transition-accepted" <<<"$(events)" && ok "hp-event-accepted" || bad "hp-event-accepted"

agent_txn jaiharness coordinator done testplan 1 2; mark jaiharness "testplan:1:2"
tick  # accept validation done -> advance to phase 2
{ [ "$(pactive)" = "2" ] && [ "$(pstate 2)" = "impl-dispatched" ] && [ "$(hfield to)" = "claude-code" ] && [ "$(hfield phase_id)" = "2" ] && [ "$(hfield phase_generation)" = "1" ]; } && ok "hp-phase-done-advance-to-2" || bad "hp-advance (active=$(pactive) p2=$(pstate 2))"
[ "$(pstate 1)" = "done" ] && ok "hp-phase1-done" || bad "hp-phase1-done ($(pstate 1))"

agent_txn claude-code coordinator needs-validation testplan 2 1; mark claude-code "testplan:2:1"
tick
agent_txn jaiharness coordinator done testplan 2 2; mark jaiharness "testplan:2:2"
tick  # last phase done -> plan complete
[ "$(pstatus)" = "complete" ] && ok "hp-plan-complete" || bad "hp-plan-complete ($(pstatus))"
grep -q "plan-complete" <<<"$(events)" && ok "hp-event-plan-complete" || bad "hp-event-plan-complete"

# ===== C1: stale generation done does NOT advance =====
writeplan testplan 2; reset_plan; tick  # phase1 impl-dispatched gen1
agent_txn claude-code coordinator needs-validation testplan 1 1; mark claude-code "testplan:1:1"; tick  # -> awaiting-validation gen2
# validator sends done with STALE gen=1 (should be 2)
agent_txn jaiharness coordinator done testplan 1 1; mark jaiharness "testplan:1:1"; tick
{ [ "$(pstate 1)" = "awaiting-validation" ] && [ "$(pactive)" = "1" ]; } && ok "C1-stale-gen-no-advance" || bad "C1-stale-gen (state=$(pstate 1))"
grep -q "reason=stale-generation" <<<"$(events)" && ok "C1-event-stale-generation" || bad "C1-event-stale-generation"

# ===== C2: needs-validation WITHOUT pickup marker does NOT advance =====
writeplan testplan 2; reset_plan; tick
agent_txn claude-code coordinator needs-validation testplan 1 1  # NO mark
tick
[ "$(pstate 1)" = "impl-dispatched" ] && ok "C2-no-pickup-no-advance" || bad "C2-no-pickup (state=$(pstate 1))"
grep -q "reason=no-pickup" <<<"$(events)" && ok "C2-event-no-pickup" || bad "C2-event-no-pickup"

# ===== C3: wrong actor (validator sends the impl transition) does NOT advance =====
writeplan testplan 2; reset_plan; tick  # phase1 impl-dispatched expecting claude-code
agent_txn jaiharness coordinator needs-validation testplan 1 1; mark jaiharness "testplan:1:1"  # wrong from
tick
[ "$(pstate 1)" = "impl-dispatched" ] && ok "C3-wrong-actor-no-advance" || bad "C3-wrong-actor (state=$(pstate 1))"
grep -q "reason=wrong-actor" <<<"$(events)" && ok "C3-event-wrong-actor" || bad "C3-event-wrong-actor"

# ===== C4: same task_id, transition for the WRONG phase does not confuse =====
writeplan testplan 2; reset_plan; tick
agent_txn claude-code coordinator needs-validation testplan 1 1; mark claude-code "testplan:1:1"; tick  # awaiting-validation p1 gen2
# a done arrives naming phase 2 (foreign) while active phase is 1
agent_txn jaiharness coordinator done testplan 2 2; mark jaiharness "testplan:2:2"; tick
{ [ "$(pactive)" = "1" ] && [ "$(pstate 1)" = "awaiting-validation" ]; } && ok "C4-wrong-phase-no-advance" || bad "C4-wrong-phase (active=$(pactive))"

# ===== C5: revision bound -> operator-review after max+1 =====
writeplan testplan 2; reset_plan; tick  # p1 impl gen1
r=1
for i in 1 2 3; do
  g=$(pgen 1)
  agent_txn claude-code coordinator needs-validation testplan 1 "$g"; mark claude-code "testplan:1:$g"; tick  # -> awaiting-validation gen+1
  g=$(pgen 1)
  agent_txn jaiharness coordinator needs-revision testplan 1 "$g"; mark jaiharness "testplan:1:$g"; tick  # revision round
done
# max=2: rounds 1,2 loop; round 3 exceeds -> operator-review
{ [ "$(pstatus)" = "operator-review" ] && [ "$(pstate 1)" = "operator-review" ] && [ "$(hfield status)" = "blocked" ] && [ "$(hfield to)" = "Operator" ]; } && ok "C5-revision-exhausted-operator-review" || bad "C5-operator-review (status=$(pstatus) rounds=$(prounds 1) hstatus=$(hfield status))"
grep -q "operator-review" <<<"$(events)" && ok "C5-event-operator-review" || bad "C5-event-operator-review"

# ===== C6: a redelivered (stale-gen) needs-revision does NOT increment rounds =====
writeplan testplan 3; reset_plan; tick
agent_txn claude-code coordinator needs-validation testplan 1 1; mark claude-code "testplan:1:1"; tick  # awaiting-validation gen2
agent_txn jaiharness coordinator needs-revision testplan 1 2; mark jaiharness "testplan:1:2"; tick  # round1 -> impl-dispatched gen3
r1="$(prounds 1)"
# redeliver the SAME gen2 needs-revision (stale now); rounds must not change
agent_txn jaiharness coordinator needs-revision testplan 1 2; mark jaiharness "testplan:1:2"; tick
r2="$(prounds 1)"
{ [ "$r1" = "1" ] && [ "$r2" = "1" ]; } && ok "C6-redelivery-no-round-increment" || bad "C6-rounds ($r1 -> $r2)"

# ===== C7: replay — crash between step A (state) and step B (baton). Restart re-runs B idempotently. =====
writeplan testplan 3; reset_plan; tick  # p1 impl-dispatched gen1
agent_txn claude-code coordinator needs-validation testplan 1 1; mark claude-code "testplan:1:1"
# Simulate a crash right after step A: force the row to dispatch-pending gen2 role=validation, and leave
# HANDOFF holding the implementer's (now-consumed) needs-validation transition (baton NOT yet written).
tick  # this does the full accept incl step B; to simulate the crash we roll state back to dispatch-pending:
# (reconstruct the mid-accept state)
python3 - "$MERCURY_COLLAB/state/plans/testplan.state.tsv" <<'PY'
import sys
f=sys.argv[1]; rows=[r.split('\t') for r in open(f).read().splitlines()]
out=[]
for r in rows:
    if r and r[0]=='1':
        r[1]='dispatch-pending'  # crashed pre-step-B
    out.append('\t'.join(r))
open(f,'w').write('\n'.join(out)+'\n')
PY
# HANDOFF currently holds the jaiharness validation baton (from the completed tick). Overwrite HANDOFF with a
# NON-matching leftover to prove step B rewrites it from state.
agent_txn claude-code coordinator needs-validation testplan 1 1  # stale leftover in HANDOFF
tick  # restart tick: dispatch-pending -> step B writes the validation baton
{ [ "$(pstate 1)" = "awaiting-validation" ] && [ "$(hfield to)" = "jaiharness" ] && [ "$(hfield status)" = "ready" ] && [ "$(hfield phase_generation)" = "2" ]; } && ok "C7-replay-dispatch-pending-runs-stepB" || bad "C7-replay (state=$(pstate 1) to=$(hfield to) gen=$(hfield phase_generation))"

# ===== B2: phase_round is part of the phase identity (baton field + fingerprint suffix) =====
writeplan testplan 2; reset_plan; tick  # phase1 impl baton, round 0 gen 1
[ "$(hfield phase_round)" = "0" ] && ok "B2-impl-baton-carries-phase_round" || bad "B2-baton-phase_round ($(hfield phase_round))"
# plan-baton fingerprint: 6 base fields + 6 identity suffix = 12; round sits at field 10.
fp="$(current_fingerprint)"
{ [ "$(nfields "$fp")" = "12" ] && [ "$(field_n "$fp" 10)" = "0" ]; } && ok "B2-plan-fingerprint-has-round" || bad "B2-fp-suffix (nf=$(nfields "$fp") round=$(field_n "$fp" 10) fp=$fp)"
# a plain (non-plan) baton must remain byte-compatible: exactly 6 fields, NO identity suffix appended.
cat > "$MERCURY_COLLAB/HANDOFF.md" <<EOF
## Current baton
task_id: plain-1
from: jaiharness
to: claude-code
status: needs-validation
updated: 2026-07-03T00:00:00Z
EOF
pfp="$(current_fingerprint)"
[ "$(nfields "$pfp")" = "6" ] && ok "B2-plain-baton-no-suffix-backcompat" || bad "B2-plain-suffix (nf=$(nfields "$pfp") fp=$pfp)"

# ===== B1: validator `done` WITHOUT the declared validation artifact does NOT advance =====
cat > "$MERCURY_COLLAB/plans/artplan.md" <<EOF
plan_id: artplan
title: Artifact Plan
autonomy: on
## Phase 1
phase_id: 1
title: Only phase
implementer: claude-code
validator: jaiharness
acceptance: produce the review verdict in the artifact
max_revision_rounds: 2
validation_artifact: reviews/artplan-p1.md
EOF
printf 'artplan\n' > "$MERCURY_COLLAB/state/active-plan"
rm -f "$MERCURY_COLLAB/state/plans/artplan.state.tsv" "$MERCURY_COLLAB/state/plans/artplan.events.log" "$MERCURY_COLLAB/HANDOFF.md"
: > "$MERCURY_COLLAB/log/handoff.claude-code.md"; : > "$MERCURY_COLLAB/log/handoff.jaiharness.md"
tick  # bootstrap: phase1 impl-dispatched, and the baton must name the required artifact
# S2 R1 (20260827 consensus r3): the baton names the artifact ABSOLUTELY under the collab, so the instruction
# resolves under any cwd; the redaction predicate stays keyed on the RAW relative declaration (B1c/B1d).
grep -Fq "artifact (must exist before \`done\` is honored): $MERCURY_COLLAB/reviews/artplan-p1.md" "$MERCURY_COLLAB/HANDOFF.md" && ok "B1-baton-names-required-artifact-absolute" || bad "B1-baton-artifact-note-missing-or-relative"
agent_txn claude-code coordinator needs-validation artplan 1 1; mark claude-code "artplan:1:1"; tick  # -> awaiting-validation gen2
agent_txn jaiharness coordinator done artplan 1 2; mark jaiharness "artplan:1:2"; tick  # done, but artifact ABSENT
{ [ "$(astate 1)" = "awaiting-validation" ] && [ "$(astatus)" != "complete" ]; } && ok "B1-done-without-artifact-does-not-advance" || bad "B1-blocked (state=$(astate 1) status=$(astatus))"
grep -q "reason=missing-artifact" <<<"$(aevents)" && ok "B1-event-missing-artifact" || bad "B1-event-missing-artifact"
# create the declared artifact; the SAME done (still in HANDOFF, un-accepted) is now honored -> complete.
mkdir -p "$MERCURY_COLLAB/reviews"; printf 'verdict: accepted\n' > "$MERCURY_COLLAB/reviews/artplan-p1.md"
tick
[ "$(astatus)" = "complete" ] && ok "B1-artifact-present-self-heals-to-done" || bad "B1-selfheal (status=$(astatus))"

# ===== B1b: an UNSAFE active-plan validation_artifact FAILS CLOSED (never erases the gate, never probes out) =====
# The walker must not TRUST that `mercury plan validate` ran: an Operator may point active-plan at a
# malformed spec. A traversal path is malformed; even if a file EXISTS at the escaped target, `done` must
# NOT complete (proves the gate is refused on malformed-ness, not merely on file-absence — no fail-open).
mstate()  { awk -F'\t' '$1=="1"{print $2;exit}' "$MERCURY_COLLAB/state/plans/malplan.state.tsv" 2>/dev/null; }
mstatus() { awk -F'\t' '$1=="_plan"{print $2;exit}' "$MERCURY_COLLAB/state/plans/malplan.state.tsv" 2>/dev/null; }
mrounds() { awk -F'\t' '$1=="1"{print $5;exit}' "$MERCURY_COLLAB/state/plans/malplan.state.tsv" 2>/dev/null; }
cat > "$MERCURY_COLLAB/plans/malplan.md" <<EOF
plan_id: malplan
title: Malformed Plan
autonomy: on
## Phase 1
phase_id: 1
title: Only phase
implementer: claude-code
validator: jaiharness
acceptance: produce the review
max_revision_rounds: 2
validation_artifact: ../outside.md
EOF
printf 'malplan\n' > "$MERCURY_COLLAB/state/active-plan"
rm -f "$MERCURY_COLLAB/state/plans/malplan.state.tsv" "$MERCURY_COLLAB/state/plans/malplan.events.log" "$MERCURY_COLLAB/HANDOFF.md"
: > "$MERCURY_COLLAB/log/handoff.claude-code.md"; : > "$MERCURY_COLLAB/log/handoff.jaiharness.md"
# $COLLAB is $TMPC/ws, so ../outside.md resolves to $TMPC/outside.md — create it so the ONLY reason to
# refuse is the malformed (traversal) declaration, not a missing file.
printf 'escaped artifact\n' > "$TMPC/outside.md"
tick  # bootstrap: impl-dispatched
# B1c: the agent-facing ready baton must NOT leak the unsafe artifact path (redacted at the choke point),
# so a malformed plan can never instruct an agent to write outside the workspace.
grep -Fq "outside.md" "$MERCURY_COLLAB/HANDOFF.md" && bad "B1c-unsafe-path-leaked-into-baton" || ok "B1c-unsafe-path-redacted-from-baton"
grep -Fq "Required validation artifact" "$MERCURY_COLLAB/HANDOFF.md" && bad "B1c-artifact-note-present-for-unsafe" || ok "B1c-no-artifact-note-for-unsafe"
agent_txn claude-code coordinator needs-validation malplan 1 1; mark claude-code "malplan:1:1"; tick  # awaiting-validation gen2
r_before="$(mrounds)"
agent_txn jaiharness coordinator done malplan 1 2; mark jaiharness "malplan:1:2"; tick  # `done` with an UNSAFE artifact decl
{ [ "$(mstatus)" != "complete" ] && [ "$(mstate)" = "awaiting-validation" ]; } && ok "B1b-unsafe-artifact-fails-closed" || bad "B1b-fail-closed (state=$(mstate) status=$(mstatus))"
grep -q "reason=malformed-artifact" "$MERCURY_COLLAB/state/plans/malplan.events.log" && ok "B1b-event-malformed-artifact" || bad "B1b-event-malformed-artifact"
grep -q "reason=missing-artifact" "$MERCURY_COLLAB/state/plans/malplan.events.log" && bad "B1b-must-not-probe-as-missing" || ok "B1b-did-not-probe-outside"
[ "$r_before" = "$(mrounds)" ] && ok "B1b-no-round-consumed" || bad "B1b-round ($r_before -> $(mrounds))"
rm -f "$TMPC/outside.md"

# ===== B1d: the next-phase ADVANCE dispatch must also redact an unsafe phase-2 artifact from its baton =====
# Covers the jaiharness-worried dispatch path: phase 1 (safe) completes and the walker dispatches phase 2's impl
# ready baton — which must not carry phase 2's unsafe (absolute) validation_artifact.
cat > "$MERCURY_COLLAB/plans/adv2plan.md" <<EOF
plan_id: adv2plan
title: Advance Plan
autonomy: on
## Phase 1
phase_id: 1
title: Safe first
implementer: claude-code
validator: jaiharness
acceptance: a
max_revision_rounds: 2
## Phase 2
phase_id: 2
title: Unsafe second
implementer: claude-code
validator: jaiharness
acceptance: b
max_revision_rounds: 2
validation_artifact: /etc/evil.md
EOF
printf 'adv2plan\n' > "$MERCURY_COLLAB/state/active-plan"
rm -f "$MERCURY_COLLAB/state/plans/adv2plan.state.tsv" "$MERCURY_COLLAB/state/plans/adv2plan.events.log" "$MERCURY_COLLAB/HANDOFF.md"
: > "$MERCURY_COLLAB/log/handoff.claude-code.md"; : > "$MERCURY_COLLAB/log/handoff.jaiharness.md"
tick  # p1 impl (no artifact declared)
agent_txn claude-code coordinator needs-validation adv2plan 1 1; mark claude-code "adv2plan:1:1"; tick  # p1 awaiting-validation
agent_txn jaiharness coordinator done adv2plan 1 2; mark jaiharness "adv2plan:1:2"; tick  # p1 done -> ADVANCE, dispatch p2 impl baton
grep -Fq "/etc/evil.md" "$MERCURY_COLLAB/HANDOFF.md" && bad "B1d-nextphase-unsafe-path-leaked" || ok "B1d-nextphase-unsafe-path-redacted"
{ [ "$(hfield phase_id)" = "2" ] && [ "$(hfield to)" = "claude-code" ] && [ "$(hfield status)" = "ready" ]; } && ok "B1d-nextphase-dispatched" || bad "B1d-nextphase-dispatched (phase=$(hfield phase_id) to=$(hfield to))"

# ===== B1e (S2 R1 counterfactual): the WRONG implementation — composing the prefix BEFORE the redaction case
# and testing the COMPOSED path (`"$COLLAB"/*`) — would leak `/etc/evil.md` into the baton as
# `$COLLAB//etc/evil.md`. Built on a scratch copy of the sourced region and run in a subshell; the suite's B1c
# assertion is load-bearing only if that implementation is observed to leak here.
WRONG="$TMPL/wrong-funcs.sh"
awk '
  index($0, "case \"$artifact\" in") { print "    artifact=\"$COLLAB/$artifact\""; print; next }
  index($0, "'"'"''"'"'|/*|*..*) : ;;") { print "      \"$COLLAB\"/*) printf \x27  Required validation artifact (must exist before `done` is honored): %s\\n\x27 \"$artifact\" ;;"; next }
  index($0, "*) printf \x27  Required validation artifact") { print "      *) : ;;"; next }
  { print }' "$FUNCS" > "$WRONG"
if grep -q 'artifact="\$COLLAB/\$artifact"' "$WRONG" && grep -q '"\$COLLAB"/\*) printf' "$WRONG"; then
  b1e="$( (
    source "$WRONG" >/dev/null 2>&1
    cat > "$MERCURY_COLLAB/plans/evilplan.md" <<EOF
plan_id: evilplan
title: Evil Plan
autonomy: on
## Phase 1
phase_id: 1
title: Only phase
implementer: claude-code
validator: jaiharness
acceptance: produce the review
max_revision_rounds: 2
validation_artifact: /etc/evil.md
EOF
    printf 'evilplan\n' > "$MERCURY_COLLAB/state/active-plan"
    rm -f "$MERCURY_COLLAB/state/plans/evilplan.state.tsv" "$MERCURY_COLLAB/state/plans/evilplan.events.log" "$MERCURY_COLLAB/HANDOFF.md"
    : > "$MERCURY_COLLAB/log/handoff.claude-code.md"; : > "$MERCURY_COLLAB/log/handoff.jaiharness.md"
    AUTO_HANDOFF=1 phase_walker_tick >/dev/null 2>&1
    grep -Fq "$MERCURY_COLLAB//etc/evil.md" "$MERCURY_COLLAB/HANDOFF.md" && echo LEAKED || echo NOLEAK
  ) 2>/dev/null )"
  [ "$b1e" = "LEAKED" ] && ok "B1e-wrong-prefix-first-implementation-would-leak" || bad "B1e-counterfactual-did-not-leak ($b1e)"
  rm -f "$MERCURY_COLLAB/plans/evilplan.md" "$MERCURY_COLLAB/state/plans/evilplan.state.tsv" "$MERCURY_COLLAB/state/plans/evilplan.events.log"
else
  bad "B1e-counterfactual-copy-not-built"
fi

# restore the active plan pointer for the drift-guard section below
printf 'testplan\n' > "$MERCURY_COLLAB/state/active-plan"

# ===== plan_phases DRIFT GUARD: mercury-live's copy must match mercury-plan's byte-for-byte =====
if [ -x "$PLAN_BIN" ]; then
  # Exercise the NEW validation_artifact field in the byte-identity check (phase 1 has it, phase 2 omits it).
  spec="$MERCURY_COLLAB/plans/driftplan.md"
  cat > "$spec" <<EOF
plan_id: driftplan
autonomy: on
## Phase 1
phase_id: 1
title: With artifact
implementer: claude-code
validator: jaiharness
acceptance: a
max_revision_rounds: 3
validation_artifact: reviews/driftplan-p1.md
## Phase 2
phase_id: 2
title: Without artifact
implementer: jaiharness
validator: claude-code
acceptance: b
max_revision_rounds: 1
EOF
  live_pp="$(plan_phases "$spec" | od -An -c | tr -d ' \n')"
  # extract mercury-plan's plan_phases into a tiny sourced harness
  awk '/^case /{exit} {print}' "$PLAN_BIN" | sed 's/^set -euo pipefail/# neut/' > "$TMPL/pp.sh"
  plan_pp="$(bash -c "source '$TMPL/pp.sh'; plan_phases '$spec'" | od -An -c | tr -d ' \n')"
  [ "$live_pp" = "$plan_pp" ] && ok "plan_phases-no-drift" || bad "plan_phases DRIFT between mercury-live and mercury-plan"
else
  ok "plan_phases-no-drift (mercury-plan absent; skipped)"
fi

# ===== real-state immutability =====
REAL_AFTER="$(real_state)"
[ "$REAL_BEFORE" = "$REAL_AFTER" ] && ok "real-state-immutable" || bad "REAL REGISTRY MUTATED (a live Mercury session owns the real home; the build gate pins HOME via bin/mercury-smoke.sh)"

rm -rf "$TMPC" "$TMPL"
printf '\n== walker FSM test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
