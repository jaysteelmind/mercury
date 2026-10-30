#!/usr/bin/env bash
# 2026-09-22 — protocol_version: 1: multiple projects may share a repository.
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-18T21:15:00-05:00 — protocol_version: 1: retired launch controls refuse with recovery route
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-18 — protocol_version: 1: default-root fixtures use .mercury; explicit project collabs unchanged.
# 2026-09-11 — protocol_version: 1
# S3b (20260827-project-home-layout S3, second cut; task 20260909-easy-updates): strict project RECORDS
# (projects/<id>/project.md, one parser, one validator), a directory-backed MENU behind an explicit layout
# boundary (the `.mercury-home` marker: a v2 home reads records; a legacy home keeps the registry, no implicit
# migration), 2-argument REGISTRATION (atomic id claim + shared-repository support; a staging
# directory is never a menu item), source-home vs project-collab SCAFFOLD, the session-archive namespace move
# to sessions/ (legacy archives still listed), doctor record checks, and init --layout v2. Hermetic: temp
# HOMEs (legacy fixture + v2 fixture), a tmux shim, dry-runs; nothing under the real home is touched.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_SOURCE_ROOT MERCURY_LIVE_DIR MERCURY_SESSION MERCURY_LAUNCH_ID MERCURY_IDENTITY_LINE MERCURY_PROJECTS_FILE
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
case "$TEST_SHELL" in */*) TEST_SHELL="$(cd "$(dirname "$TEST_SHELL")" && pwd)/$(basename "$TEST_SHELL")" ;; esac
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
MERC="$ROOT/bin/mercury"; LIB="$ROOT/bin/mercury-resolve.sh"; SESS="$ROOT/bin/mercury-session"; DOC="$ROOT/bin/mercury-doctor"; INIT="$ROOT/bin/mercury-init"
mkdir -p "$WORK/tmp" "$WORK/rA" "$WORK/rB" "$WORK/rC" "$WORK/rD"
tmuxdir="$WORK/shim"; mkdir -p "$tmuxdir"; TSK="$WORK/sendkeys.log"; TENV="$WORK/tmux.env"; TSESS="$WORK/tmux.session"
cat > "$tmuxdir/tmux" <<'SHIM'
#!/usr/bin/env bash
# Capture the actual startup payload, excluding PATH setup and the return-to-shell footer.
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
case "${1:-}" in
  has-session) exit 1 ;;
  new-session) env | grep '^MERCURY_' | LC_ALL=C sort > "${MTEST_TMUX_ENV:-/dev/null}"; printf '%s\n' "$@" > "${MTEST_TMUX_SESSION:-/dev/null}"; echo '%0' ;;
  split-window) echo '%1' ;;
  send-keys) if [ "${4:-}" = -l ]; then printf '%s\n' "$5" >> "${MTEST_SK:-/dev/null}"; fi ;;
  show-environment) if [ "${2:-}" = -g ] && [ -f "${MTEST_TMUX_GLOBALS:-/nonexistent}" ]; then cat "${MTEST_TMUX_GLOBALS}"; exit 0; fi; exit 1 ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$tmuxdir/tmux"; export MTEST_SK="$TSK" MTEST_TMUX_ENV="$TENV" MTEST_TMUX_SESSION="$TSESS"
reset_launch() { : > "$TSK"; : > "$TENV"; : > "$TSESS"; }
argv_of() { local cmd="$1"; cmd="${cmd#*&& env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
pane_argv() { argv_of "$(sed -n "${1}p" "$TSK")"; }
live_argv() { local cmd; cmd="$(sed -n '3p' "$TSK")"; cmd="${cmd#env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
assignment() { awk -v k="$1=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
effective() { awk -v k="$1=" 'index($0,k)==1{v=substr($0,length(k)+1)} END{print v}'; }   # the LAST assignment wins in `env A=1 A=2 cmd`
scrubbed() { grep -qx -- "$1" ; }
snapshot() { # full retention evidence: every path + file contents/modes (NUL-safe), or 'absent'
  [ -d "$1" ] || { printf 'absent\n'; return 0; }
  (cd "$1" && find . -print0 2>/dev/null | LC_ALL=C sort -z | tr '\0' '\n'; find . -type f -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 cksum 2>/dev/null | awk '{print $1":"$2":"$3}'; find . -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 ls -ld 2>/dev/null | awk '{print $1" "$NF}'); }
base() { # HOME-FIXTURE cmd... -> run under a hermetic HOME; the launcher's root is that HOME's default ($HOME/.mercury for a source app)
  local home="$1"; shift
  env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_SOURCE_ROOT -u MERCURY_PROJECTS_FILE -u TMUX HOME="$home" USER=tester TMPDIR="$WORK/tmp" PATH="$tmuxdir:$PATH" \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_JAIHARNESS_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 "$@"; }
dry() { base "$1" "$TEST_SHELL" "$MERC" --select "$2" --dry-run 2>"$WORK/dry.err"; }
field() { printf '%s\n' "$1" | awk -v k="$2=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
# ---- a LEGACY home fixture (registry + collabs, as today) and a V2 home fixture (marker + records) ----
# 2026-09-18 — protocol_version: 1: real pre-v2 initializer for retained legacy fixtures.
. "$ROOT/tests/fixtures/older-initializers/legacy-app.sh"
LEGACY_APP="$WORK/legacy-fixture-app"
mercury_test_legacy_app "$ROOT" "$LEGACY_APP" || exit 2
LEGACY_INIT="$LEGACY_APP/bin/mercury-init"
H1="$WORK/home1"; mkdir -p "$H1/.config/mercury"; for c in .mercury cA cB; do MERCURY_HOME="$H1/$c" MERCURY_COLLAB="$H1/$c" "$LEGACY_INIT" >/dev/null 2>&1; done
printf '# mercury projects\nAlpha\t%s\t%s\t\nBravo\t%s\t%s\t\n' "$H1/cA" "$WORK/rA" "$H1/cB" "$WORK/rB" > "$H1/.config/mercury/projects.tsv"
H2="$WORK/home2"; V2="$H2/.mercury"; mkdir -p "$V2/projects"; printf 'protocol_version: 1\nlayout: 2\n' > "$V2/.mercury-home"
mkrecord() { # DIR ID NAME REPO CREATED [STATE] [EXTRA-HEADER-LINE]  (a valid record unless the extra line breaks it)
  mkdir -p "$1"; { printf 'protocol_version: 1\nrecord: project\nproject_id: %s\nproject_name: %s\nstate: %s\nrepo_dir: %s\ncreated: %s\ncreated_by: add-project\nfinalized: %s\n' "$2" "$3" "${6:-ready}" "$4" "$5" "$5"; [ -z "${7:-}" ] || printf '%s\n' "$7"; printf '\n# Project Brief: %s\n\n## Rules\nproject_id: NOT-A-HEADER (body text must be ignored)\n' "$3"; } > "$1/project.md"; }
mkrecord "$V2/projects/bravo" bravo Bravo "$WORK/rB" 2026-09-02T00:00:00Z
mkrecord "$V2/projects/alpha" alpha Alpha "$WORK/rA" 2026-09-01T00:00:00Z
mkrecord "$V2/projects/mercury" mercury Mercury "$V2" 2026-08-01T00:00:00Z
mkdir -p "$V2/projects/20260101-000000-oldarchive"; printf '# Mercury session archive\nsession_id: 20260101-000000-oldarchive\n' > "$V2/projects/20260101-000000-oldarchive/manifest.md"   # a legacy session archive in the record tree
mkdir -p "$V2/projects/.stage-zulu"; printf 'protocol_version: 1\nrecord: project\nproject_id: zulu\nproject_name: Zulu\nstate: ready\nrepo_dir: %s\ncreated: 2026-09-03T00:00:00Z\n' "$WORK/rC" > "$V2/projects/.stage-zulu/project.md"   # a staging dir is never a menu item
mkdir -p "$V2/projects/empty-claim"   # a crashed claim: no record -> skipped
mkrecord "$V2/projects/broken" broken Broken "$WORK/rD" 2026-09-04T00:00:00Z ready 'project_id: broken'   # duplicate key -> invalid

# ---- V1: one strict parser/validator in the shared library (header only; body ignored) ----
if grep -q 'mercury_project_validate' "$LIB" 2>/dev/null; then
  vt() { (cd "$WORK" && env -i HOME="$H2" PATH="$PATH" "$TEST_SHELL" -c 'source "$1"; mercury_project_validate "$2"' _ "$LIB" "$3" >"$WORK/v.out" 2>&1); printf '%s' "$?"; }
  [ "$(vt _ _ "$V2/projects/alpha")" = 0 ] && ok V1-valid-record-passes || no V1-valid-record-passes "$(cat "$WORK/v.out")"
  [ "$(vt _ _ "$V2/projects/broken")" != 0 ] && grep -qi 'duplicate' "$WORK/v.out" && ok V1-duplicate-header-key-rejected || no V1-duplicate-header-key-rejected "$(cat "$WORK/v.out")"
  mkrecord "$V2/projects/mismatch" other Mismatch "$WORK/rD" 2026-09-05T00:00:00Z; [ "$(vt _ _ "$V2/projects/mismatch")" != 0 ] && grep -qi 'project_id' "$WORK/v.out" && ok V1-id-must-equal-dirname || no V1-id-must-equal-dirname "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/mismatch"
  mkrecord "$V2/projects/badstate" badstate Bad "$WORK/rD" 2026-09-05T00:00:00Z frozen; [ "$(vt _ _ "$V2/projects/badstate")" != 0 ] && grep -qi 'state' "$WORK/v.out" && ok V1-unknown-state-rejected || no V1-unknown-state-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/badstate"
  mkrecord "$V2/projects/badver" badver Bad "$WORK/rD" 2026-09-05T00:00:00Z; sed -i 's/^protocol_version: 1$/protocol_version: 9/' "$V2/projects/badver/project.md"; [ "$(vt _ _ "$V2/projects/badver")" != 0 ] && grep -qi 'protocol_version' "$WORK/v.out" && ok V1-unsupported-version-rejected || no V1-unsupported-version-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/badver"
  mkrecord "$V2/projects/norepo" norepo NoRepo "relative/path" 2026-09-05T00:00:00Z; [ "$(vt _ _ "$V2/projects/norepo")" != 0 ] && grep -qi 'repo_dir' "$WORK/v.out" && ok V1-relative-repo-rejected || no V1-relative-repo-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/norepo"
  mkrecord "$V2/projects/inside" inside Inside "$V2/projects/alpha" 2026-09-05T00:00:00Z; [ "$(vt _ _ "$V2/projects/inside")" != 0 ] && grep -qi 'projects/' "$WORK/v.out" && ok V1-repo-inside-record-tree-rejected || no V1-repo-inside-record-tree-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/inside"
  mkrecord "$V2/projects/homerepo" homerepo HomeRepo '$HOME/rA' 2026-09-05T00:00:00Z; mkdir -p "$H2/rA"; out="$(cd "$WORK" && env -i HOME="$H2" PATH="$PATH" "$TEST_SHELL" -c 'source "$1"; mercury_project_validate "$2" && mercury_project_field "$2/project.md" repo_dir' _ "$LIB" "$V2/projects/homerepo" 2>&1)"; [ "$out" = "$H2/rA" ] && ok V1-home-locator-expanded-on-read || no V1-home-locator-expanded-on-read "$out"; rm -rf "$V2/projects/homerepo"
  out="$(cd "$WORK" && env -i HOME="$H2" PATH="$PATH" "$TEST_SHELL" -c 'source "$1"; mercury_project_field "$2/project.md" project_id' _ "$LIB" "$V2/projects/alpha" 2>&1)"; [ "$out" = alpha ] && ok V1-parser-reads-header-only || no V1-parser-reads-header-only "$out"
else
  for c in valid-record-passes duplicate-header-key-rejected id-must-equal-dirname unknown-state-rejected unsupported-version-rejected relative-repo-rejected repo-inside-record-tree-rejected home-locator-expanded-on-read parser-reads-header-only; do no "V1-$c" "no mercury_project_validate in $LIB"; done
fi

# ---- V2: the layout boundary — a legacy home keeps the registry; a v2 home reads records (created order; skips non-records) ----
before="$(snapshot "$H1")"; out="$(dry "$H1" 3)"; rc=$?; [ "$rc" -eq 2 ] && grep -q "mercury migrate layout --dry-run" "$WORK/dry.err" && [ "$(snapshot "$H1")" = "$before" ] && ok V2-legacy-home-routes-to-migration || no V2-legacy-home-routes-to-migration "rc=$rc $(cat "$WORK/dry.err")"
out="$(dry "$H2" 3)"; { [ "$(field "$out" collab)" = "$V2/projects/alpha" ] && [ "$(field "$out" project_id)" = alpha ] && [ "$(field "$out" project_name)" = Alpha ] && [ "$(field "$out" jaiharness_dir)" = "$WORK/rA" ]; } && ok V2-v2-home-row-3-is-oldest-record || no V2-v2-home-row-3-is-oldest-record "$(printf '%s' "$out" | grep -E '^(collab|project_id|project_name|jaiharness_dir)=' | tr '\n' ' ')"
out="$(dry "$H2" 4)"; [ "$(field "$out" project_id)" = bravo ] && [ "$(field "$out" collab)" = "$V2/projects/bravo" ] && ok V2-v2-home-row-4-by-created-order || no V2-v2-home-row-4-by-created-order "$(field "$out" project_id)"
menu="$(base "$H2" "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"   # the menu text renders only without an argv selector
{ printf '%s' "$menu" | grep -q '  3\. Alpha' && printf '%s' "$menu" | grep -q '  4\. Bravo' && ! printf '%s' "$menu" | grep -qi 'oldarchive\|zulu\|empty-claim' && printf '%s' "$menu" | grep -qi 'broken'; } && ok V2-menu-lists-records-skips-archives-staging-claims-reports-invalid || no V2-menu-lists-records-skips-archives-staging-claims-reports-invalid "$(printf '%s' "$menu" | grep -E '^  ' | tr '\n' '|')"
out="$(dry "$H2" 5 2>/dev/null)"; rc=$?; [ "$rc" -ne 0 ] && ok V2-invalid-record-not-selectable || no V2-invalid-record-not-selectable "rc=$rc $(field "$out" project_id)"
out="$(dry "$H2" 2)"; [ "$(field "$out" collab)" = "$V2/projects/mercury" ] && [ "$(field "$out" project_id)" = mercury ] && ok V2-self-mode-binds-self-record-in-v2 || no V2-self-mode-binds-self-record-in-v2 "$(field "$out" collab)"
# S4: in a v2 home a new project is bound to its own permanent record (dry-run plans it; the binding suite proves it)
out="$(dry "$H2" 0)"; case "$(field "$out" project_id)" in p-[0-9]*) pidok=1 ;; *) pidok=0 ;; esac
[ "$pidok" = 1 ] && [ "$(field "$out" collab)" = "$V2/projects/$(field "$out" project_id)" ] && [ "$(field "$out" binding)" = provisional ] && [ ! -e "$V2/projects/$(field "$out" project_id)" ] && ok V2-new-project-plans-its-permanent-record-in-v2 || no V2-new-project-plans-its-permanent-record-in-v2 "$(field "$out" project_id) $(field "$out" collab) $(field "$out" binding)"
mkdir -p "$H2/.config/mercury"; printf '# mercury projects\nLegacy Row\t%s\t%s\t\n' "$H2/legacy-collab" "$WORK/rC" > "$H2/.config/mercury/projects.tsv"
before="$(snapshot "$H2")"; menu="$(base "$H2" "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"; out="$(dry "$H2" 5 2>/dev/null)"; rc=$?
{ [ "$rc" -eq 2 ] && printf '%s' "$menu" | grep -qi 'needs upgrade' && printf '%s' "$menu" | grep -q 'Legacy Row' && [ "$(snapshot "$H2")" = "$before" ]; } && ok V2-legacy-registry-in-v2-home-banner-unselectable-zero-writes || no V2-legacy-registry-in-v2-home-banner-unselectable-zero-writes "rc=$rc $(printf '%s' "$menu" | grep -i 'legacy\|upgrade' | head -n 2 | tr '\n' '|')"
rm -f "$H2/.config/mercury/projects.tsv"

# ---- V3: 2-argument registration in a v2 home: record + baseline collab; no registry, no brief, no app clone ----
mkdir -p "$WORK/rNew" "$WORK/rNew2"; before_cfg="$(snapshot "$H2/.config")"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "New Project" "$WORK/rNew" 2>&1)"; rc=$?
REC="$V2/projects/new-project/project.md"
{ [ "$rc" -eq 0 ] && [ -f "$REC" ] && grep -q '^project_id: new-project$' "$REC" && grep -q "^repo_dir: $WORK/rNew$" "$REC" && [ -f "$V2/projects/new-project/HANDOFF.md" ] && [ -f "$V2/projects/new-project/memory/INDEX.jaiharness.md" ] && [ ! -e "$V2/projects/new-project/bin" ] && [ ! -e "$V2/projects/new-project/tests" ] && [ "$(snapshot "$H2/.config")" = "$before_cfg" ]; } \
  && ok V3-add-project-2-args-writes-record-and-baseline-only || no V3-add-project-2-args-writes-record-and-baseline-only "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140) $(ls "$V2/projects/new-project" 2>/dev/null | tr '\n' ' ')"
printf '%s' "$out" | grep -q "$V2/projects/new-project" && ok V3-registration-reports-actual-collab || no V3-registration-reports-actual-collab "$(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(dry "$H2" 5)"; [ "$(field "$out" project_id)" = new-project ] && [ "$(field "$out" collab)" = "$V2/projects/new-project" ] && ok V3-new-record-selectable-from-menu || no V3-new-record-selectable-from-menu "$(field "$out" project_id)"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Three Args" "$V2/x" "$WORK/rNew2" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -e "$V2/projects/three-args" ] && printf '%s' "$out" | grep -qi 'two arguments\|add-project "<name>" "<repo>"' && ok V3-third-argument-refused-in-v2 || no V3-third-argument-refused-in-v2 "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
before="$(snapshot "$V2")"; out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Other Name" "$WORK/rNew" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$V2/projects/other-name/project.md" ] && grep -q "^repo_dir: $WORK/rNew$" "$V2/projects/other-name/project.md" && ok V3-same-repo-second-project-accepted || no V3-same-repo-second-project-accepted "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
before="$(snapshot "$V2")"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "new project" "$WORK/rNew2" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && ok V3-same-id-refused-zero-writes || no V3-same-id-refused-zero-writes "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Inside Tree" "$V2/projects/alpha" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && ok V3-repo-inside-record-tree-refused || no V3-repo-inside-record-tree-refused "rc=$rc"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Mercury" "$WORK/rNew2" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && ok V3-reserved-id-refused || no V3-reserved-id-refused "rc=$rc"
# concurrent same-repo registrations with different names: both records are retained
mkdir -p "$WORK/rRace"; ( base "$H2" "$TEST_SHELL" "$MERC" add-project "Race One" "$WORK/rRace" >/dev/null 2>&1 ) & p1=$!; ( base "$H2" "$TEST_SHELL" "$MERC" add-project "Race Two" "$WORK/rRace" >/dev/null 2>&1 ) & p2=$!; wait $p1; wait $p2
n="$(grep -l "^repo_dir: $WORK/rRace$" "$V2"/projects/*/project.md 2>/dev/null | wc -l | tr -d ' ')"; [ "$n" = 2 ] && ok V3-concurrent-same-repo-both-register || no V3-concurrent-same-repo-both-register "records=$n"
# an interrupted registration leaves nothing a menu could show, and the staging area is hidden
[ -z "$(ls -d "$V2"/projects/.stage-* 2>/dev/null | grep -v zulu)" ] && ok V3-no-stale-staging-after-registrations || no V3-no-stale-staging-after-registrations "$(ls -d "$V2"/projects/.stage-* 2>/dev/null | tr '\n' ' ')"
# continuity note names the running session's collab, not the root, when registering from a bound pane
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2/projects/alpha" MERCURY_PROJECT="$WORK/rA" MERCURY_REPO="$WORK/rA" "$TEST_SHELL" "$MERC" add-project "From Pane" "$WORK/rD" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q "in $V2/projects/alpha\." && ok V3-continuity-note-names-session-collab || no V3-continuity-note-names-session-collab "rc=$rc $(printf '%s' "$out" | grep -o 'Keep this session[^.]*\.' | head -n 1 | cut -c1-140)"
# legacy home: the 3-argument form and registry behaviour are unchanged (no implicit migration)
mkdir -p "$WORK/rLeg"; out="$(base "$H1" env MERCURY_PROJECTS_FILE="$H1/.config/mercury/projects.tsv" "$TEST_SHELL" "$MERC" add-project "Legacy New" "$H1/cLeg" "$WORK/rLeg" 2>&1)"; rc=$?
{ [ "$rc" -eq 2 ] && ! grep -q "Legacy New" "$H1/.config/mercury/projects.tsv" && [ ! -e "$H1/cLeg" ] && [ ! -e "$H1/.mercury/.mercury-home" ] && printf "%s" "$out" | grep -q "mercury migrate layout --dry-run"; } && ok V3-legacy-home-registration-refused || no V3-legacy-home-registration-refused "rc=$rc $out"

# ---- V4: import into a v2 home ignores the dossier's collab_dir and reports the actual record location ----
DOS="$WORK/dossier.md"; mkdir -p "$WORK/rImp"
cat > "$DOS" <<EOF
mercury_transfer_version: 1
project_name: Imported One
repo_dir: $WORK/rImp
collab_dir: $WORK/ignored-collab
created: 2026-09-11T00:00:00Z
source: external Claude session (test fixture)

## Mission
Build the Imported One service.

## First Job
Verify the transfer.

## Repo State
branch main, clean.

## Completed Work
- none.

## In-Flight / Next Steps
- none.

## Decisions
- none.

## Risks & Known Issues
- none.

## Verification
none

## References
none
EOF
out="$(base "$H2" "$TEST_SHELL" "$MERC" import "$DOS" 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ -f "$V2/projects/imported-one/project.md" ] && [ -f "$V2/projects/imported-one/imports/imported-one-dossier.md" ] && [ ! -e "$WORK/ignored-collab" ] && printf '%s' "$out" | grep -qi 'collab_dir.*ignored\|ignored.*collab_dir' && printf '%s' "$out" | grep -q "$V2/projects/imported-one"; } \
  && ok V4-import-v2-ignores-collab-dir-reports-record || no V4-import-v2-ignores-collab-dir-reports-record "rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' ' ' | cut -c1-200)"

# ---- V5: session archives move to sessions/; legacy projects/ archives stay listed and restorable; the record tree is never mistaken for archives ----
SC="$H1/cA"; mkdir -p "$WORK/live5"; printf 'task_id: fx5\nfrom: claude-code\nto: jaiharness\nstatus: ready\nupdated: 2026-01-01T00:00:00Z\n' > "$SC/HANDOFF.md"
mkdir -p "$SC/projects/20260101-000000-legacyarch"; printf '# Mercury session archive\nprotocol_version: 1\nsession_id: 20260101-000000-legacyarch\ncreated: 2026-01-01\nkind: partial\nparked_task_id: old\nparked_handoff_status: ready\n' > "$SC/projects/20260101-000000-legacyarch/manifest.md"
out="$(env HOME="$H1" MERCURY_HOME="$SC" MERCURY_COLLAB="$SC" MERCURY_LIVE_DIR="$WORK/live5" MERCURY_DOCTOR_BIN=/bin/true MERCURY_MEMORY_BIN=/bin/true "$TEST_SHELL" "$SESS" archive --name nsmove 2>&1)"; rc=$?
sid="$(ls -1 "$SC/sessions" 2>/dev/null | grep -- '-nsmove$' | head -n 1)"
{ [ "$rc" -eq 0 ] && [ -n "$sid" ] && [ -f "$SC/sessions/$sid/manifest.md" ] && [ -z "$(ls -1 "$SC/projects" 2>/dev/null | grep -- '-nsmove$')" ]; } && ok V5-new-archives-under-sessions || no V5-new-archives-under-sessions "rc=$rc sid=[$sid]"
out="$(env HOME="$H1" MERCURY_HOME="$SC" MERCURY_COLLAB="$SC" MERCURY_LIVE_DIR="$WORK/live5" "$TEST_SHELL" "$SESS" list 2>&1)"
printf '%s' "$out" | grep -q '20260101-000000-legacyarch' && printf '%s' "$out" | grep -q -- "$sid" && ok V5-list-shows-legacy-and-new-archives || no V5-list-shows-legacy-and-new-archives "$(printf '%s' "$out" | head -n 3 | tr '\n' '|')"
out="$(env HOME="$H1" MERCURY_HOME="$SC" MERCURY_COLLAB="$SC" MERCURY_LIVE_DIR="$WORK/live5" "$TEST_SHELL" "$SESS" --dry-run restore 20260101-000000-legacyarch 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'DRY restore' && ok V5-legacy-archive-still-restorable || no V5-legacy-archive-still-restorable "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
out="$(env HOME="$H2" MERCURY_HOME="$V2" MERCURY_COLLAB="$V2" MERCURY_LIVE_DIR="$WORK/live5b" "$TEST_SHELL" "$SESS" list 2>&1)"
{ ! printf '%s' "$out" | grep -q 'alpha\|bravo'; } && ok V5-record-tree-not-listed-as-archives || no V5-record-tree-not-listed-as-archives "$(printf '%s' "$out" | head -n 3 | tr '\n' '|')"

# ---- V6: init --layout v2 creates a marked home with a self record; refresh on a v2 home validates only; ordinary init stays legacy ----
H3="$WORK/home3"; mkdir -p "$H3"
out="$(base "$H3" "$TEST_SHELL" "$INIT" "$H3/.mercury" --layout v2 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ -f "$H3/.mercury/.mercury-home" ] && [ -d "$H3/.mercury/projects" ] && [ -f "$H3/.mercury/projects/mercury/project.md" ] && grep -q '^project_id: mercury$' "$H3/.mercury/projects/mercury/project.md" && [ -f "$H3/.mercury/STARTUP.md" ]; } && ok V6-init-layout-v2-creates-marked-home-with-self-record || no V6-init-layout-v2-creates-marked-home-with-self-record "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
before="$(snapshot "$H3/.mercury")"; out="$(base "$H3" "$TEST_SHELL" "$INIT" "$H3/.mercury" --refresh 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snapshot "$H3/.mercury")" = "$before" ] && printf '%s' "$out" | grep -qi 'validate' && ok V6-refresh-on-v2-home-validates-only-zero-writes || no V6-refresh-on-v2-home-validates-only-zero-writes "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
H4="$WORK/home4"; mkdir -p "$H4"; base "$H4" "$TEST_SHELL" "$INIT" "$H4/.mercury" >/dev/null 2>&1
[ -f "$H4/.mercury/.mercury-home" ] && [ -f "$H4/.mercury/projects/mercury/project.md" ] && ok V6-ordinary-init-defaults-v2 || no V6-ordinary-init-defaults-v2
out="$(dry "$H3" 2)"; [ "$(field "$out" collab)" = "$H3/.mercury/projects/mercury" ] && ok V6-fresh-v2-home-self-mode-binds-self-record || no V6-fresh-v2-home-self-mode-binds-self-record "$(field "$out" collab)"

# ---- V7: doctor on a v2 home validates records; a legacy registry beside a v2 home is a WARN ----
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2" "$TEST_SHELL" "$DOC" 2>&1)"
{ printf '%s' "$out" | grep -qi 'record' && printf '%s' "$out" | grep -qi 'FAIL.*broken\|WARN.*broken'; } && ok V7-doctor-reports-invalid-record || no V7-doctor-reports-invalid-record "$(printf '%s' "$out" | grep -i 'record' | head -n 3 | tr '\n' '|')"
printf '# mercury projects\nLegacy Row\t%s\t%s\t\n' "$H2/legacy-collab" "$WORK/rC" > "$H2/.config/mercury/projects.tsv"
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2" "$TEST_SHELL" "$DOC" 2>&1)"
printf '%s' "$out" | grep -qi 'WARN.*legacy\|WARN.*registry' && ok V7-doctor-warns-legacy-registry-in-v2-home || no V7-doctor-warns-legacy-registry-in-v2-home "$(printf '%s' "$out" | grep -i 'registry' | head -n 2 | tr '\n' '|')"

# ---- V8 (jaiharness R1): every input field validated before any write; a registered home still classifies and builds ----
H5="$WORK/home5"; mkdir -p "$H5"; base "$H5" "$TEST_SHELL" "$INIT" "$H5/.mercury" --layout v2 >/dev/null 2>&1; V5="$H5/.mercury"
mkdir -p "$WORK/bad newline
repo" "$WORK/bad	tab" "$WORK/rOk"
before="$(snapshot "$V5")"
out="$(base "$H5" "$TEST_SHELL" "$MERC" add-project "Bad Newline" "$WORK/bad newline
repo" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V5")" = "$before" ] && ok V8-newline-repo-refused-zero-writes || no V8-newline-repo-refused-zero-writes "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120) $(diff <(printf '%s\n' "$before") <(snapshot "$V5") | head -n 3 | tr '\n' '|')"
out="$(base "$H5" "$TEST_SHELL" "$MERC" add-project "Bad Tab" "$WORK/bad	tab" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V5")" = "$before" ] && ok V8-tab-repo-refused-zero-writes || no V8-tab-repo-refused-zero-writes "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
out="$(base "$H5" "$TEST_SHELL" "$MERC" add-project "Tab	Name" "$WORK/rOk" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V5")" = "$before" ] && ok V8-tab-name-refused-zero-writes || no V8-tab-name-refused-zero-writes "rc=$rc"
out="$(base "$H5" "$TEST_SHELL" "$MERC" add-project "Ordinary" "$WORK/rOk" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$V5/projects/ordinary/project.md" ] && ok V8-ordinary-registration || no V8-ordinary-registration "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
out="$(base "$H5" "$TEST_SHELL" "$ROOT/bin/mercury-package" classify --source "$V5" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ! printf '%s' "$out" | grep -q 'UNCLASSIFIED' && ok V8-registered-home-classifies || no V8-registered-home-classifies "rc=$rc $(printf '%s' "$out" | grep -i 'UNCLASSIFIED\|FAIL' | head -n 2 | tr '\n' '|')"
rm -rf "$WORK/build5"; mkdir -p "$WORK/build5"; out="$(base "$H5" "$TEST_SHELL" "$ROOT/bin/mercury-package" build --source "$V5" --output "$WORK/build5" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'BUILD PASS' && ok V8-registered-home-builds || no V8-registered-home-builds "rc=$rc $out"
[ -f "$V5/.mercury-home.lock" ] && ok V8-persistent-lock-retained-not-unlinked || no V8-persistent-lock-retained-not-unlinked

# ---- V9 (jaiharness R2): one strict interpretation, used by whoami and both doctor modes ----
vt2() { (cd "$WORK" && env -i HOME="$H2" PATH="$PATH" MERCURY_HOME=/poisoned/alias "$TEST_SHELL" -c 'source "$1"; mercury_project_validate "$2"' _ "$LIB" "$3" >"$WORK/v.out" 2>&1); printf '%s' "$?"; }
rf() { (cd "$WORK" && env -i HOME="$H2" PATH="$PATH" MERCURY_HOME=/poisoned/alias "$TEST_SHELL" -c 'source "$1"; mercury_project_field "$2" "$3"' _ "$LIB" "$2" "$3" 2>/dev/null); }
mkdir -p "$H2/repo" "$V2/repo-in-home"
mkrecord "$V2/projects/tilde" tilde Tilde '~/repo' 2026-09-06T00:00:00Z; sed -i 's/^created_by: fixture$/created_by: add-project/' "$V2/projects/tilde/project.md"
[ "$(rf _ "$V2/projects/tilde/project.md" repo_dir)" = "$H2/repo" ] && ok V9-tilde-locator-expands-to-home || no V9-tilde-locator-expands-to-home "$(rf _ "$V2/projects/tilde/project.md" repo_dir)"
mkrecord "$V2/projects/hometok" hometok HomeTok '$MERCURY_HOME/repo-in-home' 2026-09-06T00:00:00Z; sed -i 's/^created_by: fixture$/created_by: add-project/' "$V2/projects/hometok/project.md"
[ "$(rf _ "$V2/projects/hometok/project.md" repo_dir)" = "$V2/repo-in-home" ] && ok V9-home-token-resolves-from-record-home-not-env || no V9-home-token-resolves-from-record-home-not-env "$(rf _ "$V2/projects/hometok/project.md" repo_dir)"
rm -rf "$V2/projects/tilde" "$V2/projects/hometok"
mkrecord "$V2/projects/nocb" nocb NoCB "$WORK/rA" 2026-09-06T00:00:00Z; sed -i '/^created_by:/d' "$V2/projects/nocb/project.md"; [ "$(vt2 _ _ "$V2/projects/nocb")" != 0 ] && grep -q 'created_by' "$WORK/v.out" && ok V9-missing-created-by-rejected || no V9-missing-created-by-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/nocb"
mkrecord "$V2/projects/gone" gone Gone "$WORK/does-not-exist" 2026-09-06T00:00:00Z; [ "$(vt2 _ _ "$V2/projects/gone")" != 0 ] && grep -qi 'repo_dir' "$WORK/v.out" && ok V9-nonexistent-active-repo-rejected || no V9-nonexistent-active-repo-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/gone"
mkrecord "$V2/projects/tabname" tabname "Tab	Name" "$WORK/rA" 2026-09-06T00:00:00Z; [ "$(vt2 _ _ "$V2/projects/tabname")" != 0 ] && grep -qi 'control' "$WORK/v.out" && ok V9-control-byte-in-value-rejected || no V9-control-byte-in-value-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/tabname"
mkrecord "$V2/projects/badtime" badtime BadTime "$WORK/rA" "yesterday"; [ "$(vt2 _ _ "$V2/projects/badtime")" != 0 ] && grep -qi 'created' "$WORK/v.out" && ok V9-non-iso-created-rejected || no V9-non-iso-created-rejected "$(cat "$WORK/v.out")"; rm -rf "$V2/projects/badtime"
# reader and validator share one header boundary: a whitespace-only line ends the header for both
mkdir -p "$V2/projects/wsline"; printf 'protocol_version: 1\nrecord: project\nproject_id: wsline\nproject_name: WS\nstate: ready\nrepo_dir: %s\ncreated: 2026-09-06T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-09-06T00:00:00Z\n   \nproject_id: BODY-NOT-HEADER\nbody text\n' "$WORK/rA" > "$V2/projects/wsline/project.md"
[ "$(vt2 _ _ "$V2/projects/wsline")" = 0 ] && [ "$(rf _ "$V2/projects/wsline/project.md" project_id)" = wsline ] && ok V9-whitespace-line-ends-header-for-reader-and-validator || no V9-whitespace-line-ends-header-for-reader-and-validator "vt=$(vt2 _ _ "$V2/projects/wsline") field=$(rf _ "$V2/projects/wsline/project.md" project_id) $(cat "$WORK/v.out" | head -n 1)"; rm -rf "$V2/projects/wsline"
# whoami refuses an invalid v2 record (fail closed), reports a legacy record as legacy, and uses the shared reader
out="$(base "$H2" env MERCURY_AGENT=jaiharness MERCURY_HOME="$V2" MERCURY_COLLAB="$V2/projects/broken" MERCURY_PROJECT_ID=broken "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'invalid\|duplicate' && ok V9-whoami-refuses-invalid-record || no V9-whoami-refuses-invalid-record "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
# doctor validates records exactly once in generic mode and once in local mode
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2" "$TEST_SHELL" "$DOC" 2>&1)"; g="$(printf '%s\n' "$out" | grep -c 'record\.alpha')"
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2" MERCURY_DOCTOR_MODE=local "$TEST_SHELL" "$DOC" 2>&1)"; l="$(printf '%s\n' "$out" | grep -c 'record\.alpha')"
[ "$g" = 1 ] && [ "$l" = 1 ] && ok V9-doctor-validates-records-once-per-mode || no V9-doctor-validates-records-once-per-mode "generic=$g local=$l"
# import writes a valid origin and the agreed body contract
grep -q '^created_by: import$' "$V2/projects/imported-one/project.md" && grep -q '^## Rules$' "$V2/projects/imported-one/project.md" && grep -q '^## Rules$' "$V2/projects/new-project/project.md" && ok V9-record-origin-and-rules-contract || no V9-record-origin-and-rules-contract "$(grep '^created_by' "$V2/projects/imported-one/project.md")"

# ---- V10 (jaiharness R3): a v2 launch binds ROOT and COLLAB separately; the docs route resolves; registration guidance is layout-aware ----
reset_launch; out="$(base "$H2" "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | assignment MERCURY_HOME)" = "$V2" ] && [ "$(pane_argv 1 | assignment MERCURY_COLLAB)" = "$V2/projects/alpha" ] && [ "$(pane_argv 2 | assignment MERCURY_HOME)" = "$V2" ] && [ "$(live_argv | assignment MERCURY_HOME)" = "$V2" ] && [ "$(live_argv | assignment MERCURY_COLLAB)" = "$V2/projects/alpha" ] && grep -qx "MERCURY_HOME=$V2" "$TSESS" && grep -qx "MERCURY_COLLAB=$V2/projects/alpha" "$TSESS"; } \
  && ok V10-v2-launch-emits-root-and-collab-split || no V10-v2-launch-emits-root-and-collab-split "rc=$rc pane HOME=$(pane_argv 1 | assignment MERCURY_HOME) COLLAB=$(pane_argv 1 | assignment MERCURY_COLLAB) live HOME=$(live_argv | assignment MERCURY_HOME)"
pdoc="$(pane_argv 1 | assignment MERCURY_PROTOCOL_DOC)"; sdoc="$(pane_argv 1 | assignment MERCURY_STARTUP_DOC)"
[ -n "$pdoc" ] && [ -f "$pdoc" ] && [ -n "$sdoc" ] && [ -f "$sdoc" ] && ok V10-pane-carries-resolvable-doc-paths || no V10-pane-carries-resolvable-doc-paths "protocol=[$pdoc] startup=[$sdoc]"
{ ! grep -q '\$MERCURY_COLLAB/PROTOCOL.md' "$ROOT/STARTUP.md" && grep -q 'MERCURY_PROTOCOL_DOC' "$ROOT/STARTUP.md" && cmp -s "$ROOT/STARTUP.md" "$ROOT/templates/workspace/generic/STARTUP.md"; } && ok V10-startup-anchors-protocol-through-resolved-doc || no V10-startup-anchors-protocol-through-resolved-doc
# a bound helper run with the captured assignments resolves the ROOT (release names the home as its source)
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2/projects/alpha" "$TEST_SHELL" "$MERC" release --dry-run --dist "$WORK/nodist" 2>&1)"
printf '%s' "$out" | grep -q "$V2/bin/mercury\|source.*$V2" && ! printf '%s' "$out" | grep -q "$V2/projects/alpha" && ok V10-bound-helper-resolves-root-from-launch-binding || no V10-bound-helper-resolves-root-from-launch-binding "$(printf '%s' "$out" | head -n 1 | cut -c1-140)"
reset_launch; base "$H2" "$TEST_SHELL" "$MERC" --select 0 >/dev/null 2>&1; p0="$(pane_argv 1 | tail -n 1)"
printf '%s' "$p0" | grep -q 'mercury add-project "<name>" "<repo_dir>"' && ! printf '%s' "$p0" | grep -q '<collab_dir>' && ok V10-v2-first-contact-prompt-teaches-2-arg-form || no V10-v2-first-contact-prompt-teaches-2-arg-form "$(printf '%s' "$p0" | grep -o 'mercury add-project[^.]*' | head -n 1)"
reset_launch; out="$(base "$H1" "$TEST_SHELL" "$MERC" --select 0 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TSK" ] && printf "%s" "$out" | grep -q "mercury migrate layout --dry-run" && ok V10-legacy-first-contact-refused-before-panes || no V10-legacy-first-contact-refused-before-panes "rc=$rc $out"
reset_launch; out="$(base "$H1" "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TSK" ] && [ ! -s "$TSESS" ] && ok V10-legacy-project-launch-refused-before-tmux || no V10-legacy-project-launch-refused-before-tmux "rc=$rc $out"

# ---- V11 (jaiharness R4): supported non-selectable states are visible; the home boundary and self record are validated; doctor self from the explicit ROOT ----
mkrecord "$V2/projects/needsrepo" needsrepo NeedsRepo "" 2026-09-07T00:00:00Z needs-repo; sed -i 's/^created_by: fixture$/created_by: add-project/' "$V2/projects/needsrepo/project.md"
menu="$(base "$H2" "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"
printf '%s' "$menu" | grep -q 'needsrepo' && printf '%s' "$menu" | grep -qi 'needs repo' && ! printf '%s' "$menu" | grep -qE '^  [0-9]+\. NeedsRepo' && ok V11-needs-repo-record-visible-unnumbered || no V11-needs-repo-record-visible-unnumbered "$(printf '%s' "$menu" | grep -i 'needs' | head -n 2 | tr '\n' '|')"
rm -rf "$V2/projects/needsrepo"
H6="$WORK/home6"; mkdir -p "$H6"; base "$H6" "$TEST_SHELL" "$INIT" "$H6/.mercury" --layout v2 >/dev/null 2>&1; rm -f "$H6/.mercury/projects/mercury/project.md"
before="$(snapshot "$H6/.mercury")"; out="$(base "$H6" "$TEST_SHELL" "$INIT" "$H6/.mercury" --refresh 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'self record' && printf '%s' "$out" | grep -qi 'repair\|--layout v2' && [ "$(snapshot "$H6/.mercury")" = "$before" ] && ok V11-refresh-reports-missing-self-record-zero-writes || no V11-refresh-reports-missing-self-record-zero-writes "rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' '|' | cut -c1-160)"
out="$(base "$H6" "$TEST_SHELL" "$INIT" "$H6/.mercury" --layout v2 2>&1)"; rc=$?
after="$(snapshot "$H6/.mercury")"
{ [ "$rc" -eq 0 ] && [ -f "$H6/.mercury/projects/mercury/project.md" ] && [ "$(printf '%s\n' "$after" | grep -v 'projects/mercury/project.md\|\.mercury-home\.lock')" = "$(printf '%s\n' "$before" | grep -v 'projects/mercury/project.md\|\.mercury-home\.lock')" ]; } && ok V11-explicit-repair-writes-only-the-self-record || no V11-explicit-repair-writes-only-the-self-record "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
out="$(base "$H6" env MERCURY_HOME="$H6/.mercury" MERCURY_COLLAB="$H6/.mercury" "$TEST_SHELL" "$DOC" 2>&1)"; printf '%s' "$out" | grep -q 'PASS records.home' && ok V11-doctor-home-boundary-pass-when-complete || no V11-doctor-home-boundary-pass-when-complete "$(printf '%s' "$out" | grep 'records.home' | head -n 1)"
rm -f "$H6/.mercury/projects/mercury/project.md"; out="$(base "$H6" env MERCURY_HOME="$H6/.mercury" MERCURY_COLLAB="$H6/.mercury" "$TEST_SHELL" "$DOC" 2>&1)"
printf '%s' "$out" | grep -q 'FAIL records.home' && ok V11-doctor-home-boundary-fails-without-self-record || no V11-doctor-home-boundary-fails-without-self-record "$(printf '%s' "$out" | grep 'records' | head -n 2 | tr '\n' '|')"
H7="$WORK/home7"; mkdir -p "$H7"; base "$H7" "$TEST_SHELL" "$INIT" "$H7/.mercury" --layout v2 >/dev/null 2>&1; base "$H7" "$TEST_SHELL" "$INIT" "$H7/other" --layout v2 >/dev/null 2>&1   # decoy default + the explicit root
out="$(base "$H7" env MERCURY_HOME="$H7/other" MERCURY_COLLAB="$H7/other" "$TEST_SHELL" "$DOC" --project mercury 2>&1)"
printf '%s' "$out" | grep -q "collab=$H7/other/projects/mercury" && ! printf '%s' "$out" | grep -q "$H7/.mercury/projects" && ok V11-doctor-self-project-from-explicit-root-not-default || no V11-doctor-self-project-from-explicit-root-not-default "$(printf '%s' "$out" | grep -o 'collab=[^ ]*' | tail -n 1)"
out="$(base "$H7" env MERCURY_HOME="$H7/other" MERCURY_COLLAB="$H7/other" MERCURY_PROJECTS_FILE="$H7/none.tsv" "$TEST_SHELL" "$DOC" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'PASS records.home' && printf '%s' "$out" | grep -q 'PASS record.mercury' && ok V11-doctor-complete-v2-home-passes || no V11-doctor-complete-v2-home-passes "rc=$rc $(printf '%s' "$out" | grep 'FAIL' | head -n 2 | tr '\n' '|')"

# ---- V12 (jaiharness R5): import dry-run runs the same preflight as registration ----
mkdos() { cat > "$1" <<EOF
mercury_transfer_version: 1
project_name: $2
repo_dir: $3
collab_dir: $WORK/ignored
created: 2026-09-11T00:00:00Z
source: external Claude session (test fixture)

## Mission
m

## First Job
f

## Repo State
r

## Completed Work
- none.

## In-Flight / Next Steps
- none.

## Decisions
- none.

## Risks & Known Issues
- none.

## Verification
none

## References
none
EOF
}
before="$(snapshot "$V2")"
mkdos "$WORK/d-dup.md" "Duplicate Repo" "$WORK/rNew"; out="$(base "$H2" "$TEST_SHELL" "$MERC" import --dry-run "$WORK/d-dup.md" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snapshot "$V2")" = "$before" ] && ok V12-import-dry-run-allows-shared-repo || no V12-import-dry-run-allows-shared-repo "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
mkdos "$WORK/d-in.md" "Inside Tree" "$V2/projects/alpha"; out="$(base "$H2" "$TEST_SHELL" "$MERC" import --dry-run "$WORK/d-in.md" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && ok V12-import-dry-run-refuses-repo-inside-tree || no V12-import-dry-run-refuses-repo-inside-tree "rc=$rc"
mkdos "$WORK/d-res.md" "Mercury" "$WORK/rD"; out="$(base "$H2" "$TEST_SHELL" "$MERC" import --dry-run "$WORK/d-res.md" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && ok V12-import-dry-run-refuses-reserved-id || no V12-import-dry-run-refuses-reserved-id "rc=$rc"
[ "$(snapshot "$V2")" = "$before" ] && ok V12-import-dry-run-zero-writes || no V12-import-dry-run-zero-writes
longname="A Very Long Project Name That Certainly Exceeds The Forty Character Slug Limit"; mkdir -p "$WORK/rLong"; mkdos "$WORK/d-long.md" "$longname" "$WORK/rLong"
plan="$(base "$H2" "$TEST_SHELL" "$MERC" import --dry-run "$WORK/d-long.md" 2>&1 | sed -n 's/^  id: //p')"; out="$(base "$H2" "$TEST_SHELL" "$MERC" import "$WORK/d-long.md" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -n "$plan" ] && [ -f "$V2/projects/$plan/project.md" ] && ok V12-import-dry-run-and-registration-agree-on-truncated-id || no V12-import-dry-run-and-registration-agree-on-truncated-id "plan=[$plan] rc=$rc $(ls "$V2/projects" | grep -i 'very' | head -n 1)"

printf 'mercury_transfer_version: 1\nproject_name: Broken\n' > "$WORK/d-broken.md"; before="$(snapshot "$V2")"
out="$(base "$H2" "$TEST_SHELL" "$MERC" import "$WORK/d-broken.md" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && ok V12-invalid-dossier-refused-zero-writes || no V12-invalid-dossier-refused-zero-writes "rc=$rc"
mkdir -p "$V2/projects/stuck" "$V2/projects/.stage-stuck.AbCdEf" "$WORK/rStuck"; printf 'partial\n' > "$V2/projects/.stage-stuck.AbCdEf/HANDOFF.md"; before="$(snapshot "$V2")"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Stuck" "$WORK/rStuck" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'already claimed' && [ "$(snapshot "$V2")" = "$before" ] && ok V12-interrupted-claim-named-and-retained || no V12-interrupted-claim-named-and-retained "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
rm -rf "$V2/projects/stuck" "$V2/projects/.stage-stuck.AbCdEf"

# ---- V14 (jaiharness RC1): the document routes are BINDINGS - inherited or stale-server values never win, selected values do ----
mkdir -p "$WORK/foreign"; printf 'Foreign operating document\n' > "$WORK/foreign/startup.md"; printf 'Foreign protocol\n' > "$WORK/foreign/protocol.md"
reset_launch; out="$(base "$H2" env MERCURY_STARTUP_DOC="$WORK/foreign/startup.md" MERCURY_PROTOCOL_DOC="$WORK/foreign/protocol.md" MERCURY_FORENSICS=0 "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?
want_s="$ROOT/templates/workspace/generic/STARTUP.md"; want_p="$ROOT/templates/workspace/generic/PROTOCOL.md"
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | effective MERCURY_STARTUP_DOC)" = "$want_s" ] && [ "$(pane_argv 1 | effective MERCURY_PROTOCOL_DOC)" = "$want_p" ] && [ "$(pane_argv 2 | effective MERCURY_STARTUP_DOC)" = "$want_s" ] && [ "$(pane_argv 2 | effective MERCURY_PROTOCOL_DOC)" = "$want_p" ] && [ "$(pane_argv 1 | effective MERCURY_FORENSICS)" = 0 ]; } \
  && ok V14-inherited-doc-routes-never-win-selected-do-settings-still-forwarded || no V14-inherited-doc-routes-never-win-selected-do-settings-still-forwarded "rc=$rc claude STARTUP=$(pane_argv 1 | effective MERCURY_STARTUP_DOC) PROTOCOL=$(pane_argv 1 | effective MERCURY_PROTOCOL_DOC) FORENSICS=$(pane_argv 1 | effective MERCURY_FORENSICS)"
[ "$(live_argv | effective MERCURY_STARTUP_DOC)" != "$WORK/foreign/startup.md" ] && [ "$(live_argv | effective MERCURY_PROTOCOL_DOC)" != "$WORK/foreign/protocol.md" ] && ok V14-coordinator-never-carries-inherited-doc-routes || no V14-coordinator-never-carries-inherited-doc-routes "$(live_argv | effective MERCURY_STARTUP_DOC)"
{ pane_argv 1 | sed -n '/^-u$/{n;p;}' | scrubbed MERCURY_STARTUP_DOC && pane_argv 1 | sed -n '/^-u$/{n;p;}' | scrubbed MERCURY_PROTOCOL_DOC && live_argv | sed -n '/^-u$/{n;p;}' | scrubbed MERCURY_PROTOCOL_DOC; } \
  && ok V14-doc-routes-in-the-scrub-list || no V14-doc-routes-in-the-scrub-list "$(pane_argv 1 | sed -n '/^-u$/{n;p;}' | tr '\n' ' ' | cut -c1-200)"
# a new selection from an already bound pane (every binding name inherited) plus stale server globals
printf 'MERCURY_STARTUP_DOC=%s\nMERCURY_PROTOCOL_DOC=%s\nMERCURY_COLLAB=%s\n' "$WORK/foreign/startup.md" "$WORK/foreign/protocol.md" "$WORK/foreign" > "$WORK/tmux.globals"
reset_launch; out="$(base "$H2" env MTEST_TMUX_GLOBALS="$WORK/tmux.globals" MERCURY_STARTUP_DOC="$WORK/foreign/startup.md" MERCURY_PROTOCOL_DOC="$WORK/foreign/protocol.md" MERCURY_HOME="$WORK/foreign" MERCURY_COLLAB="$WORK/foreign" MERCURY_PROJECT_ID=foreign MERCURY_PROJECT_NAME=Foreign MERCURY_AGENT=jaiharness MERCURY_SELF=1 "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | effective MERCURY_STARTUP_DOC)" = "$want_s" ] && [ "$(pane_argv 2 | effective MERCURY_PROTOCOL_DOC)" = "$want_p" ] && [ "$(pane_argv 1 | effective MERCURY_HOME)" = "$V2" ] && [ "$(pane_argv 1 | effective MERCURY_COLLAB)" = "$V2/projects/alpha" ] && [ "$(pane_argv 2 | effective MERCURY_SELF)" = "" ] && grep -qx "MERCURY_STARTUP_DOC=$want_s" "$TSESS" && grep -qx "MERCURY_PROTOCOL_DOC=$want_p" "$TSESS"; } \
  && ok V14-new-selection-from-bound-pane-with-stale-server-binds-selected-docs || no V14-new-selection-from-bound-pane-with-stale-server-binds-selected-docs "rc=$rc STARTUP=$(pane_argv 1 | effective MERCURY_STARTUP_DOC) HOME=$(pane_argv 1 | effective MERCURY_HOME) SELF=[$(pane_argv 2 | effective MERCURY_SELF)]"
rm -f "$WORK/tmux.globals"

# ---- V15 (jaiharness RC2): init/repair publish only validated state and preserve every existing or late-created destination ----
H8="$WORK/home8"; mkdir -p "$H8"; nl_home="$H8/bad
home"
out="$(base "$H8" "$TEST_SHELL" "$INIT" "$nl_home" --layout v2 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$nl_home" ] && [ -z "$(ls -A "$H8")" ] && ok V15-fresh-init-unrepresentable-home-refused-before-any-write || no V15-fresh-init-unrepresentable-home-refused-before-any-write "rc=$rc exists=$([ -e "$nl_home" ] && echo yes || echo no) $(ls -A "$H8" | head -n 2 | tr '\n' ' ') $(printf '%s' "$out" | tail -n 1 | cut -c1-100)"
out="$(base "$H8" "$TEST_SHELL" "$INIT" "$H8/good" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(base "$H8" "$TEST_SHELL" -c 'source "$1"; mercury_home_boundary "$2"' _ "$LIB" "$H8/good" 2>&1)" = "" ] && ok V15-fresh-init-control-complete-home || no V15-fresh-init-control-complete-home "rc=$rc"
H9="$WORK/home9"; mkdir -p "$H9"; base "$H9" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 >/dev/null 2>&1; SELF9="$H9/.mercury/projects/mercury"
rm -f "$SELF9/project.md"; ln -s operator-owned-missing-target "$SELF9/project.md"; before="$(snapshot "$H9/.mercury")"
out="$(base "$H9" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -L "$SELF9/project.md" ] && [ "$(readlink "$SELF9/project.md")" = operator-owned-missing-target ] && [ "$(snapshot "$H9/.mercury")" = "$before" ] && ok V15-repair-preserves-existing-dangling-record-link || no V15-repair-preserves-existing-dangling-record-link "rc=$rc link=$([ -L "$SELF9/project.md" ] && echo kept || echo gone) $(printf '%s' "$out" | tail -n 1 | cut -c1-100)"
rm -f "$SELF9/project.md"; mkdir "$SELF9/project.md"; before="$(snapshot "$H9/.mercury")"
out="$(base "$H9" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -d "$SELF9/project.md" ] && [ "$(snapshot "$H9/.mercury")" = "$before" ] && ok V15-repair-refuses-existing-directory-destination || no V15-repair-refuses-existing-directory-destination "rc=$rc"
rmdir "$SELF9/project.md"
# a writer creates the record after the repair's checks and stage validation, immediately before the commit syscall
gate="$H9/.local/bin"; mkdir -p "$gate"; cat > "$gate/perl" <<'GATE'
#!/usr/bin/env bash
for a in "$@"; do case "$a" in *"self record commit"*) printf 'protocol_version: 1\nrecord: operator-owned-new-record\n\nPreserve the concurrent writer\n' > "$MTEST_LATE_TARGET"; printf '%s\n' "$MTEST_LATE_TARGET" > "$MTEST_LATE_HIT" ;; esac; done
exec /usr/bin/perl "$@"
GATE
chmod +x "$gate/perl"
rm -f "$WORK/late.hit"; out="$(base "$H9" env MTEST_LATE_TARGET="$SELF9/project.md" MTEST_LATE_HIT="$WORK/late.hit" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/late.hit" ] && [ "$rc" -ne 0 ] && grep -q 'operator-owned-new-record' "$SELF9/project.md" && ok V15-repair-refuses-late-created-record-atomically || no V15-repair-refuses-late-created-record-atomically "gate=$([ -f "$WORK/late.hit" ] && echo hit || echo not-hit) rc=$rc $(head -n 2 "$SELF9/project.md" | tr '\n' '|') $(printf '%s' "$out" | tail -n 1 | cut -c1-100)"
rm -f "$gate/perl"; ls -d "$H9/.mercury/projects"/.repair-* >/dev/null 2>&1 && no V15-repair-failure-leaves-no-stage "$(ls -d "$H9/.mercury/projects"/.repair-*)" || ok V15-repair-failure-leaves-no-stage
rm -f "$SELF9/project.md"; before="$(snapshot "$H9/.mercury")"
out="$(base "$H9" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$SELF9/project.md" ] && [ "$(printf '%s\n' "$(snapshot "$H9/.mercury")" | grep -v 'projects/mercury/project.md')" = "$(printf '%s\n' "$before" | grep -v 'projects/mercury/project.md')" ] && ok V15-ordinary-repair-control-writes-only-the-record || no V15-ordinary-repair-control-writes-only-the-record "rc=$rc"
rm -rf "$SELF9"; before="$(snapshot "$H9/.mercury")"; out="$(base "$H9" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$SELF9/project.md" ] && [ -f "$SELF9/HANDOFF.md" ] && [ -f "$SELF9/memory/INDEX.jaiharness.md" ] && ok V15-repair-recreates-absent-self-collab-with-baseline || no V15-repair-recreates-absent-self-collab-with-baseline "rc=$rc"
# the repair takes the home lock: a held lock refuses it with zero writes
rm -f "$SELF9/project.md"; before="$(snapshot "$H9/.mercury")"
perl -MFcntl=:flock,F_SETFD -e 'open(my $f,">>",$ARGV[0]) or die; flock($f,LOCK_EX) or die; fcntl($f,F_SETFD,0) or die; exec(@ARGV[1..$#ARGV]) ' "$H9/.mercury/.mercury-home.lock" "$TEST_SHELL" -c 'exec "$@"' _ env HOME="$H9" PATH="$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 > "$WORK/locked.out" 2>&1; rc=$?
[ "$rc" -ne 0 ] && grep -qi 'holds\|lock' "$WORK/locked.out" && [ "$(snapshot "$H9/.mercury")" = "$before" ] && ok V15-repair-refused-while-home-lock-held || no V15-repair-refused-while-home-lock-held "rc=$rc $(tail -n 1 "$WORK/locked.out" | cut -c1-120)"

# ---- V16 (jaiharness RC3): a v2 binding needs a present, valid record; an unsupported marker is never current v2 for writes ----
saved="$(cat "$V2/projects/alpha/project.md")"; rm -f "$V2/projects/alpha/project.md"
out="$(base "$H2" env MERCURY_AGENT=jaiharness MERCURY_HOME="$V2" MERCURY_COLLAB="$V2/projects/alpha" MERCURY_PROJECT_ID=alpha MERCURY_PROJECT_NAME="Old Alpha" MERCURY_REPO="$WORK/rA" MERCURY_APP="$ROOT" "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'record' && ! printf '%s' "$out" | grep -q 'record_source=launch-env' && ok V16-whoami-refuses-missing-v2-record || no V16-whoami-refuses-missing-v2-record "rc=$rc $(printf '%s' "$out" | grep 'record_source\|mercury:' | head -n 1 | cut -c1-120)"
printf '%s\n' "$saved" > "$V2/projects/alpha/project.md"
out="$(base "$H2" env MERCURY_AGENT=jaiharness MERCURY_HOME="$V2" MERCURY_COLLAB="$V2/projects/mercury" MERCURY_PROJECT_ID=bootstrap MERCURY_FIRST_CONTACT=1 MERCURY_APP="$ROOT" "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf "%s" "$out" | grep -qi "record" && ok V16-bootstrap-binding-no-longer-exempt || no V16-bootstrap-binding-no-longer-exempt "rc=$rc $out"
out="$(base "$H1" env MERCURY_PROJECTS_FILE="$H1/.config/mercury/projects.tsv" MERCURY_AGENT=jaiharness MERCURY_HOME="$H1/cA" MERCURY_COLLAB="$H1/cA" MERCURY_PROJECT_ID=alpha MERCURY_PROJECT_NAME=Alpha MERCURY_REPO="$WORK/rA" MERCURY_APP="$ROOT" "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok V16-legacy-binding-without-record-still-reads-launch-env || no V16-legacy-binding-without-record-still-reads-launch-env "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-100)"
marker_saved="$(cat "$V2/.mercury-home")"; printf 'protocol_version: 99\nlayout: 999\n' > "$V2/.mercury-home"; mkdir -p "$WORK/rUnknown"; before="$(snapshot "$V2")"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Unknown Layout" "$WORK/rUnknown" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && printf '%s' "$out" | grep -qi 'unsupported\|marker' && ok V16-registration-refused-under-unsupported-marker-zero-writes || no V16-registration-refused-under-unsupported-marker-zero-writes "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
mkdos "$WORK/d-unk.md" "Unknown Import" "$WORK/rUnknown"; out="$(base "$H2" "$TEST_SHELL" "$MERC" import "$WORK/d-unk.md" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && ok V16-import-refused-under-unsupported-marker-zero-writes || no V16-import-refused-under-unsupported-marker-zero-writes "rc=$rc"
out="$(base "$H2" "$TEST_SHELL" "$MERC" --select 3 --dry-run 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'unsupported\|marker' && ok V16-selection-refused-under-unsupported-marker || no V16-selection-refused-under-unsupported-marker "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
printf '%s\n' "$marker_saved" > "$V2/.mercury-home"
rm -f "$V2/projects/mercury/project.md"; before="$(snapshot "$V2")"; mkdir -p "$WORK/rNoSelf"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "No Self" "$WORK/rNoSelf" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && printf '%s' "$out" | grep -qi 'self record' && printf '%s' "$out" | grep -q -- '--layout v2' && ok V16-registration-refused-in-incomplete-home-names-repair || no V16-registration-refused-in-incomplete-home-names-repair "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
mkrecord "$V2/projects/mercury" mercury Mercury "$V2" 2026-08-01T00:00:00Z; sed -i 's/^created_by: add-project$/created_by: init/' "$V2/projects/mercury/project.md"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "No Self" "$WORK/rNoSelf" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$V2/projects/no-self/project.md" ] && ok V16-registration-control-after-repair || no V16-registration-control-after-repair "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"

# ---- V17 (jaiharness RD1): the repair baseline uses lstat semantics - links and their targets are left alone, absent files are
# created without clobbering a late arrival, and rollback removes only unchanged objects this repair created ----
H10="$WORK/home10"; mkdir -p "$H10"; base "$H10" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 >/dev/null 2>&1; SELF10="$H10/.mercury/projects/mercury"
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md"; ln -s "$WORK/outside-handoff" "$SELF10/HANDOFF.md"
out="$(base "$H10" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -L "$SELF10/HANDOFF.md" ] && [ "$(readlink "$SELF10/HANDOFF.md")" = "$WORK/outside-handoff" ] && [ ! -e "$WORK/outside-handoff" ] && [ -f "$SELF10/project.md" ] && [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'HANDOFF.md' && ok V17-dangling-baseline-link-left-alone-target-not-created || no V17-dangling-baseline-link-left-alone-target-not-created "rc=$rc link=$([ -L "$SELF10/HANDOFF.md" ] && echo kept || echo gone) outside=$([ -e "$WORK/outside-handoff" ] && echo created || echo absent) $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
rm -f "$SELF10/HANDOFF.md" "$SELF10/project.md"; rm -rf "$SELF10/memory"; mkdir -p "$WORK/outside-memory"; printf 'Operator content\n' > "$WORK/outside-memory/keep"; ln -s "$WORK/outside-memory" "$SELF10/memory"
out="$(base "$H10" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ "$(ls -A "$WORK/outside-memory" | tr '\n' ' ')" = "keep " ] && [ -L "$SELF10/memory" ] && [ -f "$SELF10/project.md" ] && [ "$rc" -eq 0 ] && ok V17-baseline-directory-link-never-written-through || no V17-baseline-directory-link-never-written-through "rc=$rc outside=[$(ls -A "$WORK/outside-memory" | tr '\n' ' ')]"
rm -f "$SELF10/memory"; mkdir -p "$SELF10/memory"; printf 'Operator baseline\n' > "$SELF10/HANDOFF.md"; cp "$SELF10/HANDOFF.md" "$WORK/handoff.before"; rm -f "$SELF10/project.md"
out="$(base "$H10" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && cmp -s "$SELF10/HANDOFF.md" "$WORK/handoff.before" && [ -f "$SELF10/memory/INDEX.jaiharness.md" ] && ok V17-existing-regular-baseline-retained-absent-created || no V17-existing-regular-baseline-retained-absent-created "rc=$rc"
# late baseline edit + late record at the exact commit gate: the record commit refuses, the changed HANDOFF survives, honest report
gate="$H10/.local/bin"; mkdir -p "$gate"; cat > "$gate/perl" <<'GATE'
#!/usr/bin/env bash
for a in "$@"; do case "$a" in *"self record commit"*) printf 'Operator late handoff, preserve this work\n' > "$MTEST_LATE_BASELINE"; printf 'Operator late record\n' > "$MTEST_LATE_TARGET"; printf 'hit\n' > "$MTEST_LATE_HIT" ;; esac; done
exec /usr/bin/perl "$@"
GATE
chmod +x "$gate/perl"
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md" "$WORK/late.hit"; rm -rf "$SELF10/notes"
out="$(base "$H10" env MTEST_LATE_BASELINE="$SELF10/HANDOFF.md" MTEST_LATE_TARGET="$SELF10/project.md" MTEST_LATE_HIT="$WORK/late.hit" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/late.hit" ] && [ "$rc" -ne 0 ] && [ "$(cat "$SELF10/HANDOFF.md" 2>/dev/null)" = "Operator late handoff, preserve this work" ] && [ "$(cat "$SELF10/project.md" 2>/dev/null)" = "Operator late record" ] && printf '%s' "$out" | grep -qi 'retained' && ok V17-rollback-retains-concurrently-changed-baseline-and-reports || no V17-rollback-retains-concurrently-changed-baseline-and-reports "gate=$([ -f "$WORK/late.hit" ] && echo hit || echo miss) rc=$rc handoff=[$(cat "$SELF10/HANDOFF.md" 2>/dev/null | head -n 1)] $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
[ ! -e "$SELF10/notes" ] && ok V17-rollback-removes-its-own-unchanged-additions || no V17-rollback-removes-its-own-unchanged-additions "notes=$([ -e "$SELF10/notes" ] && echo present || echo absent)"
ls -d "$H10/.mercury/projects"/.repair-* >/dev/null 2>&1 && no V17-failed-repair-leaves-no-stage || ok V17-failed-repair-leaves-no-stage
# a late record alone (baseline untouched by the writer): rollback removes exactly the repair's own additions
cat > "$gate/perl" <<'GATE'
#!/usr/bin/env bash
for a in "$@"; do case "$a" in *"self record commit"*) printf 'Operator late record\n' > "$MTEST_LATE_TARGET"; printf 'hit\n' > "$MTEST_LATE_HIT" ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md" "$WORK/late.hit"; rm -rf "$SELF10/notes" "$SELF10/log"
out="$(base "$H10" env MTEST_LATE_TARGET="$SELF10/project.md" MTEST_LATE_HIT="$WORK/late.hit" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/late.hit" ] && [ "$rc" -ne 0 ] && [ ! -e "$SELF10/HANDOFF.md" ] && [ ! -e "$SELF10/notes" ] && [ ! -e "$SELF10/log" ] && [ "$(cat "$SELF10/project.md" 2>/dev/null)" = "Operator late record" ] && ok V17-failure-after-scaffolding-exact-rollback-record-preserved || no V17-failure-after-scaffolding-exact-rollback-record-preserved "rc=$rc handoff=$([ -e "$SELF10/HANDOFF.md" ] && echo present || echo absent) log=$([ -e "$SELF10/log" ] && echo present || echo absent)"
rm -f "$gate/perl" "$SELF10/project.md"
out="$(base "$H10" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$SELF10/project.md" ] && [ -f "$SELF10/HANDOFF.md" ] && [ -d "$SELF10/log" ] && [ -f "$SELF10/log/handoff.jaiharness.md" ] && ok V17-ordinary-repair-control-scaffolds-absent-baseline || no V17-ordinary-repair-control-scaffolds-absent-baseline "rc=$rc"

# 2026-09-11T23:52:47-05:00 — protocol_version: 1
# V19: record ownership BEFORE publishing a baseline file. An edit just after link(2) succeeds is
# Operator content, even if it precedes the repair's next command; rollback must not adopt/delete it.
cat > "$gate/perl" <<'GATE'
#!/usr/bin/env bash
case "${MTEST_OWNERSHIP_MODE:-}" in
  early-edit)
    for a in "$@"; do
      case "$a" in
        *'link($ARGV[0],$ARGV[1]) or exit 1'*)
          target="${!#}"
          case "$target" in */HANDOFF.md)
            /usr/bin/perl "$@"; rc=$?
            if [ "$rc" -eq 0 ]; then
              printf 'Operator edit immediately after publication\n' > "$target"
              printf 'baseline link succeeded before edit\n' > "$MTEST_LATE_HIT"
            fi
            exit "$rc" ;;
          esac ;;
      esac
    done ;;
esac
for a in "$@"; do
  case "$a" in *'self record commit'*)
    printf 'Operator late record\n' > "$MTEST_LATE_TARGET"
    if [ "${MTEST_OWNERSHIP_MODE:-}" = retained-dir ]; then
      printf 'Operator new note\n' > "$MTEST_RETAINED_NOTE"
      printf 'note arrived before rollback\n' > "$MTEST_LATE_HIT"
    fi ;;
  esac
done
exec /usr/bin/perl "$@"
GATE
chmod +x "$gate/perl"
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md" "$WORK/ownership.hit"
out="$(base "$H10" env MTEST_OWNERSHIP_MODE=early-edit MTEST_LATE_TARGET="$SELF10/project.md" MTEST_LATE_HIT="$WORK/ownership.hit" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/ownership.hit" ] && [ "$rc" -ne 0 ] && [ "$(cat "$SELF10/HANDOFF.md" 2>/dev/null)" = 'Operator edit immediately after publication' ] && [ "$(cat "$SELF10/project.md" 2>/dev/null)" = 'Operator late record' ] && printf '%s' "$out" | grep -q 'retained (' && ok V19-edit-before-bookkeeping-retained || no V19-edit-before-bookkeeping-retained "gate=$([ -f "$WORK/ownership.hit" ] && echo hit || echo miss) rc=$rc handoff=[$(cat "$SELF10/HANDOFF.md" 2>/dev/null)]"
# The retained-directory report lives in the stage: keep it until rollback finishes, and still remove the stage.
rm -f "$SELF10/project.md" "$WORK/ownership.hit"; rm -rf "$SELF10/notes"
out="$(base "$H10" env MTEST_OWNERSHIP_MODE=retained-dir MTEST_LATE_TARGET="$SELF10/project.md" MTEST_LATE_HIT="$WORK/ownership.hit" MTEST_RETAINED_NOTE="$SELF10/notes/keep" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/ownership.hit" ] && [ "$rc" -ne 0 ] && [ "$(cat "$SELF10/notes/keep" 2>/dev/null)" = 'Operator new note' ] && printf '%s' "$out" | grep -q 'retained (' && ! printf '%s' "$out" | grep -q 'No such file or directory' && ! compgen -G "$H10/.mercury/projects/.repair-*" >/dev/null && ok V19-retained-directory-reported-before-stage-cleanup || no V19-retained-directory-reported-before-stage-cleanup "gate=$([ -f "$WORK/ownership.hit" ] && echo hit || echo miss) rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' '|')"
rm -f "$gate/perl"

# 2026-09-12T00:07:52-05:00 — protocol_version: 1
# V20: the public pathname can change after the complete rollback fingerprint. Park, recheck,
# and restore changed content without replacing a writer that claims the original name meanwhile.
cat > "$gate/perl" <<'GATE'
#!/usr/bin/env bash
last="${!#}"
for a in "$@"; do
  case "$a" in
    *'self record commit'*) printf 'Operator late record\n' > "$MTEST_LATE_TARGET" ;;
    *'lstat($ARGV[0])'*)
      case "$last" in */projects/mercury/HANDOFF.md)
        if [ "${MTEST_ROLLBACK_MODE:-}" = after-check ]; then printf '%s\n' "$last" > "$MTEST_LAST_CHECK"; fi ;;
      esac ;;
    *'repair rollback park'*)
      if [ "${MTEST_ROLLBACK_MODE:-}" = park-refusal ]; then printf 'park refused\n' > "$MTEST_LATE_HIT"; exit 1; fi
      if [ "${MTEST_ROLLBACK_MODE:-}" = restore-conflict ]; then
        /usr/bin/perl "$@"; rc=$?
        if [ "$rc" -eq 0 ]; then
          printf 'Operator content in parked object\n' > "$last"
          printf 'Operator replacement at original name\n' > "$MTEST_PUBLIC_FILE"
          printf '%s\n' "$last" > "$MTEST_LATE_HIT"
        fi
        exit "$rc"
      fi ;;
  esac
done
exec /usr/bin/perl "$@"
GATE
cat > "$gate/cksum" <<'GATE'
#!/usr/bin/env bash
/usr/bin/cksum "$@"; rc=$?
if [ -f "$MTEST_LAST_CHECK" ]; then
  p="$(cat "$MTEST_LAST_CHECK")"; rm -f "$MTEST_LAST_CHECK"
  printf 'Operator edit after complete fingerprint\n' > "$p"; printf 'hit\n' > "$MTEST_LATE_HIT"
fi
exit "$rc"
GATE
chmod +x "$gate/perl" "$gate/cksum"
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md" "$WORK/rollback.hit" "$WORK/last-check"
out="$(base "$H10" env MTEST_ROLLBACK_MODE=after-check MTEST_LATE_TARGET="$SELF10/project.md" MTEST_LAST_CHECK="$WORK/last-check" MTEST_LATE_HIT="$WORK/rollback.hit" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/rollback.hit" ] && [ "$rc" -ne 0 ] && [ "$(cat "$SELF10/HANDOFF.md" 2>/dev/null)" = 'Operator edit after complete fingerprint' ] && printf '%s' "$out" | grep -q 'retained (' && ! compgen -G "$H10/.mercury/projects/.repair-*" >/dev/null && ok V20-edit-after-complete-fingerprint-restored || no V20-edit-after-complete-fingerprint-restored "gate=$([ -f "$WORK/rollback.hit" ] && echo hit || echo miss) rc=$rc handoff=[$(cat "$SELF10/HANDOFF.md" 2>/dev/null)]"
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md" "$WORK/rollback.hit"
out="$(base "$H10" env MTEST_ROLLBACK_MODE=restore-conflict MTEST_LATE_TARGET="$SELF10/project.md" MTEST_PUBLIC_FILE="$SELF10/HANDOFF.md" MTEST_LAST_CHECK="$WORK/last-check" MTEST_LATE_HIT="$WORK/rollback.hit" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
parked="$(cat "$WORK/rollback.hit" 2>/dev/null)"
[ -n "$parked" ] && [ "$rc" -ne 0 ] && [ "$(cat "$SELF10/HANDOFF.md" 2>/dev/null)" = 'Operator replacement at original name' ] && [ "$(cat "$parked" 2>/dev/null)" = 'Operator content in parked object' ] && printf '%s' "$out" | grep -Fq "$parked" && ok V20-restore-conflict-retains-both-objects-with-recovery-path || no V20-restore-conflict-retains-both-objects-with-recovery-path "gate=$([ -f "$WORK/rollback.hit" ] && echo hit || echo miss) rc=$rc recovery=[$parked]"
# Remove only this fixture's reported recovery stage before the next independent case.
case "$parked" in "$H10/.mercury/projects/.repair-"*/parked.*) rm -rf -- "${parked%/*}" ;; esac
rm -f "$SELF10/project.md" "$SELF10/HANDOFF.md" "$WORK/rollback.hit"
out="$(base "$H10" env MTEST_ROLLBACK_MODE=park-refusal MTEST_LATE_TARGET="$SELF10/project.md" MTEST_LAST_CHECK="$WORK/last-check" MTEST_LATE_HIT="$WORK/rollback.hit" "$TEST_SHELL" "$INIT" "$H10/.mercury" --layout v2 2>&1)"; rc=$?
[ -f "$WORK/rollback.hit" ] && [ "$rc" -ne 0 ] && [ -f "$SELF10/HANDOFF.md" ] && printf '%s' "$out" | grep -q 'retained (' && ! compgen -G "$H10/.mercury/projects/.repair-*" >/dev/null && ok V20-park-failure-retains-public-file || no V20-park-failure-retains-public-file "gate=$([ -f "$WORK/rollback.hit" ] && echo hit || echo miss) rc=$rc"
rm -f "$gate/perl" "$gate/cksum"

# ---- V18 (jaiharness RD2): the marker has ONE interpretation - a single protocol_version and a single layout value; duplicates,
# conflicts and unknown content refuse every v2 read/write path before writes ----
marker_saved="$(cat "$V2/.mercury-home")"; mkdir -p "$WORK/rAmb"
check_marker_refused() { # NAME MARKER-CONTENT
  local name="$1" before out rc
  printf '%s' "$2" > "$V2/.mercury-home"; before="$(snapshot "$V2")"
  out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Ambiguous $name" "$WORK/rAmb" 2>&1)"; rc=$?
  if [ "$rc" -eq 2 ] && [ "$(snapshot "$V2")" = "$before" ] && printf '%s' "$out" | grep -qi 'marker'; then ok "V18-registration-refused-$name"; else no "V18-registration-refused-$name" "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"; fi
  out="$(base "$H2" "$TEST_SHELL" "$MERC" --select 3 --dry-run 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'marker' && ok "V18-selection-refused-$name" || no "V18-selection-refused-$name" "rc=$rc"
  out="$(base "$H2" "$TEST_SHELL" "$INIT" "$V2" --refresh 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'marker' && [ "$(snapshot "$V2")" = "$before" ] && ok "V18-refresh-fails-$name" || no "V18-refresh-fails-$name" "rc=$rc $(printf '%s' "$out" | grep -i marker | head -n 1 | cut -c1-120)"
}
check_marker_refused conflicting-layout 'protocol_version: 1
layout: 2
layout: 999
'
check_marker_refused duplicate-version 'protocol_version: 1
protocol_version: 1
layout: 2
'
check_marker_refused unknown-field 'protocol_version: 1
layout: 2
migration: pending
'
printf 'protocol_version: 1\nlayout: 2\nlayout: 999\n' > "$V2/.mercury-home"; rm -f "$V2/projects/mercury/project.md"; before="$(snapshot "$V2")"
out="$(base "$H2" "$TEST_SHELL" "$INIT" "$V2" --layout v2 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snapshot "$V2")" = "$before" ] && printf '%s' "$out" | grep -qi 'marker' && ok V18-repair-refused-under-ambiguous-marker-zero-writes || no V18-repair-refused-under-ambiguous-marker-zero-writes "rc=$rc"
out="$(base "$H2" env MERCURY_AGENT=jaiharness MERCURY_HOME="$V2" MERCURY_COLLAB="$V2/projects/alpha" MERCURY_PROJECT_ID=alpha MERCURY_APP="$ROOT" "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'marker' && ok V18-whoami-refused-under-ambiguous-marker || no V18-whoami-refused-under-ambiguous-marker "rc=$rc"
out="$(base "$H2" env MERCURY_HOME="$V2" MERCURY_COLLAB="$V2" "$TEST_SHELL" "$DOC" --project alpha 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'marker' && ok V18-doctor-project-refused-under-ambiguous-marker || no V18-doctor-project-refused-under-ambiguous-marker "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
printf '%s\n' "$marker_saved" > "$V2/.mercury-home"; mkrecord "$V2/projects/mercury" mercury Mercury "$V2" 2026-08-01T00:00:00Z; sed -i 's/^created_by: add-project$/created_by: init/' "$V2/projects/mercury/project.md"
out="$(base "$H2" "$TEST_SHELL" "$MERC" add-project "Ambiguous control" "$WORK/rAmb" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$V2/projects/ambiguous-control/project.md" ] && ok V18-correct-marker-control-registers || no V18-correct-marker-control-registers "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
out="$(base "$H1" env MERCURY_PROJECTS_FILE="$H1/.config/mercury/projects.tsv" "$TEST_SHELL" "$MERC" --select 3 --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf "%s" "$out" | grep -q "mercury migrate layout --dry-run" && ok V18-legacy-home-without-marker-routes-migration || no V18-legacy-home-without-marker-routes-migration "rc=$rc $out"

# ---- V13 (jaiharness R6): the retention/canary evidence detects structure and content changes, not only record files ----
T="$WORK/canary"; mkdir -p "$T/projects/alpha"; printf 'x\n' > "$T/projects/alpha/project.md"; s1="$(snapshot "$T")"
mkdir "$T/projects/empty-claim"; s2="$(snapshot "$T")"; printf 'y\n' > "$T/projects/alpha/HANDOFF.md"; s3="$(snapshot "$T")"; printf 'z\n' > "$T/projects/alpha/HANDOFF.md"; s4="$(snapshot "$T")"
[ "$s1" != "$s2" ] && [ "$s2" != "$s3" ] && [ "$s3" != "$s4" ] && [ "$(snapshot "$WORK/absent-tree")" = absent ] && ok V13-retention-evidence-detects-dirs-files-and-content || no V13-retention-evidence-detects-dirs-files-and-content

printf '\nrecords: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
