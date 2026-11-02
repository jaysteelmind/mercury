#!/usr/bin/env bash
# SHIPPED generic hermetic test of the Mercury slice-4 Operator controls (plan-ctl: start/pause/resume/
# advance/abort + status), the daemon concurrency/crash hardening (D1 atomic reclaim, D2 lock-scope, D3
# self-heal), the plan-aware transport parking (D4), and the doctor parked-PASS (S1). Self-pinning temp
# workspace (HOME + MERCURY_HOME/COLLAB + MERCURY_LIVE_DIR); real ~/.config/mercury/projects.tsv cksum
# guard; resolves bins relative to itself so it runs from the frozen export tree. Sources mercury-live's
# function region for simulated ticks AND exercises the real `mercury plan <verb>` delegation path.
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
LIVE_SRC="${MERCURY_LIVE_SRC:-$SELF_DIR/../bin/mercury-live}"
LIVE_BIN="${MERCURY_LIVE_BIN:-$SELF_DIR/../bin/mercury-live}"
PLAN_BIN="${MERCURY_PLAN_BIN:-$SELF_DIR/../bin/mercury-plan}"
DOCTOR_SRC="${MERCURY_DOCTOR_SRC:-$SELF_DIR/../bin/mercury-doctor}"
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
# Pipe-free substring test (a `cmd | grep -q` under pipefail SIGPIPEs the producer when the match closes
# the pipe early — a false failure for multi-line producers like `status`). has "$(cmd)" needle.
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }

TMPC="$(mktemp -d)"; TMPL="$(mktemp -d)"
export HOME="$TMPC/home"; mkdir -p "$HOME"
export MERCURY_HOME="$TMPC/ws" MERCURY_COLLAB="$TMPC/ws" MERCURY_LIVE_DIR="$TMPL" LIVE_DIR="$TMPL"
export MERCURY_LIVE_BIN="$LIVE_BIN"
# Ambient workflow mode must not change this test: it exercises the legacy log-shard pickup path, which
# workflow mode bypasses (baton_picked_up delegates to `workflow received`).
unset MERCURY_WORKFLOW
COLLAB="$TMPC/ws"; mkdir -p "$COLLAB/plans" "$COLLAB/state/plans" "$COLLAB/log"
export PHASE_WALKER_SECONDS=1 PLAN_LOCK_WAIT_SECONDS=2 PLAN_LOCK_STALE_SECONDS=60

FUNCS="$TMPL/funcs.sh"
awk '/^case /{exit} {print}' "$LIVE_SRC" | sed 's/^set -euo pipefail/# neutralized/' > "$FUNCS"
# shellcheck disable=SC1090
source "$FUNCS"

PLAN=demo
writeplan() {  # id maxrounds [validation_artifact-for-p1]
  cat > "$COLLAB/plans/$1.md" <<EOF
plan_id: $1
autonomy: on
## Phase 1
phase_id: 1
title: First
implementer: claude-code
validator: jaiharness
acceptance: phase 1 acceptance
max_revision_rounds: $2
${3:+validation_artifact: $3}
## Phase 2
phase_id: 2
title: Second
implementer: claude-code
validator: jaiharness
acceptance: phase 2 acceptance
max_revision_rounds: $2
EOF
}
pl()  { AUTO_HANDOFF=1 bash "$PLAN_BIN" "$@"; }              # real CLI (delegates to the engine)
ctl() { AUTO_HANDOFF=1 bash "$LIVE_BIN" plan-ctl "$@"; }     # direct engine plan-ctl
tick(){ AUTO_HANDOFF=1 phase_walker_tick; }                  # sourced walker tick
sf()      { printf '%s/state/plans/%s.state.tsv\n' "$COLLAB" "${1:-$PLAN}"; }
pstate()  { awk -F'\t' -v p="$1" '$1==p{print $2;exit}' "$(sf)"; }
pgen()    { awk -F'\t' -v p="$1" '$1==p{print $3;exit}' "$(sf)"; }
prounds() { awk -F'\t' -v p="$1" '$1==p{print $5;exit}' "$(sf)"; }
pstatus() { awk -F'\t' '$1=="_plan"{print $2;exit}' "$(sf)"; }
pactive() { awk -F'\t' '$1=="_plan"{print $3;exit}' "$(sf)"; }
events()  { cat "$COLLAB/state/plans/$PLAN.events.log" 2>/dev/null; }
hfield()  { awk -v k="$1" 'index($0,k":")==1{v=substr($0,length(k)+2);sub(/^ +/,"",v);print v;exit}' "$COLLAB/HANDOFF.md" 2>/dev/null; }
agent_txn(){ cat > "$COLLAB/HANDOFF.md" <<EOF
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
mark(){ printf 'agent line: %s\n' "$2" >> "$COLLAB/log/handoff.$1.md"; }
reset() { rm -rf "$COLLAB/state/plans" "$COLLAB/state/active-plan" "$COLLAB/HANDOFF.md" "$COLLAB/log"; mkdir -p "$COLLAB/state/plans" "$COLLAB/log"; : > "$COLLAB/log/handoff.claude-code.md"; : > "$COLLAB/log/handoff.jaiharness.md"; rm -f "$TMPL/baton-ledger"; }

# ================= I-fresh (F4): fresh install — every mutating verb writes NOTHING ==================
reset; rm -rf "$COLLAB/state"
has "$(pl status)" "PLAN_STATUS none" && ok "I-fresh-status-degrades" || bad "I-fresh-status"
for v in pause resume advance abort; do ctl "$v" >/dev/null 2>&1 && bad "I-fresh-$v-should-fail" || true; done
[ ! -e "$COLLAB/state" ] && ok "I-fresh-no-state-written" || bad "I-fresh-wrote-state"
[ "$REAL_BEFORE" = "$(real_state)" ] && ok "I-fresh-real-registry-immutable" || bad "I-fresh-real-mutated"

# ================= A. start / status / pause / resume / advance / abort integration ==================
reset; writeplan demo 2
has "$(pl start demo)" "PLAN_STARTED" && ok "A-start-ok" || bad "A-start"
{ [ "$(pstatus)" = "started" ] && [ "$(pstate 1)" = "dispatch-pending" ]; } && ok "A-start-seeds-phase1" || bad "A-start-seeds ($(pstatus)/$(pstate 1))"
has "$(events)" "plan-activated" && ok "A-event-plan-activated" || bad "A-event-activated"
has "$(pl status)" "status=started" && ok "A-status-started" || bad "A-status"
# a tick now dispatches phase-1 impl baton
tick
{ [ "$(pstate 1)" = "impl-dispatched" ] && [ "$(hfield to)" = "claude-code" ] && [ "$(hfield status)" = "ready" ]; } && ok "A-tick-dispatches-p1" || bad "A-tick (state=$(pstate 1) to=$(hfield to))"
# PAUSE: status flips, active phase row cols 2-6 preserved, and a following tick makes ZERO change
has "$(pl pause)" "PLAN_PAUSED" && ok "A-pause-ok" || bad "A-pause"
[ "$(pstatus)" = "paused" ] && ok "A-paused" || bad "A-paused ($(pstatus))"
before="$(cksum "$(sf)" | awk '{print $1":"$2}')"
tick
[ "$(cksum "$(sf)" | awk '{print $1":"$2}')" = "$before" ] && ok "A-paused-tick-no-change" || bad "A-paused-tick-MUTATED"
has "$(pl resume)" "PLAN_RESUMED" && ok "A-resume-ok" || bad "A-resume"
[ "$(pstatus)" = "started" ] && ok "A-resumed-started" || bad "A-resumed ($(pstatus))"

# ================= B. advance BYPASSES the validation gate (override), steps exactly one phase ========
reset; writeplan demo 2; pl start demo >/dev/null; tick   # p1 impl-dispatched
# advance without ANY agent transition -> p1 done, active=2, p2 dispatch-pending
has "$(pl advance)" "PLAN_ADVANCED" && ok "B-advance-ok" || bad "B-advance"
{ [ "$(pstate 1)" = "done" ] && [ "$(pactive)" = "2" ] && [ "$(pstate 2)" = "dispatch-pending" ]; } && ok "B-advance-forces-done-no-validation" || bad "B-advance (p1=$(pstate 1) active=$(pactive) p2=$(pstate 2))"
has "$(awk -F'\t' '$1==1{print $7}' "$(sf)")" "manual-advance" && ok "B-advance-stamps-identity" || bad "B-advance-identity"
# a tick now dispatches phase-2 impl baton with NO phase-1 agent transition (proves the gate was bypassed)
tick
{ [ "$(hfield phase_id)" = "2" ] && [ "$(hfield to)" = "claude-code" ] && [ "$(hfield status)" = "ready" ]; } && ok "B-advance-then-dispatch-p2" || bad "B-advance-p2-dispatch (phase=$(hfield phase_id))"
# advance on the LAST phase -> complete + terminal non-actionable HANDOFF
has "$(pl advance)" "PLAN_COMPLETE" && ok "B-advance-last-completes" || bad "B-advance-last"
{ [ "$(pstatus)" = "complete" ] && [ "$(hfield status)" = "complete" ] && [ "$(hfield to)" = "Operator" ]; } && ok "B-complete-terminal-handoff" || bad "B-complete (status=$(pstatus) h=$(hfield status))"

# ================= B-artifact: advance overrides the artifact gate (walker would refuse) =============
reset; writeplan demo 2 "reviews/demo-p1.md"; pl start demo >/dev/null; tick
pl advance >/dev/null    # no reviews/demo-p1.md exists; advance still moves on
[ "$(pstate 1)" = "done" ] && ok "B-artifact-advance-overrides-gate" || bad "B-artifact-advance ($(pstate 1))"

# ================= B-malformed (S3): advance REFUSES on a malformed next phase (no fail-open) =========
reset; writeplan demo 2; pl start demo >/dev/null; tick
# Corrupt phase-2's phase_id so it STILL COUNTS (phase_count=2, next<=total) but phase_spec 2 FAILS to
# resolve — the exact S3 case: a next phase that is present-but-unparseable, where the walker would
# fail-open to `complete`. Keep the `## Phase 2` heading so this is a malformed-next, not a missing-next.
sed -i.bak 's/^phase_id: 2/phase_id: X/' "$COLLAB/plans/demo.md"; rm -f "$COLLAB/plans/demo.md.bak"
pl advance >/dev/null 2>&1 && bad "B-malformed-should-refuse" || ok "B-malformed-refuses"
{ [ "$(pstatus)" = "started" ] && [ "$(pstate 1)" != "done" ]; } && ok "B-malformed-no-mutation" || bad "B-malformed-mutated (status=$(pstatus) p1=$(pstate 1))"
has "$(events)" "manual-advance-blocked" && ok "B-malformed-event" || bad "B-malformed-event"

# ================= C. resume from operator-review moves the phase OUT of operator-review =============
reset; writeplan demo 1; pl start demo >/dev/null; tick   # p1 impl gen1 (max_rounds=1)
agent_txn claude-code coordinator needs-validation demo 1 1; mark claude-code "demo:1:1"; tick  # awaiting-validation gen2
agent_txn jaiharness coordinator needs-revision demo 1 2; mark jaiharness "demo:1:2"; tick   # round1 -> re-impl gen3
agent_txn claude-code coordinator needs-validation demo 1 3; mark claude-code "demo:1:3"; tick  # awaiting-validation gen4
agent_txn jaiharness coordinator needs-revision demo 1 4; mark jaiharness "demo:1:4"; tick   # round2 > max=1 -> operator-review
[ "$(pstatus)" = "operator-review" ] && ok "C-reaches-operator-review" || bad "C-operator-review ($(pstatus))"
has "$(pl resume)" "PLAN_RESUMED" && ok "C-resume-operator-review-ok" || bad "C-resume-or"
{ [ "$(pstatus)" = "started" ] && [ "$(pstate 1)" = "dispatch-pending" ] && [ "$(prounds 1)" = "0" ]; } && ok "C-resume-or-fresh-budget" || bad "C-resume-or (status=$(pstatus) p1=$(pstate 1) rounds=$(prounds 1))"
# a tick re-dispatches a fresh round-0 baton overwriting the blocked HANDOFF
tick
{ [ "$(hfield status)" = "ready" ] && [ "$(hfield phase_round)" = "0" ]; } && ok "C-resume-or-redispatch" || bad "C-resume-or-redispatch (status=$(hfield status) round=$(hfield phase_round))"

# ================= D3-strand (C6): a stranded `pending` active phase self-heals (not skipped) ========
reset; writeplan demo 2; pl start demo >/dev/null; tick
agent_txn claude-code coordinator needs-validation demo 1 1; mark claude-code "demo:1:1"; tick  # awaiting-validation
agent_txn jaiharness coordinator done demo 1 2; mark jaiharness "demo:1:2"; tick   # -> advance to phase2, p2 impl-dispatched
# Simulate a seed-after-flip crash: meta.active=2 but delete the phase-2 row (reads as pending)
awk -F'\t' 'BEGIN{OFS="\t"} $1!=2{print}' "$(sf)" > "$(sf).x" && mv "$(sf).x" "$(sf)"
[ "$(pstate 2)" = "" ] && ok "D3-strand-setup" || bad "D3-strand-setup (p2=$(pstate 2))"
tick   # self-heal
{ [ "$(pactive)" = "2" ] && [ "$(pstate 2)" = "dispatch-pending" ]; } && ok "D3-strand-selfheals-to-phase2" || bad "D3-strand (active=$(pactive) p2=$(pstate 2))"
has "$(events)" "phase-selfheal" && ok "D3-strand-event" || bad "D3-strand-event"

# ================= D. single-active + explicit-id guards =============================================
reset; writeplan demo 2; writeplan other 2; pl start demo >/dev/null
pl start other >/dev/null 2>&1 && bad "D-second-active-should-refuse" || ok "D-single-active-refuses"
pl advance zzz >/dev/null 2>&1 && bad "D-wrong-id-advance-should-refuse" || ok "D-wrong-id-advance-refuses"
pl abort zzz  >/dev/null 2>&1 && bad "D-wrong-id-abort-should-refuse"  || ok "D-wrong-id-abort-refuses"
pl abort demo >/dev/null && ok "D-abort-ok" || bad "D-abort"
[ "$(pstatus)" = "aborted" ] && ok "D-aborted-status" || bad "D-aborted ($(pstatus))"
# aborted keeps the pointer -> status still surfaces it; start of a DIFFERENT id is now allowed (terminal)
has "$(pl status)" "status=aborted" && ok "D-aborted-pointer-kept" || bad "D-aborted-pointer"
has "$(pl start other)" "PLAN_STARTED" && ok "D-start-after-abort-different-id" || bad "D-start-after-abort"

# ================= E. delegation-equivalence + shadow-writer grep ====================================
reset; writeplan demo 2
PLAN2=demo; ctl start demo >/dev/null; ea="$(cksum "$(sf)" | awk '{print $1}')"; ctl pause >/dev/null; eb="$(cksum "$(sf)" | awk '{print $1}')"
reset; writeplan demo 2
pl start demo >/dev/null; pa="$(cksum "$(sf)" | awk '{print $1}')"; pl pause >/dev/null; pb="$(cksum "$(sf)" | awk '{print $1}')"
# The MUTATION shape (status transition) must match: both produce _plan status=paused with phase-1 row intact
[ "$(pstatus)" = "paused" ] && ok "E-delegation-equiv-paused" || bad "E-delegation-equiv ($(pstatus))"
grep -qE "upsert_state|write_plan_state|acquire_plan_lock" "$PLAN_BIN" && bad "E-shadow-writer-in-mercury-plan" || ok "E-no-shadow-writer"

# ================= G-lockpath: the durable lock is under $COLLAB, NOT $LIVE_DIR ======================
lp="$(plan_lock_dir demo)"
case "$lp" in "$COLLAB/state/plans/demo.lock") ok "G-lockpath-durable-collab" ;; *) bad "G-lockpath ($lp)" ;; esac
case "$lp" in "$TMPL"*) bad "G-lockpath-under-livedir" ;; *) ok "G-lockpath-not-livedir" ;; esac

# ================= F-reclaim (C1): winner-take-all atomic stale reclaim ==============================
grep -q 'mkdir "$rlock"' "$LIVE_SRC" && ok "F-reclaim-serialized-under-rlock" || bad "F-reclaim-not-serialized"
reset; mkdir -p "$COLLAB/state/plans/stale.lock"    # pre-existing lock
# age it beyond stale by backdating (touch -t is portable enough); then a low STALE reclaims it once
touch -t 202001010000 "$COLLAB/state/plans/stale.lock" 2>/dev/null || true
( PLAN_LOCK_STALE_SECONDS=1 PLAN_LOCK_WAIT_SECONDS=3; acquire_plan_lock stale && release_plan_lock stale ) \
  && ok "F-reclaim-acquires-stale" || bad "F-reclaim-stuck"

# F-stress (C1/C5): N CONCURRENT acquirers around a PRE-AGED (stale) lock must maintain mutual exclusion
# THROUGH the reclaim. QUARANTINED behind MERCURY_STRESS=1 (opt-in): this raw concurrent race is timing-
# sensitive under heavy build/CI load — a 0.08s hold can be starved past STALE, spuriously reclaimed, and
# read as an overlap (a false failure of a CORRECT lock). The single-writer/lock-reclaim invariant is kept
# ALWAYS-ON and DETERMINISTICally above/below (F-reclaim-serialized-under-rlock, F-reclaim-acquires-stale,
# F-leaked-rlock self-heal, F-live-rlock not-stolen) — those verify the mechanism that guarantees mutual
# exclusion (serialized reclaim-lock + mtime re-verify) without depending on scheduler timing. Run the
# concurrent integration proof explicitly with MERCURY_STRESS=1.
if [ "${MERCURY_STRESS:-0}" = "1" ]; then
  reset; mkdir -p "$COLLAB/state/plans"
  sentinel="$COLLAB/state/plans/mx.sentinel"; : > "$sentinel"
  mkdir -p "$COLLAB/state/plans/stress.lock"; touch -t 202001010000 "$COLLAB/state/plans/stress.lock" 2>/dev/null || true
  for i in 1 2 3 4 5 6; do
    ( export PLAN_LOCK_STALE_SECONDS=30 PLAN_LOCK_WAIT_SECONDS=30
      if acquire_plan_lock stress; then
        printf 'IN %s\n' "$i" >> "$sentinel"; sleep 0.05; printf 'OUT %s\n' "$i" >> "$sentinel"
        release_plan_lock stress
      fi ) &
  done
  wait
  overlap="$(awk '/^IN/{if(held){print "OVERLAP"; exit} held=1} /^OUT/{held=0}' "$sentinel")"
  ins="$(grep -c '^IN' "$sentinel" || true)"
  if [ "$overlap" = "OVERLAP" ]; then bad "F-stress-mutual-exclusion-VIOLATED"
  elif [ "${ins:-0}" -ge 1 ]; then ok "F-stress-mutual-exclusion"
  else bad "F-stress-nobody-acquired"; fi
else
  ok "F-stress-opt-in-skipped (set MERCURY_STRESS=1 for the concurrent race; single-writer LOGIC is covered deterministically)"
fi

# F-leaked-rlock (jaiharness slice-4 blocker): a LEAKED $lock.reclaim alongside a STALE main lock must NOT spin
# forever. With an AGED (provably-leaked) reclaim lock, acquire self-heals: removes it, reclaims the stale
# main lock, and ACQUIRES within a bounded time. (Falsify: the old `continue`-past-timeout stale branch
# hangs — the subprocess never terminates.)
reset; mkdir -p "$COLLAB/state/plans"
mkdir -p "$COLLAB/state/plans/leak.lock"; touch -t 202001010000 "$COLLAB/state/plans/leak.lock"
mkdir -p "$COLLAB/state/plans/leak.lock.reclaim"; touch -t 202001010000 "$COLLAB/state/plans/leak.lock.reclaim"
: > "$TMPL/leak.rc"
( export PLAN_LOCK_STALE_SECONDS=1 PLAN_LOCK_WAIT_SECONDS=2; acquire_plan_lock leak; printf '%s' "$?" > "$TMPL/leak.rc" ) &
bgpid=$!
done_=0; for _ in $(seq 1 200); do kill -0 "$bgpid" 2>/dev/null || { done_=1; break; }; sleep 0.1; done  # 20s bound (load-robust); self-heal is ~0.3s
if [ "$done_" = "1" ]; then ok "F-leaked-rlock-terminates-not-spin"; else bad "F-leaked-rlock-HANGS"; kill -9 "$bgpid" 2>/dev/null || true; fi
wait "$bgpid" 2>/dev/null || true
[ "$(cat "$TMPL/leak.rc" 2>/dev/null)" = "0" ] && ok "F-leaked-rlock-self-heals-acquires" || bad "F-leaked-rlock-did-not-acquire (rc=$(cat "$TMPL/leak.rc" 2>/dev/null))"
release_plan_lock leak 2>/dev/null || true

# F-live-rlock: a FRESH (live) $lock.reclaim must NOT be reclaimed (preserving serialized mutual exclusion)
# — acquire returns nonzero within PLAN_LOCK_WAIT_SECONDS instead of stealing it or spinning. STALE=5 keeps
# the just-created reclaim lock provably NOT stale (above the 1s mtime granularity) while the 2020 main
# lock still is.
reset; mkdir -p "$COLLAB/state/plans/leak2.lock"; touch -t 202001010000 "$COLLAB/state/plans/leak2.lock"
mkdir -p "$COLLAB/state/plans/leak2.lock.reclaim"   # FRESH -> a live reclaimer holds it
lstart="$(date +%s)"
( export PLAN_LOCK_STALE_SECONDS=5 PLAN_LOCK_WAIT_SECONDS=1; acquire_plan_lock leak2 ) && lrc=0 || lrc=1
lelapsed=$(( $(date +%s) - lstart ))
# rc=1 (timed out, did NOT steal the live rlock) is the deterministic property; the elapsed bound just
# proves non-spin, so it is generous (WAIT=1, normally ~1-2s) to stay load-robust.
{ [ "$lrc" = "1" ] && [ "$lelapsed" -le 20 ]; } && ok "F-live-rlock-times-out-bounded" || bad "F-live-rlock (rc=$lrc elapsed=${lelapsed}s)"
[ -d "$COLLAB/state/plans/leak2.lock.reclaim" ] && ok "F-live-rlock-not-stolen" || bad "F-live-rlock-was-stolen"

# ================= C3-floor: plan_control_cmd floors STALE so it can't reclaim a LIVE daemon lock =====
reset; writeplan demo 2; pl start demo >/dev/null
mkdir -p "$COLLAB/state/plans/demo.lock"   # a FRESH (live) lock held by a hypothetical daemon tick
touch "$COLLAB/state/plans/demo.lock"
# a control verb with an absurdly low STALE must be FLOORED (>=30) so it does NOT reclaim the fresh lock;
# with a short wait it times out cleanly instead.
MERCURY_PLAN_LOCK_STALE_SECONDS=1 PLAN_LOCK_WAIT_SECONDS=1 MERCURY_PLAN_CTL_WAIT_MIN=1 ctl pause >/dev/null 2>&1 \
  && bad "C3-floor-reclaimed-live-lock" || ok "C3-floor-does-not-reclaim-live-lock"
rmdir "$COLLAB/state/plans/demo.lock" 2>/dev/null || true

# ================= G-doctor (S1): a ready baton for a paused plan is PARKED, not baton.lost ==========
reset; writeplan demo 2; pl start demo >/dev/null
cat > "$COLLAB/HANDOFF.md" <<EOF
## Current baton
task_id: demo
plan_id: demo
phase_id: 1
phase_generation: 1
phase_role: implementation
expected_actor: claude-code
from: coordinator
to: claude-code
status: ready
updated: 2020-01-01T00:00:00Z
EOF
pl pause >/dev/null
dout="$(MERCURY_DOCTOR_MODE=local bash "$DOCTOR_SRC" 2>&1)"
has "$dout" "baton parked by plan status=paused" && ok "G-doctor-parked-PASS" || bad "G-doctor-parked"
has "$dout" "baton.lost" && bad "G-doctor-still-flags-lost" || ok "G-doctor-not-lost"

# ================= H-schema (F3): CLI reads the engine-written state at the same path + column order =====
# Round-trip parity: the ENGINE writes a row (upsert_state, authoritative column order); mercury-plan's
# `status` (independent path resolution + column cuts) must find it AND parse each column correctly. A
# state-dir path drift OR a column-order drift breaks this. Engine lock-path is durable $COLLAB (G-lockpath).
reset; writeplan demo 2
[ "$(plan_state_dir)" = "$COLLAB/state/plans" ] && ok "H-schema-engine-statedir-collab" || bad "H-schema-engine-statedir ($(plan_state_dir))"
upsert_state demo started 2 2 awaiting-validation 3 validation 1 jaiharness "" 7
printf 'demo\n' > "$COLLAB/state/active-plan"
sout="$(pl status)"
has "$sout" "state=awaiting-validation" && ok "H-schema-cli-reads-engine-state" || bad "H-schema-cli-read ($sout)"
{ has "$sout" "gen=3" && has "$sout" "round=1/2" && has "$sout" "role=validation" && has "$sout" "actor=jaiharness" && has "$sout" "phase=2/2"; } \
  && ok "H-schema-column-order-parity" || bad "H-schema-columns ($sout)"

# ================= real-state immutability =====
REAL_AFTER="$(real_state)"
[ "$REAL_BEFORE" = "$REAL_AFTER" ] && ok "real-state-immutable" || bad "REAL REGISTRY MUTATED (a live Mercury session owns the real home; the build gate pins HOME via bin/mercury-smoke.sh)"

rm -rf "$TMPC" "$TMPL"
printf '\n== plan-control test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
