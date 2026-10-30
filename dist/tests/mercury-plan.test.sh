#!/usr/bin/env bash
# SHIPPED generic test of the plan schema + read-only CLI (20260703 slice 2). Fully self-pinning to a
# temp fresh-install workspace; resolves bin relative to itself so it runs from the frozen/exported tree.
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
PLAN_BIN="${MERCURY_PLAN_BIN:-$SELF_DIR/../bin/mercury-plan}"
SRC_ROOT="$(cd "$SELF_DIR/.." && pwd)"
[ -x "$PLAN_BIN" ] || { printf 'FAIL mercury-plan not found/executable at %s\n' "$PLAN_BIN"; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }
# capture-then-glob match (no pipe -> no grep -q SIGPIPE under pipefail)
has() { case "$2" in *"$1"*) return 0 ;; *) return 1 ;; esac; }

TMP="$(mktemp -d)"; export HOME="$TMP/home"; mkdir -p "$HOME"
export MERCURY_HOME="$TMP/ws" MERCURY_COLLAB="$TMP/ws" MERCURY_SOURCE_ROOT="$SRC_ROOT"
mkdir -p "$MERCURY_HOME"
plan() { "$PLAN_BIN" "$@"; }

# list on a fresh install: none
has "PLANS none" "$(plan list 2>&1)" && ok "list-empty" || bad "list-empty"

# init + list + validate + show
plan init 20260703-alpha --title "Alpha" >/dev/null 2>&1 && ok "init" || bad "init"
[ -f "$MERCURY_HOME/plans/20260703-alpha.md" ] && ok "init-wrote-file" || bad "init-wrote-file"
has "id=20260703-alpha" "$(plan list 2>&1)" && ok "list-shows-plan" || bad "list-shows-plan"
has "PLAN_VALID " "$(plan validate 20260703-alpha 2>&1)" && ok "validate-template-ok" || bad "validate-template-ok"
has "PHASE 1 " "$(plan show 20260703-alpha 2>&1)" && ok "show-phases" || bad "show-phases"

# init refuses duplicates + bad ids
plan init 20260703-alpha >/dev/null 2>&1 && bad "init-dup-allowed" || ok "init-dup-refused"
plan init "../escape" >/dev/null 2>&1 && bad "init-traversal-allowed" || ok "init-traversal-refused"
plan init "bad id" >/dev/null 2>&1 && bad "init-space-allowed" || ok "init-space-refused"

# validate falsifiers: hand-craft malformed plans and prove validate FAILS each
mkdir -p "$MERCURY_HOME/plans"
mk() { printf '%s\n' "$2" > "$MERCURY_HOME/plans/$1.md"; }

mk badid "plan_id: WRONGID
autonomy: off
## Phase 1
phase_id: 1
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: 3"
plan validate badid >/dev/null 2>&1 && bad "validate-catches-id-mismatch" || ok "validate-catches-id-mismatch"

mk sameagent "plan_id: sameagent
autonomy: off
## Phase 1
phase_id: 1
implementer: jaiharness
validator: jaiharness
acceptance: x
max_revision_rounds: 3"
plan validate sameagent >/dev/null 2>&1 && bad "validate-catches-same-agent" || ok "validate-catches-same-agent"

mk nonseq "plan_id: nonseq
autonomy: off
## Phase 1
phase_id: 1
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: 3
## Phase 2
phase_id: 5
implementer: claude-code
validator: jaiharness
acceptance: y
max_revision_rounds: 3"
plan validate nonseq >/dev/null 2>&1 && bad "validate-catches-nonsequential" || ok "validate-catches-nonsequential"

mk emptyaccept "plan_id: emptyaccept
autonomy: off
## Phase 1
phase_id: 1
implementer: claude-code
validator: jaiharness
acceptance:
max_revision_rounds: 3"
plan validate emptyaccept >/dev/null 2>&1 && bad "validate-catches-empty-acceptance" || ok "validate-catches-empty-acceptance"

mk badautonomy "plan_id: badautonomy
autonomy: maybe
## Phase 1
phase_id: 1
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: 3"
plan validate badautonomy >/dev/null 2>&1 && bad "validate-catches-bad-autonomy" || ok "validate-catches-bad-autonomy"

mk badagent "plan_id: badagent
autonomy: off
## Phase 1
phase_id: 1
implementer: gpt-5
validator: jaiharness
acceptance: x
max_revision_rounds: 3"
plan validate badagent >/dev/null 2>&1 && bad "validate-catches-bad-agent" || ok "validate-catches-bad-agent"

mk badrounds "plan_id: badrounds
autonomy: off
## Phase 1
phase_id: 1
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: lots"
plan validate badrounds >/dev/null 2>&1 && bad "validate-catches-bad-rounds" || ok "validate-catches-bad-rounds"

# validation_artifact (slice-3 B1): optional, but a declared path must be safe+relative (the walker gates
# `done` on this file under the workspace, so absolute / traversing paths are malformed).
# These three plans are otherwise WELL-FORMED, so the ONLY validity difference is the artifact path —
# making the safety check genuinely load-bearing (the negatives fail solely on the artifact).
mk absartifact "plan_id: absartifact
autonomy: off
## Phase 1
phase_id: 1
title: T
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: 3
validation_artifact: /etc/passwd"
plan validate absartifact >/dev/null 2>&1 && bad "validate-catches-absolute-artifact" || ok "validate-catches-absolute-artifact"

mk travartifact "plan_id: travartifact
autonomy: off
## Phase 1
phase_id: 1
title: T
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: 3
validation_artifact: ../../escape.md"
plan validate travartifact >/dev/null 2>&1 && bad "validate-catches-traversal-artifact" || ok "validate-catches-traversal-artifact"

# positive control: a SAFE relative validation_artifact validates (proves the check isn't just rejecting all).
mk okartifact "plan_id: okartifact
autonomy: off
## Phase 1
phase_id: 1
title: T
implementer: claude-code
validator: jaiharness
acceptance: x
max_revision_rounds: 3
validation_artifact: reviews/okartifact-p1.md"
has "PLAN_VALID " "$(plan validate okartifact 2>&1)" && ok "validate-accepts-safe-artifact" || bad "validate-accepts-safe-artifact"

# show/validate on a missing plan errors (not a crash)
plan show ghost >/dev/null 2>&1 && bad "show-missing-ok" || ok "show-missing-errors"

# B1 (isolation): init substitution is LITERAL + ATOMIC. sed metacharacters in a title round-trip verbatim;
# a plan id literally "TITLE" does not collide with the title placeholder.
plan init p-amp --title 'A&B' >/dev/null 2>&1
has "title: A&B" "$(cat "$MERCURY_HOME/plans/p-amp.md" 2>/dev/null)" && ok "init-title-ampersand-literal" || bad "init-title-ampersand-literal"
plan init p-pipe --title 'A|B' >/dev/null 2>&1
has "title: A|B" "$(cat "$MERCURY_HOME/plans/p-pipe.md" 2>/dev/null)" && ok "init-title-pipe-literal" || bad "init-title-pipe-literal"
plan init TITLE --title Renamed >/dev/null 2>&1
has "plan_id: TITLE" "$(cat "$MERCURY_HOME/plans/TITLE.md" 2>/dev/null)" && ok "init-id-TITLE-no-collision" || bad "init-id-TITLE-no-collision"
plan validate TITLE >/dev/null 2>&1 && ok "init-id-TITLE-validates" || bad "init-id-TITLE-validates"

# B2 (isolation): an empty/missing field must not shift later fields. A phase missing `title` yields an
# EXPLICIT empty-title error (not a field-shifted false error), and validate still fails.
mk notitle "plan_id: notitle
autonomy: off
## Phase 1
phase_id: 1
implementer: claude-code
validator: jaiharness
acceptance: done
max_revision_rounds: 3"
notitle_out="$(plan validate notitle 2>&1)"
has "has empty title" "$notitle_out" && ok "validate-missing-title-explicit" || bad "validate-missing-title-explicit"
has "not claude-code|jaiharness" "$notitle_out" && bad "validate-missing-title-field-shift" || ok "validate-missing-title-no-shift"

# B3 (isolation): mercury-doctor must WARN (not PASS) on a malformed/traversing active-plan pointer.
DOCTOR_BIN="$SELF_DIR/../bin/mercury-doctor"
if [ -x "$DOCTOR_BIN" ]; then
  mkdir -p "$MERCURY_HOME/state"
  printf '../HANDOFF\n' > "$MERCURY_HOME/state/active-plan"
  # Force LOCAL doctor mode: DOCTOR_MODE defaults to generic (where check_plans does not run); the
  # plan surface is a local-profile check.
  d_out="$(MERCURY_DOCTOR_MODE=local bash "$DOCTOR_BIN" 2>&1 || true)"
  has "malformed/unsafe" "$d_out" && ok "doctor-warns-traversal-pointer" || bad "doctor-warns-traversal-pointer"
  rm -f "$MERCURY_HOME/state/active-plan"
else
  ok "doctor-warns-traversal-pointer (doctor not present; skipped)"
fi

rm -rf "$TMP"
printf '\n== mercury-plan shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
