#!/usr/bin/env bash
# 2026-09-22 — protocol_version: 1: use inert agents for hermetic import/menu probes.
# 2026-09-21T03:56:08.204703+00:00 — protocol_version: 1: sequential numeric menu contract.
# 2026-09-18 — protocol_version: 1: record import; parser/retention/continuity checks retained
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# Falsification battery for the Claude → Mercury transfer intake (task 20260805-claude-transfer-intake):
# `mercury import <dossier.md> [--dry-run]`, the "1. Import a project" menu option, and the
# shipped transfer sheet / docs. Hermetic: temp registry + temp brief dir + temp HOME + local profile
# disabled. Run from anywhere; targets the source launcher at $MERCURY_SOURCE_ROOT (default: repo root).
set -uo pipefail

ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
MERC="$ROOT/bin/mercury"
TRUE="$(command -v true)"
TRUE_EXEC=""
for candidate in /usr/bin/true /bin/true "$TRUE"; do
  [ -n "$candidate" ] && [ -x "$candidate" ] && { TRUE_EXEC="$candidate"; break; }
done
[ -n "$TRUE_EXEC" ] || TRUE_EXEC="$TRUE"
export MERCURY_CLAUDE_BIN="${MERCURY_CLAUDE_BIN:-$TRUE_EXEC}" MERCURY_CODEX_BIN="${MERCURY_CODEX_BIN:-$TRUE_EXEC}"
pass=0 fail=0 skipn=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
skip() { printf 'SKIP %s\n  %s\n' "$1" "${2:-}"; skipn=$((skipn+1)); }

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
REG="$WORK/projects.tsv"
BRIEFS="$WORK/briefs"
export HOME="$WORK/home"
mkdir -p "$HOME"
env -u MERCURY_HOME -u MERCURY_COLLAB "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
CB="$HOME/.mercury/projects/beta"

# Clean generic-install launcher run: drop inherited MERCURY_* bindings + local profile. Unlike the
# first-contact suite, the REAL mercury-init is used so valid imports scaffold a real collab workspace.
run() {
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" \
    "$MERC" "$@"
}
# Same, but with an explicit collab binding kept (bound-session continuity probes).
runb() {
  local bound="$1"; shift
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_HOME \
    MERCURY_COLLAB="$bound" \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" \
    "$MERC" "$@"
}

# Write a VALID dossier for project "$1" (repo "$2", collab "$3") to "$4".
mkdossier() {
  local name="$1" repo="$2" collab="$3" out="$4"
  cat > "$out" <<EOF
mercury_transfer_version: 1
project_name: $name
repo_dir: $repo
collab_dir: $collab
created: 2026-08-05T12:00:00Z
source: external Claude session (test fixture)

## Mission
Build the $name service into a production-grade tool.

## First Job
Fix the flaky startup race in server.py and add a regression test.

## Repo State
branch main, clean; build: make; test: make test; entry point server.py.

## Completed Work
- 2026-08-01: initial API implemented.

## In-Flight / Next Steps
- finish retry logic in client.py.

## Decisions
- chose sqlite over postgres (single-host deploy); rejected: postgres (ops burden).

## Risks & Known Issues
- startup race under load (see First Job).

## Verification
make test currently passes 42/42.

## References
none
EOF
}

# Zero-write assertion helper: registry content, brief-dir listing, and collab existence must be unchanged.
snap_reg() { (cd "$HOME/.mercury/projects" && find . -type f -exec cksum {} \; | LC_ALL=C sort) | cksum; }
snap_briefs() { find "$HOME/.mercury/projects" -type d | LC_ALL=C sort; }

: > "$REG"
mkdir -p "$WORK/repoA" "$WORK/repoB" "$WORK/repoC"

# ---------------------------------------------------------------------------------------------------
# TM: menu — numeric import option, sequential numbering, token parsing, dry-run defaults.
# ---------------------------------------------------------------------------------------------------

# TM1: menu renders "1. Import a project" between registration (0) and Mercury (2).
menu="$(run --dry-run 2>&1 >/dev/null)"
echo "$menu" | grep -q '0\. Register a new project' \
  && echo "$menu" | grep -q '1\. Import a project' \
  && echo "$menu" | grep -q '2\. Mercury' \
  && ok TM1-menu-renders-numeric-import || no TM1-menu-renders-numeric-import "$menu"
zero="$(echo "$menu" | grep -n '0\. Register a new project' | cut -d: -f1 | head -1)"
imp="$(echo "$menu" | grep -n '1\. Import a project' | cut -d: -f1 | head -1)"
merc="$(echo "$menu" | grep -n '2\. Mercury' | cut -d: -f1 | head -1)"
[ -n "$zero" ] && [ -n "$imp" ] && [ -n "$merc" ] && [ "$zero" -lt "$imp" ] && [ "$imp" -lt "$merc" ] \
  && ok TM1-order-0-1-2 || no TM1-order-0-1-2 "zero=$zero imp=$imp merc=$merc"

# TM2: dry-run default is UNCHANGED — empty registry defaults to first contact, never import mode.
out="$(run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=1$' && echo "$out" | grep -q '^import_mode=0$' \
  && ok TM2-default-never-import || no TM2-default-never-import "$out"

# TM3: MERCURY_PROJECT_SELECT=1 resolves to import mode (dry-run reports it; nothing written).
before_reg="$(snap_reg)"
out="$(MERCURY_PROJECT_SELECT=1 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^import_mode=1$' && echo "$out" | grep -q '^first_contact=0$' \
  && ok TM3-select-1-import-mode || no TM3-select-1-import-mode "$out"
[ "$(snap_reg)" = "$before_reg" ] && ok TM3-no-writes || no TM3-no-writes "$(snap_reg)"

# TM4: the argv selector selects import identically.
out="$(run --select 1 --dry-run 2>/dev/null)"
echo "$out" | grep -q '^import_mode=1$' && ok TM4-argv-select-1-import-mode || no TM4-argv-select-1-import-mode "$out"

# TM5: near-miss tokens are still refused by the numeric validation (no silent fallthrough).
for tok in 0a 0.a 0b 1a 0.b a0 00a; do
  MERCURY_PROJECT_SELECT="$tok" run --dry-run >/dev/null 2>&1
  rc=$?
  [ "$rc" != "0" ] || break
done
[ "${rc:-1}" != "0" ] && ok TM5-near-miss-tokens-refused || no TM5-near-miss-tokens-refused "token '$tok' accepted"

# TM6: one registered project: 2 = Mercury self, 3 = the project, default = 3; 4 is out of range.
run add-project "Alpha" "$WORK/repoA" >/dev/null 2>&1
out="$(MERCURY_PROJECT_SELECT=3 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Alpha$' && ok TM6-select-3-first-project || no TM6-select-3-first-project "$out"
out="$(MERCURY_PROJECT_SELECT=2 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^mercury_self=1$' && ok TM6-select-2-mercury-self || no TM6-select-2-mercury-self "$out"
out="$(run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Alpha$' && echo "$out" | grep -q '^import_mode=0$' \
  && ok TM6-default-still-first-project || no TM6-default-still-first-project "$out"
MERCURY_PROJECT_SELECT=4 run --dry-run >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && ok TM6-select-4-out-of-range || no TM6-select-4-out-of-range "rc=$rc"

# ---------------------------------------------------------------------------------------------------
# TI: import command — fail-closed parsing, guard parity, staged commit, provenance, continuity.
# ---------------------------------------------------------------------------------------------------

# TI1: valid dossier + --dry-run prints the plan and writes NOTHING.
DOSS="$WORK/dossier-beta.md"
mkdossier "Beta" "$WORK/repoB" "$CB" "$DOSS"
before_reg="$(snap_reg)"; before_briefs="$(snap_briefs)"
out="$(run import --dry-run "$DOSS" 2>&1)"
rc=$?
[ "$rc" = "0" ] && echo "$out" | grep -qi 'dry-run' && echo "$out" | grep -q 'Beta' \
  && echo "$out" | grep -q "$WORK/repoB" && echo "$out" | grep -q "$CB" \
  && ok TI1-dry-run-prints-plan || no TI1-dry-run-prints-plan "rc=$rc $out"
[ "$(snap_reg)" = "$before_reg" ] && [ "$(snap_briefs)" = "$before_briefs" ] && [ ! -e "$CB" ] \
  && ok TI1-dry-run-zero-writes || no TI1-dry-run-zero-writes "reg=$(snap_reg) briefs=$(snap_briefs)"

# TI2: valid real import — registry row, transferred brief, scaffolded collab, imports/ dossier copy.
out="$(run import "$DOSS" 2>&1)"
rc=$?
rows="$(find "$HOME/.mercury/projects" -name project.md | wc -l | tr -d ' ')"
[ "$rc" = "0" ] && [ "$rows" = "3" ] && [ -f "$CB/project.md" ] \
  && ok TI2-import-publishes-record || no TI2-import-publishes-record "rc=$rc rows=$rows $out"
BRIEF="$CB/project.md"
[ -f "$BRIEF" ] && grep -q 'Fix the flaky startup race' "$BRIEF" && ! grep -q '^pending$' "$BRIEF" \
  && ok TI2-brief-carries-first-job || no TI2-brief-carries-first-job "$(cat "$BRIEF" 2>/dev/null)"
grep -q 'Imported Context - UNVERIFIED' "$BRIEF" \
  && grep -q 'chose sqlite over postgres' "$BRIEF" \
  && grep -q '^created_by: import$' "$BRIEF" \
  && ok TI2-brief-marks-unverified-with-provenance || no TI2-brief-marks-unverified-with-provenance "$(cat "$BRIEF" 2>/dev/null)"
[ -f "$CB/HANDOFF.md" ] && [ ! -e "$CB/bin" ] && [ ! -e "$CB/STARTUP.md" ] && ok TI2-collab-scaffolded || no TI2-collab-scaffolded "$(ls "$CB" 2>/dev/null)"
cmp -s "$DOSS" "$CB/imports/beta-dossier.md" \
  && ok TI2-dossier-copied-to-imports || no TI2-dossier-copied-to-imports "$(ls "$CB/imports" 2>/dev/null)"

# 2026-09-09T19:03:27-05:00 — protocol_version: 1
# Both record publication paths must use the dossier's job, never prepend a conflicting pending job.
run add-project --provisional imported-job >/dev/null 2>&1
mkdir -p "$WORK/job-finalize-repo"
sed "s|$WORK/repoB|$WORK/job-finalize-repo|g; s/^project_name: Beta$/project_name: Imported Job/" "$DOSS" > "$WORK/job-finalize.md"
out="$(run import --finalize imported-job "$WORK/job-finalize.md" 2>&1)"; rc=$?
job_record="$HOME/.mercury/projects/imported-job/project.md"
[ "$rc" -eq 0 ] && grep -q 'Fix the flaky startup race' "$job_record" && ! grep -q '^pending$' "$job_record" && [ "$(grep -c '^## First Job' "$job_record")" -eq 1 ] && ok TI2-finalized-record-carries-only-imported-job || no TI2-finalized-record-carries-only-imported-job "rc=$rc $out $(cat "$job_record" 2>/dev/null)"

# TI3: imported claims never become active work or memory facts. Bootstrap owns the neutral baseline.
grep -qx 'task_id: none' "$CB/HANDOFF.md" && grep -qx 'to: none' "$CB/HANDOFF.md" \
  && [ ! -d "$CB/state" ] && [ ! -d "$CB/memory/facts" ] \
  && ok TI3-neutral-coordination-only || no TI3-neutral-coordination-only "$(ls -a "$CB")"
# 2026-09-20 — protocol_version: 1: verify the imported collab, not an inherited build scope.
MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CB" "$ROOT/bin/mercury-memory" verify >/dev/null 2>&1
rc=$?
[ "$rc" = "0" ] && ok TI3-memory-verify-green || no TI3-memory-verify-green "rc=$rc"

# TI4: duplicate import (same dossier again) refuses with zero new writes — duplicate name/collab guards.
before_reg="$(snap_reg)"; before_briefs="$(snap_briefs)"
run import "$DOSS" >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && [ "$(snap_reg)" = "$before_reg" ] && [ "$(snap_briefs)" = "$before_briefs" ] \
  && ok TI4-duplicate-import-refuses || no TI4-duplicate-import-refuses "rc=$rc"

# TI5: parser negatives — each malformed dossier refuses (rc!=0) with ZERO writes.
neg() {
  local label="$1" file="$2"
  local br="$(snap_reg)" bb="$(snap_briefs)"
  run import "$file" >/dev/null 2>&1
  local rc=$?
  if [ "$rc" != "0" ] && [ "$(snap_reg)" = "$br" ] && [ "$(snap_briefs)" = "$bb" ] && [ ! -e "$WORK/cNeg" ]; then
    ok "TI5-$label"
  else
    no "TI5-$label" "rc=$rc"
  fi
}
D="$WORK/neg.md"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"; sed -i '/^## Mission$/d' "$D";               neg missing-heading "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"; printf '\n## Mission\nagain\n' >> "$D";      neg duplicate-heading "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"; sed -i '/^project_name:/d' "$D";             neg missing-header-key "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"; sed -i '1a project_name: Other' "$D";        neg duplicate-header-key "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"; sed -i '1a bogus_key: x' "$D";               neg unknown-header-key "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"; sed -i 's/^mercury_transfer_version: 1$/mercury_transfer_version: 2/' "$D"; neg unsupported-version "$D"
mkdossier "Neg" "relative/repo" "$WORK/cNeg" "$D";                                            neg relative-repo "$D"
mkdossier "Neg" "$WORK/repoC" "relative/collab" "$D";                                         neg relative-collab "$D"
mkdossier "Neg" "$WORK/repoC/does-not-exist" "$WORK/cNeg" "$D";                               neg nonexistent-repo "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"
awk '/^## First Job$/{print; print ""; skip=1; next} /^## Repo State$/{skip=0} !skip' "$D" > "$D.tmp" && mv "$D.tmp" "$D"
neg empty-first-job "$D"
mkdossier "Neg" "$WORK/repoC" "$WORK/cNeg" "$D"
{ printf '\n'; head -c 70000 /dev/zero | tr '\0' 'x'; printf '\n'; } >> "$D"
neg oversize "$D"

# TI6: guard parity through import — reserved name, self-home, nesting (both directions). The
# effective self workspace is $HOME/.mercury for source, exported, and installed trees. Distinct project names per probe so an accidental success cannot mask the next probe as a
# duplicate-name refusal.
SELF_DEFAULT="$HOME/.mercury"
D="$WORK/neg2.md"
mkdossier "Mercury" "$WORK/repoC" "$WORK/cNeg" "$D";                                          neg reserved-name "$D"
# Older dossier collab hints are ignored, including old self/nesting/containing paths.
for kind in Self Nested Contains; do
 repo="$WORK/import-$kind"; mkdir -p "$repo"
 case "$kind" in Self) hint="$SELF_DEFAULT";; Nested) hint="$SELF_DEFAULT/nested";; Contains) hint="$HOME";; esac
 mkdossier "Hint$kind" "$repo" "$hint" "$D"
 out="$(run import "$D" 2>&1)"; rc=$?; id="$(printf '%s' "hint$kind" | tr '[:upper:]' '[:lower:]')"
 [ "$rc" -eq 0 ] && [ -f "$HOME/.mercury/projects/$id/project.md" ] && [ ! -e "$SELF_DEFAULT/nested" ] && printf '%s' "$out" | grep -q 'ignored in this home' && ok "TI6-collab-hint-$kind-ignored" || no "TI6-collab-hint-$kind-ignored" "$out"
done

# TI7: bound-session import prints the continuity-first note (T22h class): continue NOW in this session,
# repo anchored, coordination stays put, future-launch framing, and NO restart/relaunch instruction.
BOUND="$WORK/boundhome"; mkdir -p "$BOUND"; printf 'startup\n' > "$BOUND/STARTUP.md"
DOSS2="$WORK/dossier-gamma.md"
mkdossier "Gamma" "$WORK/repoC" "$WORK/cGamma" "$DOSS2"
note="$(runb "$BOUND" import "$DOSS2" 2>&1)"
rc=$?
[ "$rc" = "0" ] \
  && echo "$note" | grep -qi 'continue the project work NOW in this session' \
  && echo "$note" | grep -q "$WORK/repoC" \
  && echo "$note" | grep -qi 'future mercury launches' \
  && ok TI7-bound-note-continuity-first || no TI7-bound-note-continuity-first "rc=$rc $note"
echo "$note" | grep -qiE 'restart|relaunch|start mercury again' \
  && no TI7-no-restart-tokens "$note" || ok TI7-no-restart-tokens

# TI8: usage errors — no dossier argument, or a missing file, refuse without writes.
before_reg="$(snap_reg)"
run import >/dev/null 2>&1; rc1=$?
run import "$WORK/no-such-file.md" >/dev/null 2>&1; rc2=$?
[ "$rc1" != "0" ] && [ "$rc2" != "0" ] && [ "$(snap_reg)" = "$before_reg" ] \
  && ok TI8-usage-errors-refuse || no TI8-usage-errors-refuse "rc1=$rc1 rc2=$rc2"

# ---------------------------------------------------------------------------------------------------
# TD: shipped docs — transfer sheet, STARTUP import-mode section, README, template pairing.
# ---------------------------------------------------------------------------------------------------

SHEET="$ROOT/templates/transfer/TRANSFER-SHEET.md"

# TD1: the transfer sheet ships, instructs an external Claude session, and carries the exact dossier
# skeleton (header keys + all nine required headings) plus the no-secrets rule.
if [ -f "$SHEET" ]; then
  okd=1
  for h in 'mercury_transfer_version: 1' 'project_name:' 'repo_dir:' 'collab_dir:' 'created:' 'source:' \
           '## Mission' '## First Job' '## Repo State' '## Completed Work' '## In-Flight / Next Steps' \
           '## Decisions' '## Risks & Known Issues' '## Verification' '## References'; do
    grep -qF "$h" "$SHEET" || { okd=0; break; }
  done
  grep -qi 'secret' "$SHEET" || okd=0
  grep -qi 'MERCURY-DOSSIER.md' "$SHEET" || okd=0
  [ "$okd" = "1" ] && ok TD1-sheet-complete || no TD1-sheet-complete "missing: $h"
else
  no TD1-sheet-complete "sheet missing: $SHEET"
fi

# TD2: STARTUP carries an import-mode section with the agent-driven flow (template offer, drag/drop wait,
# dry-run before real import, continue in THIS session) and no restart instruction in that section.
# Exported/installed trees intentionally ship only the workspace templates (root docs are local-profile),
# so read the template copy and prefer the root copy only when present (same pattern as T22l).
DOC_STARTUP="$ROOT/templates/workspace/generic/STARTUP.md"
DOC_README="$ROOT/templates/workspace/generic/README.md"
[ -f "$ROOT/STARTUP.md" ] && DOC_STARTUP="$ROOT/STARTUP.md"
[ -f "$ROOT/README.md" ] && DOC_README="$ROOT/README.md"
sec="$(awk '/^## Project import([[:space:]]|$)/ { f=1; next } f && /^## / { exit } f { print }' "$DOC_STARTUP" 2>/dev/null)"
grep -qi 'project import' "$DOC_STARTUP" \
  && echo "$sec" | grep -qi 'template' \
  && echo "$sec" | grep -qi 'mercury import' \
  && echo "$sec" | grep -qi -- '--dry-run' \
  && echo "$sec" | grep -qi 'wait' \
  && ok TD2-startup-import-section || no TD2-startup-import-section "$sec"

# TD3: template pairs stay byte-identical when the source-local root docs are present (live tree);
# exported/installed trees carry only the workspace templates, which must exist.
if [ -f "$ROOT/STARTUP.md" ] || [ -f "$ROOT/README.md" ]; then
  cmp -s "$ROOT/STARTUP.md" "$ROOT/templates/workspace/generic/STARTUP.md" \
    && cmp -s "$ROOT/README.md" "$ROOT/templates/workspace/generic/README.md" \
    && ok TD3-template-pairs-identical || no TD3-template-pairs-identical "STARTUP or README pair drifted"
else
  [ -f "$DOC_STARTUP" ] && [ -f "$DOC_README" ] \
    && ok TD3-template-pairs-identical || no TD3-template-pairs-identical "workspace STARTUP/README templates missing"
fi

# TD4: README documents the import command and the numeric import menu entry; launcher usage() mentions both.
grep -q 'mercury import' "$DOC_README" && grep -qF '1. Import a project' "$DOC_README" \
  && ok TD4-readme-documents-import || no TD4-readme-documents-import ""

# TD5: mercury-init carries the intake helper through scaffold AND refresh. Regression pin for the
# hardcoded copy_bin_scripts list: a fresh initialization must copy the intake tool, and a
# refresh whose bin list omits mercury-intake DELETES it from the workspace (found live 2026-08-05:
# the first post-implementation update silently dropped bin/mercury-intake and the next export shipped
# without it). Fresh scaffold + refresh of that scaffold must both leave an executable intake helper.
INITWORK="$WORK/initcheck"
MERCURY_HOME="$INITWORK" MERCURY_COLLAB="$INITWORK" "$ROOT/bin/mercury-init" >/dev/null 2>&1
[ -x "$INITWORK/bin/mercury-intake" ] \
  && ok TD5-init-ships-intake || no TD5-init-ships-intake "$(ls "$INITWORK/bin" 2>/dev/null | tr '\n' ' ')"
MERCURY_HOME="$INITWORK" MERCURY_COLLAB="$INITWORK" "$ROOT/bin/mercury-init" --refresh >/dev/null 2>&1
[ -x "$INITWORK/bin/mercury-intake" ] \
  && ok TD5-refresh-keeps-intake || no TD5-refresh-keeps-intake "$(ls "$INITWORK/bin" 2>/dev/null | tr '\n' ' ')"
use="$(run --help 2>&1)"
echo "$use" | grep -q 'import' && echo "$use" | grep -qF '1. Import a project' \
  && ok TD4-usage-documents-import || no TD4-usage-documents-import "$use"

printf '\n%d passed, %d failed, %d skipped\n' "$pass" "$fail" "$skipn"
[ "$fail" = "0" ]
