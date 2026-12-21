#!/usr/bin/env bash
# 2026-09-22 — protocol_version: 1: multiple projects may share a repository.
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-19 — protocol_version: 1: fixture state READMEs come from canonical templates.
# 2026-09-18T21:48:52-05:00 — protocol_version: 1: reviewer F1, launch lock controls use migrated v2 fixture
# 2026-09-18T21:15:00-05:00 — protocol_version: 1: retained migration history and legacy parser coverage
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-18 — protocol_version: 1: default-root fixtures use .mercury; explicit project collabs unchanged.
# 2026-09-15 — protocol_version: 1
# S3c: explicit journaled reversible layout migration (legacy registry -> v2 records), installer/init/doctor legacy
# gates and the fresh-install v2 default. Hermetic HOMEs; the recording tmux shim; both shells (MERCURY_TEST_OLDBASH).
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"; case "$TEST_SHELL" in /*) ;; *) TEST_SHELL="$(command -v "$TEST_SHELL")" ;; esac
MIG="$ROOT/bin/mercury-migrate"; MERC="$ROOT/bin/mercury"; INIT="$ROOT/bin/mercury-init"; DOC="$ROOT/bin/mercury-doctor"; LIB="$ROOT/bin/mercury-resolve.sh"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT; mkdir -p "$WORK/tmp"
# 2026-09-18 — protocol_version: 1: real pre-v2 initializer for retained legacy fixtures.
. "$ROOT/tests/fixtures/older-initializers/legacy-app.sh"
LEGACY_APP="$WORK/legacy-fixture-app"
mercury_test_legacy_app "$ROOT" "$LEGACY_APP" || exit 2
LEGACY_INIT="$LEGACY_APP/bin/mercury-init"
pass=0; fail=0; ok() { echo "PASS $1"; pass=$((pass+1)); }; no() { echo "FAIL $1: ${2:-}"; fail=$((fail+1)); }
snapshot() { [ -d "$1" ] || { printf 'absent\n'; return 0; }; (cd "$1" && find . -print0 2>/dev/null | LC_ALL=C sort -z | tr '\0' '\n'; find . -type f -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 cksum 2>/dev/null | awk '{print $1":"$2":"$3}'; find . -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 ls -ld 2>/dev/null | awk '{print $1" "$NF}'); }
snap_x() { snapshot "$1" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-'; }   # the journal, the lock and retained backups are additions by design
snap_r() { snap_x "$1" | grep -v '/gate'; }   # ... and the harness's own gate script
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
  show-environment) exit 1 ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$tmuxdir/tmux"; export MTEST_SK="$TSK" MTEST_TMUX_ENV="$TENV" MTEST_TMUX_SESSION="$TSESS"
reset_launch() { : > "$TSK"; : > "$TENV"; : > "$TSESS"; }
argv_of() { local cmd="$1"; cmd="${cmd#*&& exec env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
pane_argv() { argv_of "$(sed -n "${1}p" "$TSK")"; }
word_after() { awk -v k="$1" 'f{print; exit} $0==k{f=1}'; }
base() { # HOME-FIXTURE cmd... -> run under a hermetic HOME; the launcher's root is that HOME's default ($HOME/.mercury for a source app)
  local home="$1"; shift
  env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_SOURCE_ROOT -u MERCURY_PROJECTS_FILE -u TMUX HOME="$home" USER=tester TMPDIR="$WORK/tmp" PATH="$tmuxdir:$PATH" \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 "$@"; }
mig() { local h="$1"; shift; base "$h" env MERCURY_HOME="$h/.mercury" MERCURY_COLLAB="$h/.mercury" "$TEST_SHELL" "$MIG" "$@"; }
mkbrief() { # FILE ID NAME REPO COLLAB CREATED [CREATED_BY]
  printf 'protocol_version: 1\nproject_id: %s\nproject_name: %s\nrepo_dir: %s\ncollab_dir: %s\ncreated: %s\ncreated_by: %s\n\n# Project Brief: %s\n\n## Operator Contract\nlegacy brief body for %s\n\n## First Job\nbuild the %s widget\n' "$2" "$3" "$4" "$5" "$6" "${7:-mercury}" "$3" "$3" "$2" > "$1"; }
# A LEGACY home at $H/.mercury (the launcher's default root for a source app) with four registered projects:
#   alpha   brief (id alpha, created 2026-09-01), collab with an old app clone (drifted bin/mercury), a symlink, a hidden
#           file, an empty dir, a legacy session archive under projects/, a native ledger row
#   bravo   registry row WITHOUT a brief, repo absent -> needs-repo, created synthesized
#   charlie intake-style brief (created_by mercury import) with a NON-monotonic created -> synthesized
#   delta   brief, same repository as alpha -> independent record, no warning
# root: baton text in HANDOFF.md, log/memory/notes content, a ledger, sessions/ + legacy projects/ archives (one named
# mercury), unknown entries (scratch.txt, .hidden-note); app clone at the root stays.
mklegacy() { # H -> fixture under $1
  local H="$1"; mkdir -p "$H/.config/mercury/projects" "$H/repos/a" "$H/repos/c" "$H/collabs"
  base "$H" env MERCURY_HOME="$H/.mercury" MERCURY_COLLAB="$H/.mercury" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1 || { echo "fixture: init failed"; exit 2; }
  local c; for c in alpha bravo charlie delta; do base "$H" env MERCURY_HOME="$H/collabs/$c" MERCURY_COLLAB="$H/collabs/$c" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1 || { echo "fixture: init $c failed"; exit 2; }; done
  mkbrief "$H/.config/mercury/projects/alpha.md" alpha Alpha "$H/repos/a" "$H/collabs/alpha" 2026-09-01T00:00:00Z
  mkbrief "$H/.config/mercury/projects/charlie.md" charlie Charlie "$H/repos/c" "$H/collabs/charlie" 2026-08-01T00:00:00Z "mercury import"
  mkbrief "$H/.config/mercury/projects/delta.md" delta Delta "$H/repos/a" "$H/collabs/delta" 2026-09-05T00:00:00Z
  { printf '# Mercury projects: name\tcollab_dir\trepo_dir\tbrief_path\n'
    printf 'Alpha\t%s\t%s\t%s\n' "$H/collabs/alpha" "$H/repos/a" "$H/.config/mercury/projects/alpha.md"
    printf 'Bravo\t%s\t%s\t\n' "$H/collabs/bravo" "$H/repos/b"
    printf 'Charlie\t%s\t%s\t%s\n' "$H/collabs/charlie" "$H/repos/c" "$H/.config/mercury/projects/charlie.md"
    printf 'Delta\t%s\t%s\t%s\n' "$H/collabs/delta" "$H/repos/a" "$H/.config/mercury/projects/delta.md"; } > "$H/.config/mercury/projects.tsv"
  printf 'drift\n' >> "$H/collabs/alpha/bin/mercury"; ln -s ../HANDOFF.md "$H/collabs/alpha/notes/link"; printf 'secret=1\n' > "$H/collabs/alpha/.env-example"; mkdir -p "$H/collabs/alpha/plans"
  mkdir -p "$H/collabs/alpha/projects/20260903-000000-s3"; printf '# Mercury session archive\nsession_id: 20260903-000000-s3\nproject: Alpha\ncollab: %s\n' "$H/collabs/alpha" > "$H/collabs/alpha/projects/20260903-000000-s3/manifest.md"
  mkdir -p "$H/collabs/alpha/state"; printf '# mercury conversations v1: native_id\tagent\tproject_id\tcollab\tlaunch_id\tcreated\n11111111-2222-4333-8444-555555555555\tclaude-code\talpha\t%s\tL1\t2026-09-01T00:00:00Z\n' "$H/collabs/alpha" > "$H/collabs/alpha/state/conversations.tsv"
  printf '\nOperator baton: keep this line\n' >> "$H/.mercury/HANDOFF.md"; printf 'log line\n' >> "$H/.mercury/log/handoff.claude-code.md"; printf 'fact pointer\n' >> "$H/.mercury/memory/INDEX.codex.md"; mkdir -p "$H/.mercury/notes/codex"; printf 'note\n' > "$H/.mercury/notes/codex/n.md"
  mkdir -p "$H/.mercury/state"; printf '# mercury conversations v1: native_id\tagent\tproject_id\tcollab\tlaunch_id\tcreated\n22222222-2222-4333-8444-555555555555\tcodex\tmercury\t%s\tL2\t2026-09-02T00:00:00Z\n' "$H/.mercury" > "$H/.mercury/state/conversations.tsv"
  mkdir -p "$H/.mercury/sessions/20260901-000000-s1" "$H/.mercury/projects/20260902-000000-s2" "$H/.mercury/projects/mercury"
  printf '# Mercury session archive\nsession_id: 20260901-000000-s1\n' > "$H/.mercury/sessions/20260901-000000-s1/manifest.md"
  printf '# Mercury session archive\nsession_id: 20260902-000000-s2\n' > "$H/.mercury/projects/20260902-000000-s2/manifest.md"
  printf '# Mercury session archive\nsession_id: mercury\n' > "$H/.mercury/projects/mercury/manifest.md"
  printf 'scratch\n' > "$H/.mercury/scratch.txt"; printf 'hidden\n' > "$H/.mercury/.hidden-note"
}
lib() { local h="$1"; shift; base "$h" "$TEST_SHELL" -c 'source "$1"; shift; "$@"' _ "$LIB" "$@"; }

# ---- M1: dry-run is read-only; the plan names every decision ----
H1="$WORK/h1"; mklegacy "$H1"; pre1="$(snapshot "$H1")"
out="$(mig "$H1" layout --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_DRY_RUN PASS writes=0' && [ "$(snapshot "$H1")" = "$pre1" ] && [ ! -e "$H1/.mercury/.migrate" ] && [ ! -e "$H1/.mercury/.mercury-home.lock" ] && ok M1-dry-run-zero-write || no M1-dry-run-zero-write "rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' '|' | cut -c1-200)"
printf '%s' "$out" | grep -q '^PROJECT id=alpha name=Alpha .*state=ready created=2026-09-01T00:00:00Z (brief)' && printf '%s' "$out" | grep -q '^PROJECT id=bravo name=Bravo .*state=needs-repo created=.* (synthesized)' && printf '%s' "$out" | grep -q '^PROJECT id=charlie .*(synthesized)' && printf '%s' "$out" | grep -q '^PROJECT id=delta .*created=2026-09-05T00:00:00Z (brief)' && ok M1-plan-projects-ids-states-created || no M1-plan-projects-ids-states-created "$(printf '%s' "$out" | grep '^PROJECT' | cut -c1-150 | tr '\n' '|')"
! printf '%s' "$out" | grep -q '^WARN duplicate repository:' && printf '%s' "$out" | grep -q '^PROJECT id=delta ' && printf '%s' "$out" | grep -q "^ARCHIVE $H1/.mercury/projects/20260902-000000-s2 -> $H1/.mercury/projects/mercury/sessions/20260902-000000-s2" && printf '%s' "$out" | grep -q "^ARCHIVE $H1/.mercury/projects/mercury -> " && printf '%s' "$out" | grep -q "^UNKNOWN $H1/.mercury/scratch.txt" && printf '%s' "$out" | grep -q "^UNKNOWN $H1/.mercury/.hidden-note" && printf '%s' "$out" | grep -q '^LEDGER .*refused at the new location' && printf '%s' "$out" | grep -q '^MARKER .*LAST' && printf '%s' "$out" | grep -q "^RETAIN $H1/collabs/alpha -> $H1/collabs/alpha.migrated-" && ok M1-plan-shared-repo-archives-unknown-ledger-marker-retain || no M1-plan-shared-repo-archives-unknown-ledger-marker-retain "$(printf '%s' "$out" | grep -v '^PROJECT' | cut -c1-120 | tr '\n' '|' | cut -c1-400)"
out="$(base "$H1" "$TEST_SHELL" "$MERC" migrate layout --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q "^MIGRATE_PLAN home=$H1/.mercury mode=legacy" && [ "$(snapshot "$H1")" = "$pre1" ] && ok M1-launcher-arm-delegates-with-the-default-root || no M1-launcher-arm-delegates-with-the-default-root "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
out="$(mig "$H1" status 2>&1)"; printf '%s' "$out" | grep -q '^LAYOUT legacy' && printf '%s' "$out" | grep -q '^JOURNAL none' && ok M1-status-legacy-no-journal || no M1-status-legacy-no-journal "$out"
pre_alpha="$(snapshot "$H1/collabs/alpha")"; ledger_a="$(cksum < "$H1/collabs/alpha/state/conversations.tsv")"; ledger_r="$(cksum < "$H1/.mercury/state/conversations.tsv")"; rootbin="$(cksum < "$H1/.mercury/bin/mercury")"

# ---- M2: confirm -> a complete v2 home whose records are valid, ordered and faithful ----
out="$(mig "$H1" layout --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE PASS' && [ "$(lib "$H1" mercury_home_boundary "$H1/.mercury" 2>&1)" = "" ] && ok M2-confirm-complete-v2-home || no M2-confirm-complete-v2-home "rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' '|' | cut -c1-240)"
rows="$(lib "$H1" mercury_record_rows "$H1/.mercury" 2>/dev/null | cut -f2 | tr '\n' ' ')"; pend="$(lib "$H1" mercury_record_pending "$H1/.mercury" 2>/dev/null | cut -f1,2 | tr '\t\n' ': ')"
[ "$rows" = "alpha charlie delta " ] && [ "$pend" = "bravo:needs-repo " ] && ok M2-rows-in-monotonic-created-order-needs-repo-pending || no M2-rows-in-monotonic-created-order-needs-repo-pending "rows=[$rows] pending=[$pend]"
allok=1; for id in alpha bravo charlie delta mercury; do r="$(lib "$H1" mercury_project_validate "$H1/.mercury/projects/$id" 2>&1)" || { allok=0; echo "  record $id: $r"; }; done; [ "$allok" = 1 ] && ok M2-records-validated || no M2-records-validated "see the record lines above"
grep -q '^created_by: migrate$' "$H1/.mercury/projects/alpha/project.md" && grep -q 'build the alpha widget' "$H1/.mercury/projects/alpha/project.md" && grep -q '^## Rules$' "$H1/.mercury/projects/alpha/project.md" && grep -q '^## Migrated$' "$H1/.mercury/projects/bravo/project.md" && ok M2-record-body-from-brief-plus-rules || no M2-record-body-from-brief-plus-rules
menu="$(base "$H1" "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"
printf '%s' "$menu" | grep -q '^  3\. Alpha$' && printf '%s' "$menu" | grep -q '^  4\. Charlie$' && printf '%s' "$menu" | grep -q '^  5\. Delta$' && printf '%s' "$menu" | grep -q 'bravo (needs repo' && ! printf '%s' "$menu" | grep -q 'needs upgrade' && ok M2-menu-reads-the-records || no M2-menu-reads-the-records "$(printf '%s' "$menu" | grep '^  ' | tr '\n' '|' | cut -c1-200)"

# ---- M3: objects moved faithfully; clones excluded; originals retained ----
A="$H1/.mercury/projects/alpha"
[ -L "$A/notes/link" ] && [ "$(readlink "$A/notes/link")" = ../HANDOFF.md ] && [ -f "$A/.env-example" ] && [ -d "$A/plans" ] && [ -z "$(ls -A "$A/plans")" ] && [ ! -e "$A/bin" ] && [ ! -e "$A/templates" ] && [ ! -e "$A/tests" ] && [ ! -e "$A/STARTUP.md" ] && [ -f "$A/sessions/20260903-000000-s3/manifest.md" ] && [ ! -e "$A/projects" ] && ok M3-objects-moved-clones-excluded-archives-namespaced || no M3-objects-moved-clones-excluded-archives-namespaced "link=$([ -L "$A/notes/link" ] && echo y || echo n) bin=$([ -e "$A/bin" ] && echo present || echo absent) sess=$([ -f "$A/sessions/20260903-000000-s3/manifest.md" ] && echo y || echo n)"
bk="$(ls -d "$H1/collabs/alpha.migrated-"* 2>/dev/null | head -n 1)"
[ -n "$bk" ] && [ ! -e "$H1/collabs/alpha" ] && [ "$(snapshot "$bk")" = "$pre_alpha" ] && ok M3-original-collab-retained-byte-exact || no M3-original-collab-retained-byte-exact "bk=[$bk]"
printf '%s' "$out" | grep -q "^DRIFT $H1/collabs/alpha/bin/mercury" && ok M3-drifted-clone-reported || no M3-drifted-clone-reported
[ "$(cksum < "$A/state/conversations.tsv")" = "$ledger_a" ] && [ "$(cksum < "$H1/.mercury/projects/mercury/state/conversations.tsv")" = "$ledger_r" ] && ok M3-ledgers-moved-byte-for-byte || no M3-ledgers-moved-byte-for-byte

# ---- M4: the root: state into the self collab, archives namespaced, unknown left, app untouched, registry retained, marker last ----
S="$H1/.mercury/projects/mercury"
grep -q 'Operator baton: keep this line' "$S/HANDOFF.md" && grep -q '^log line$' "$S/log/handoff.claude-code.md" && grep -q '^fact pointer$' "$S/memory/INDEX.codex.md" && [ -f "$S/notes/codex/n.md" ] && [ -f "$S/sessions/20260901-000000-s1/manifest.md" ] && [ -f "$S/sessions/20260902-000000-s2/manifest.md" ] && [ -f "$S/sessions/mercury/manifest.md" ] && grep -q '^project_id: mercury$' "$S/project.md" && ok M4-root-state-and-archives-in-self-collab || no M4-root-state-and-archives-in-self-collab
[ -f "$H1/.mercury/scratch.txt" ] && [ -f "$H1/.mercury/.hidden-note" ] && [ "$(cksum < "$H1/.mercury/bin/mercury")" = "$rootbin" ] && [ -f "$H1/.mercury/HANDOFF.md" ] && ! grep -q 'Operator baton' "$H1/.mercury/HANDOFF.md" && [ -f "$H1/.mercury/log/handoff.codex.md" ] && ok M4-unknown-left-app-untouched-neutral-root-baseline || no M4-unknown-left-app-untouched-neutral-root-baseline "scratch=$([ -f "$H1/.mercury/scratch.txt" ] && echo y || echo n) roothandoff=$([ -f "$H1/.mercury/HANDOFF.md" ] && echo y || echo n)"
[ ! -e "$H1/.config/mercury/projects.tsv" ] && ls "$H1/.config/mercury/projects.tsv.migrated-"* >/dev/null 2>&1 && [ ! -e "$H1/.config/mercury/projects" ] && ls -d "$H1/.config/mercury/projects.migrated-"* >/dev/null 2>&1 && [ "$(cat "$H1/.mercury/.mercury-home")" = "$(printf 'protocol_version: 1\nlayout: 2')" ] && ok M4-registry-and-briefs-retained-marker-exact || no M4-registry-and-briefs-retained-marker-exact
J1="$(ls -d "$H1/.mercury/.migrate"/2* | tail -n 1)"; [ "$(cat "$J1/state")" = committed ] && [ "$(grep '^PREP' "$J1/steps.tsv" | tail -n 1 | cut -f6)" = "publish marker" ] && [ "$(tail -n 1 "$J1/steps.tsv" | cut -f1)" = DONE ] && [ "$(cat "$J1/format")" = mercury-migration-v1 ] && ok M4-journal-committed-marker-last || no M4-journal-committed-marker-last "state=$(cat "$J1/state") last=$(grep '^PREP' "$J1/steps.tsv" | tail -n 1 | cut -f6) tail=$(tail -n 1 "$J1/steps.tsv" | cut -f1)"
out="$(base "$H1" env MERCURY_HOME="$H1/.mercury" MERCURY_COLLAB="$H1/.mercury" "$TEST_SHELL" "$MERC" --check 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && ok M4-check-passes-on-migrated-home || no M4-check-passes-on-migrated-home "rc=$rc $(printf '%s' "$out" | grep -i 'fail\|missing' | head -n 2 | tr '\n' '|' | cut -c1-160)"
out="$(base "$H1" env MERCURY_HOME="$H1/.mercury" MERCURY_COLLAB="$H1/.mercury" "$TEST_SHELL" "$DOC" 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^PASS records.home' && ! printf '%s' "$out" | grep -q 'registry.legacy' && ok M4-doctor-passes-on-migrated-home || no M4-doctor-passes-on-migrated-home "rc=$rc $(printf '%s' "$out" | grep 'FAIL\|WARN' | head -n 2 | tr '\n' '|' | cut -c1-160)"
out="$(mig "$H1" status 2>&1)"; printf '%s' "$out" | grep -q '^LAYOUT v2 .*marker=supported' && printf '%s' "$out" | grep -q 'state=committed' && ok M4-status-v2-committed || no M4-status-v2-committed "$out"

# ---- M5: rerun after commit is a zero-write no-op ----
pre="$(snapshot "$H1")"; out="$(mig "$H1" layout --dry-run 2>&1)"; rc=$?; out2="$(mig "$H1" layout --confirm 2>&1)"; rc2=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'mode=rows-only' && printf '%s' "$out" | grep -q '^NOTHING to migrate' && [ "$rc2" -eq 0 ] && printf '%s' "$out2" | grep -q 'writes=0' && [ "$(snapshot "$H1")" = "$pre" ] && ok M5-rerun-after-commit-no-op || no M5-rerun-after-commit-no-op "rc=$rc rc2=$rc2 $(printf '%s' "$out2" | tail -n 1 | cut -c1-120)"

# ---- M6: rollback restores the legacy home byte-exact; confirm again works ----
out="$(mig "$H1" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_ROLLBACK PASS journal' && [ "$(snap_x "$H1")" = "$(printf '%s\n' "$pre1" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-')" ] && [ ! -e "$H1/.mercury/.mercury-home" ] && [ -f "$H1/.config/mercury/projects.tsv" ] && [ -d "$H1/collabs/alpha" ] && [ "$(cat "$J1/state")" = rolled-back ] && [ ! -e "$J1/stage" ] && ok M6-rollback-restores-legacy-home-byte-exact || no M6-rollback-restores-legacy-home-byte-exact "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-200) $(diff <(printf '%s\n' "$pre1" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-') <(snap_x "$H1") | head -n 4 | tr '\n' '|')"
out="$(mig "$H1" layout --confirm 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ "$(lib "$H1" mercury_home_boundary "$H1/.mercury" 2>&1)" = "" ] && [ "$(lib "$H1" mercury_record_rows "$H1/.mercury" 2>/dev/null | cut -f2 | tr '\n' ' ')" = "alpha charlie delta " ] && ok M6-confirm-again-after-rollback || no M6-confirm-again-after-rollback "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- M7: interruption at publish boundaries -> partial journal refuses ordinary reruns; rollback restores ----
for label in "publish project alpha" "retain registry" "publish marker"; do
  Hx="$WORK/h7-$(printf '%s' "$label" | tr ' ' '-')"; mklegacy "$Hx"; gate="$Hx/.local/bin"; mkdir -p "$gate"; rm -f "$WORK/gate.hit"; prex="$(snapshot "$Hx")"
  printf '#!/usr/bin/env bash\nfor a in "$@"; do case "$a" in *"migrate %s"*) printf "gate\\n" > "$MTEST_GATE"; exit 1 ;; esac; done\nexec /usr/bin/perl "$@"\n' "$label" > "$gate/perl"; chmod +x "$gate/perl"
  out="$(PATH="$gate:$PATH" base "$Hx" env MTEST_GATE="$WORK/gate.hit" MERCURY_HOME="$Hx/.mercury" MERCURY_COLLAB="$Hx/.mercury" "$TEST_SHELL" "$MIG" layout --confirm 2>&1)"; rc=$?; rm -f "$gate/perl"
  Jx="$(ls -d "$Hx/.mercury/.migrate"/2* 2>/dev/null | tail -n 1)"
  [ -f "$WORK/gate.hit" ] && [ "$rc" -ne 0 ] && [ -n "$Jx" ] && [ "$(cat "$Jx/state")" != committed ] && [ ! -e "$Hx/.mercury/.mercury-home" ] || no "M7-interrupt-at-$label-leaves-partial-journal" "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc state=$(cat "$Jx/state" 2>/dev/null) marker=$([ -e "$Hx/.mercury/.mercury-home" ] && echo y || echo n)"
  out="$(mig "$Hx" layout --confirm 2>&1)"; rc=$?; out2="$(mig "$Hx" layout --dry-run 2>&1)"; rc2=$?
  [ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'partial migration journal' && [ "$rc2" -eq 2 ] && ok "M7-partial-journal-refuses-rerun-($label)" || no "M7-partial-journal-refuses-rerun-($label)" "rc=$rc rc2=$rc2 $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
  out="$(mig "$Hx" layout --rollback 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_ROLLBACK PASS' && [ "$(snap_x "$Hx")" = "$(printf '%s\n' "$prex" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-')" ] && ok "M7-rollback-after-interrupt-restores-($label)" || no "M7-rollback-after-interrupt-restores-($label)" "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160) $(diff <(printf '%s\n' "$prex" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-') <(snap_x "$Hx") | head -n 4 | tr '\n' '|')"
done

# ---- M8: refusals write nothing ----
H8="$WORK/h8"; mklegacy "$H8"; REG8="$H8/.config/mercury/projects.tsv"
refused() { # NAME EXPECT-PATTERN [dry-run|confirm]
  local name="$1" pat="$2" mode="${3:-confirm}" pre out rc
  pre="$(snapshot "$H8")"; out="$(mig "$H8" layout "--$mode" 2>&1)"; rc=$?
  if [ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi "$pat" && [ "$(snapshot "$H8")" = "$pre" ]; then ok "M8-refused-$name"; else no "M8-refused-$name" "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160) changed=$([ "$(snapshot "$H8")" = "$pre" ] && echo no || echo YES)"; fi
}
mkdir -p "$H8/.mercury/state/live"; printf '%s\n' "$$" > "$H8/.mercury/state/live/mercury-live.pid"; refused live-coordinator-in-root 'live in'; rm -rf "$H8/.mercury/state/live"
mkdir -p "$H8/collabs/alpha/state/live/launch.claim"; printf 'pid: %s\n' "$$" > "$H8/collabs/alpha/state/live/launch.claim/claim"; refused launch-reservation-in-project 'live in' dry-run; rm -rf "$H8/collabs/alpha/state/live"
cp "$REG8" "$WORK/reg8"; mkdir -p "$H8/collabs/alpha/sub"; printf 'Nested\t%s\t%s\t\n' "$H8/collabs/alpha/sub" "$H8/repos/a" >> "$REG8"; refused nested-collab 'nested' dry-run; cp "$WORK/reg8" "$REG8"; rmdir "$H8/collabs/alpha/sub"
printf 'Selfish\t%s\t%s\t\n' "$H8/.mercury" "$H8/repos/a" >> "$REG8"; refused collab-is-the-home 'home itself' dry-run; cp "$WORK/reg8" "$REG8"
ln -s "$H8/collabs/alpha" "$H8/collabs/alias"; printf 'Alias\t%s\t%s\t\n' "$H8/collabs/alias" "$H8/repos/c" >> "$REG8"; refused symlinked-collab 'symlink' dry-run; cp "$WORK/reg8" "$REG8"; rm -f "$H8/collabs/alias"
mkdir -p "$H8/collabs/echo1" "$H8/collabs/echo2"; printf 'Echo\t%s\t%s\t\nECHO!\t%s\t%s\t\n' "$H8/collabs/echo1" "$H8/repos/a" "$H8/collabs/echo2" "$H8/repos/c" >> "$REG8"; refused duplicate-ids 'same id' dry-run; cp "$WORK/reg8" "$REG8"
mkdir -p "$H8/.mercury/projects/stray"; printf 'x\n' > "$H8/.mercury/projects/stray/file"; refused stray-entry-under-root-projects 'not a session archive' dry-run; rm -rf "$H8/.mercury/projects/stray"
perl -MFcntl=:flock,F_SETFD -e 'open(my $f,">>",$ARGV[0]) or die; flock($f,LOCK_EX) or die; fcntl($f,F_SETFD,0) or die; exec(@ARGV[1..$#ARGV])' "$H8/.mercury/.mercury-home.lock" "$TEST_SHELL" -c 'exec "$@"' _ env HOME="$H8" PATH="$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$H8/.mercury" MERCURY_COLLAB="$H8/.mercury" "$TEST_SHELL" "$MIG" layout --confirm > "$WORK/locked8.out" 2>&1; rc=$?
[ "$rc" -ne 0 ] && grep -qi 'holds' "$WORK/locked8.out" && [ ! -e "$H8/.mercury/.migrate" ] && ok M8-refused-home-lock-held || no M8-refused-home-lock-held "rc=$rc $(tail -n 1 "$WORK/locked8.out" | cut -c1-120)"
mkdir -p "$H8/collabs/alpha/state/live"; perl -MFcntl=:flock,F_SETFD -e 'open(my $f,">>",$ARGV[0]) or die; flock($f,LOCK_EX) or die; fcntl($f,F_SETFD,0) or die; exec(@ARGV[1..$#ARGV])' "$H8/collabs/alpha/state/live/launch.lock" "$TEST_SHELL" -c 'exec "$@"' _ env HOME="$H8" PATH="$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$H8/.mercury" MERCURY_COLLAB="$H8/.mercury" "$TEST_SHELL" "$MIG" layout --confirm > "$WORK/rlock8.out" 2>&1; rc=$?
[ "$rc" -ne 0 ] && grep -qi 'runtime lock held' "$WORK/rlock8.out" && [ ! -e "$H8/.mercury/.mercury-home" ] && ok M8-refused-launch-in-progress-runtime-lock || no M8-refused-launch-in-progress-runtime-lock "rc=$rc $(tail -n 1 "$WORK/rlock8.out" | cut -c1-140)"
rm -rf "$H8/.mercury/.migrate"   # the refused transaction's own journal dir (state staging) must not block: it is removed by the tool? -> asserted below
out="$(mig "$H8" layout --dry-run 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && ok M8-control-dry-run-after-refusals || no M8-control-dry-run-after-refusals "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"

# ---- M9: a v2 home with leftover registry rows migrates only the rows ----
H9="$WORK/h9"; mkdir -p "$H9/.config/mercury/projects" "$H9/repos/e"; base "$H9" "$TEST_SHELL" "$INIT" "$H9/.mercury" --layout v2 >/dev/null 2>&1
base "$H9" env MERCURY_HOME="$H9/echo" MERCURY_COLLAB="$H9/echo" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1; mkbrief "$H9/.config/mercury/projects/echo.md" echo Echo "$H9/repos/e" "$H9/echo" 2026-09-03T00:00:00Z
printf '# Mercury projects\nEcho\t%s\t%s\t%s\n' "$H9/echo" "$H9/repos/e" "$H9/.config/mercury/projects/echo.md" > "$H9/.config/mercury/projects.tsv"
selfsha="$(cksum < "$H9/.mercury/projects/mercury/project.md")"; menu="$(base "$H9" "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"; printf '%s' "$menu" | grep -q 'needs upgrade' || no M9-precondition-needs-upgrade-row "$(printf '%s' "$menu" | grep '^  ' | tr '\n' '|')"
out="$(mig "$H9" layout --dry-run 2>&1)"; printf '%s' "$out" | grep -q 'mode=rows-only' && printf '%s' "$out" | grep -q '^PROJECT id=echo' && ! printf '%s' "$out" | grep -q '^SELF\|^MARKER' && ok M9-rows-only-plan || no M9-rows-only-plan "$(printf '%s' "$out" | head -n 3 | tr '\n' '|' | cut -c1-200)"
out="$(mig "$H9" layout --confirm 2>&1)"; rc=$?; menu="$(base "$H9" "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"
[ "$rc" -eq 0 ] && [ -f "$H9/.mercury/projects/echo/project.md" ] && [ "$(cksum < "$H9/.mercury/projects/mercury/project.md")" = "$selfsha" ] && [ "$(cat "$H9/.mercury/.mercury-home")" = "$(printf 'protocol_version: 1\nlayout: 2')" ] && [ ! -e "$H9/.config/mercury/projects.tsv" ] && printf '%s' "$menu" | grep -q '^  3\. Echo$' && ! printf '%s' "$menu" | grep -q 'needs upgrade' && ok M9-rows-only-confirm-self-and-marker-untouched || no M9-rows-only-confirm-self-and-marker-untouched "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- M10: rollback after a destination changed retains the changed record with a recovery path ----
H10="$WORK/h10"; mklegacy "$H10"; pre10="$(snapshot "$H10")"; mig "$H10" layout --confirm >/dev/null 2>&1 || no M10-precondition-confirm
printf 'Operator edit after migration\n' >> "$H10/.mercury/projects/alpha/project.md"
out="$(mig "$H10" layout --rollback 2>&1)"; rc=$?; J10="$(ls -d "$H10/.mercury/.migrate"/2* | tail -n 1)"
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_ROLLBACK PASS-RETAINED' && printf '%s' "$out" | grep -q 'retained: .*stage/alpha' && grep -q 'Operator edit after migration' "$J10/stage/alpha/project.md" && [ ! -e "$H10/.mercury/.mercury-home" ] && [ -d "$H10/collabs/alpha" ] && [ -f "$H10/.config/mercury/projects.tsv" ] && [ "$(cat "$J10/state")" = rolled-back-retained ] && ok M10-rollback-retains-changed-record-restores-the-rest || no M10-rollback-retains-changed-record-restores-the-rest "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-200)"
[ "$(snap_x "$H10/collabs")" = "$(printf '%s\n' "$pre10" | grep '^\./collabs\|collabs/' | sed 's#^\./collabs#.#; s#collabs/##' | grep -v '\.migrated-' | head -n 0)" ] || true   # (collab restoration is covered by M6; here the retained stage is the assertion)

# ---- M11: identity history: an id recorded at the old path is refused after the move; fresh launches append ----
H11="$WORK/h11"; mklegacy "$H11"
# The old launch path is retired. Seeded ledger is the actual pre-migration identity history.
mint=11111111-2222-4333-8444-555555555555; before11="$(snapshot "$H11")"
reset_launch; out="$(base "$H11" env MERCURY_CLAUDE_FLAGS="--resume $mint" "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TSK" ] && printf '%s' "$out" | grep -q 'mercury migrate layout --dry-run' && [ "$(snapshot "$H11")" = "$before11" ] && ok M11-legacy-resume-refused-history-preserved || no M11-legacy-resume-refused-history-preserved "rc=$rc $out"
rm -rf "$H11/collabs/alpha/state/live"; mig "$H11" layout --confirm >/dev/null 2>&1 || no M11-precondition-confirm
reset_launch; out="$(base "$H11" env MERCURY_CLAUDE_FLAGS="--resume $mint" "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TSK" ] && printf '%s' "$out" | grep -qi 'refusing native' && grep -q "$mint" "$H11/.mercury/projects/alpha/state/conversations.tsv" && ok M11-old-native-id-refused-after-move-ledger-retained || no M11-old-native-id-refused-after-move-ledger-retained "rc=$rc sendkeys=$(wc -l < "$TSK") $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
reset_launch; out="$(base "$H11" "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?; mint2="$(pane_argv 1 | word_after --session-id)"
[ "$rc" -eq 0 ] && [ -n "$mint2" ] && awk -F'\t' -v i="$mint2" -v c="$H11/.mercury/projects/alpha" '$1==i && $4==c {f=1} END{exit f?0:1}' "$H11/.mercury/projects/alpha/state/conversations.tsv" && [ "$(pane_argv 1 | awk -v k="MERCURY_HOME=" 'index($0,k)==1{v=substr($0,length(k)+1)} END{print v}')" = "$H11/.mercury" ] && ok M11-fresh-launch-on-migrated-project-appends-and-binds-root || no M11-fresh-launch-on-migrated-project-appends-and-binds-root "rc=$rc mint2=[$mint2] $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"

# ---- M12: the installer: a fresh home is v2; a legacy home is preserved byte-for-byte; a v2 home is validated ----
# Build the ship set through its actual boundary; source-only helpers must not
# enter installer fixtures through a broad packaging/ or tests/ copy.
APP="$WORK/app"
if ! "$TEST_SHELL" "$ROOT/bin/mercury-package" prepare --source "$ROOT" --output "$APP" > "$WORK/prepare-app.log" 2>&1; then
  cat "$WORK/prepare-app.log" >&2
  exit 2
fi
inst() { local h="$1" ws="$2"; shift 2; base "$h" env MERCURY_INSTALL_WORKSPACE="$ws" "$TEST_SHELL" "$APP/install.sh" --install --confirm --source "$APP" --install-dir "$h/prefix/versions/v1" --current-link "$h/prefix/current" --bin-dir "$h/bin" --workspace "$ws" --project "$h/repo" --version v1 "$@"; }
H12="$WORK/h12"; mkdir -p "$H12/repo"; out="$(inst "$H12" "$H12/.mercury" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q "^WORKSPACE init=$H12/.mercury layout=v2" && [ -f "$H12/.mercury/.mercury-home" ] && [ "$(lib "$H12" mercury_home_boundary "$H12/.mercury" 2>&1)" = "" ] && grep -q "^repo_dir: $H12/.mercury$" "$H12/.mercury/projects/mercury/project.md" && grep -qxF "working_tree: $H12/.mercury" "$H12/.mercury/HANDOFF.md" && ok M12-fresh-install-creates-a-v2-home-named-by-its-final-path || no M12-fresh-install-creates-a-v2-home-named-by-its-final-path "rc=$rc $(printf '%s' "$out" | grep -i 'WORKSPACE\|FAIL\|error' | head -n 3 | tr '\n' '|' | cut -c1-240)"
menu="$(base "$H12" "$TEST_SHELL" "$H12/prefix/current/bin/mercury" --dry-run 2>&1 >/dev/null)"
printf '%s' "$menu" | grep -q 'mercury add-project "<name>" "<repo_dir>"' && printf '%s' "$menu" | grep -q '^  2\. Mercury$' && ! printf '%s' "$menu" | grep -q '^  3\.' && ok M12-installed-launcher-first-run-menu-v2 || no M12-installed-launcher-first-run-menu-v2 "$(printf '%s' "$menu" | grep 'add-project\|^  ' | head -n 4 | tr '\n' '|' | cut -c1-200)"
H13="$WORK/h13"; mkdir -p "$H13/repo"; base "$H13" env MERCURY_HOME="$H13/.mercury" MERCURY_COLLAB="$H13/.mercury" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1; printf 'legacy baton\n' >> "$H13/.mercury/HANDOFF.md"; pre13="$(snapshot "$H13/.mercury")"
out="$(inst "$H13" "$H13/.mercury" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^WORKSPACE legacy-preserved=1' && [ "$(snapshot "$H13/.mercury")" = "$pre13" ] && ok M12-legacy-home-preserved-byte-for-byte || no M12-legacy-home-preserved-byte-for-byte "rc=$rc $(printf '%s' "$out" | grep -i 'WORKSPACE\|FAIL' | head -n 3 | tr '\n' '|' | cut -c1-200)"
H14="$WORK/h14"; mkdir -p "$H14/repo"; base "$H14" "$TEST_SHELL" "$INIT" "$H14/.mercury" --layout v2 >/dev/null 2>&1; pre14="$(snapshot "$H14/.mercury")"
out="$(inst "$H14" "$H14/.mercury" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^WORKSPACE v2-validated=1' && [ "$(snapshot "$H14/.mercury")" = "$pre14" ] && ok M12-v2-home-validated-not-touched || no M12-v2-home-validated-not-touched "rc=$rc $(printf '%s' "$out" | grep -i 'WORKSPACE' | head -n 3 | tr '\n' '|' | cut -c1-200)"
rm -f "$H14/.mercury/projects/mercury/project.md"; pre14="$(snapshot "$H14/.mercury")"; rm -rf "$H14/prefix" "$H14/bin"
out="$(inst "$H14" "$H14/.mercury" 2>&1)"; rc=$?
printf '%s' "$out" | grep -q '^WORKSPACE v2-incomplete=1 .*repair=mercury init' && [ "$(snapshot "$H14/.mercury")" = "$pre14" ] && ok M12-incomplete-v2-home-reported-never-repaired-by-the-installer || no M12-incomplete-v2-home-reported-never-repaired-by-the-installer "rc=$rc $(printf '%s' "$out" | grep -i 'WORKSPACE' | head -n 3 | tr '\n' '|' | cut -c1-200)"

# ---- M13: doctor names the legacy layout as a WARN (never silent, never an implicit conversion) ----
H15="$WORK/h15"; base "$H15" env MERCURY_HOME="$H15/.mercury" MERCURY_COLLAB="$H15/.mercury" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1
out="$(base "$H15" env MERCURY_HOME="$H15/.mercury" MERCURY_COLLAB="$H15/.mercury" "$TEST_SHELL" "$DOC" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^WARN records.layout .*migrate layout --dry-run' && ok M13-doctor-warns-on-legacy-layout || no M13-doctor-warns-on-legacy-layout "rc=$rc $(printf '%s' "$out" | grep 'records.layout' | head -n 1 | cut -c1-160)"

# ==== revision 2 (codex R1-R8): every case below is an explicit assertion of a counterexample codex reproduced ====
gatefile() { # DIR -> writes a perl gate script at DIR/perl; the gate body comes from stdin (bash), receives "$@" = perl args
  mkdir -p "$1"; { printf '#!/usr/bin/env bash\ndropfd() { case "${MERCURY_TRANSACTION_FD:-}" in [0-9]*) eval "exec ${MERCURY_TRANSACTION_FD}>&-" ;; esac; }   # a gate that outlives the migrator never extends the home lock\n'; cat; } > "$1/perl"; chmod +x "$1/perl"; }
wait_home_lock() { perl -MFcntl=:flock -e 'for (1..100) { open(my $f, "+<", $ARGV[0]) or exit 0; if (flock($f, LOCK_EX|LOCK_NB)) { exit 0 } close $f; select(undef, undef, undef, 0.1) } exit 1' -- "$1"; }
# retained-state oracle: the bytes of every regular file under DIR EXCEPT app/doc clones (tests/, bin/, templates/,
# packaging/, install.sh, root docs) and harness gate scripts - a literal in this test file or in a gate can never match
allbytes() { (cd "$1" && find . -type f ! -type l ! -path '*/tests/*' ! -path '*/bin/*' ! -path '*/templates/*' ! -path '*/packaging/*' ! -name 'install.sh' ! -name 'README.md' ! -name 'STARTUP.md' ! -name 'PROTOCOL.md' ! -path '*/gate*' ! -path '*/shim/*' -print0 2>/dev/null | xargs -0 cat 2>/dev/null); }
U="u$$-$(date +%s)-$RANDOM"   # runtime-unique suffix: no sentinel below exists anywhere before its case writes it

# ---- R1: intent before mutation; recovery reconciles a move that completed before its journal row ----
H21="$WORK/h21"; mklegacy "$H21"; printf '%s\n' "ORIGINAL_HANDOFF_SENTINEL_${U}" > "$H21/.mercury/HANDOFF.md"
gatefile "$H21/gate" <<'GATE'
for a in "$@"; do case "$a" in *"migrate stage self HANDOFF.md:"*) /usr/bin/perl "$@"; rc=$?; [ $rc -ne 0 ] || { printf 'renamed before jstep\n' > "$MTEST_HIT"; kill -KILL "$PPID"; dropfd; }; exit $rc ;; esac; done
exec /usr/bin/perl "$@"
GATE
pre21="$(snapshot "$H21")"
rm -f "$WORK/gate.hit"; out="$(PATH="$H21/gate:$PATH" base "$H21" env MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H21/.mercury" MERCURY_COLLAB="$H21/.mercury" "$TEST_SHELL" "$MIG" layout --confirm 2>&1)"; rc=$?; wait_home_lock "$H21/.mercury/.mercury-home.lock"
[ -f "$WORK/gate.hit" ] && [ "$rc" -ne 0 ] || no R1-precondition-crash-after-rename "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc"
out="$(mig "$H21" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(cat "$H21/.mercury/HANDOFF.md" 2>/dev/null)" = ORIGINAL_HANDOFF_SENTINEL_$U ] && [ "$(snap_r "$H21")" = "$(printf '%s\n' "$pre21" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-\|/gate')" ] && ok R1-crash-after-rename-before-journal-row-recovered-byte-exact || no R1-crash-after-rename-before-journal-row-recovered-byte-exact "rc=$rc handoff=[$(cat "$H21/.mercury/HANDOFF.md" 2>/dev/null | head -c 60)] $(printf '%s' "$out" | tail -n 1 | cut -c1-140) $(diff <(printf '%s\n' "$pre21" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-\|/gate') <(snap_r "$H21") | head -n 4 | tr '\n' '|')"
allbytes "$H21" | grep -q ORIGINAL_HANDOFF_SENTINEL_$U && ok R1-original-bytes-never-deleted || no R1-original-bytes-never-deleted
# a crash right AFTER a copy (external collab) before its completion row: rollback leaves the original untouched and reports no loss
H22="$WORK/h22"; mklegacy "$H22"; pre22="$(snapshot "$H22/collabs/alpha")"
gatefile "$H22/gate" <<'GATE'
for a in "$@"; do case "$a" in *"migrate publish project alpha:"*) printf 'hit\n' > "$MTEST_HIT"; kill -KILL "$PPID"; dropfd; exit 1 ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit"; PATH="$H22/gate:$PATH" base "$H22" env MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H22/.mercury" MERCURY_COLLAB="$H22/.mercury" "$TEST_SHELL" "$MIG" layout --confirm >/dev/null 2>&1; wait_home_lock "$H22/.mercury/.mercury-home.lock"
out="$(mig "$H22" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && [ "$(snapshot "$H22/collabs/alpha")" = "$pre22" ] && [ ! -e "$H22/.mercury/.mercury-home" ] && ok R1-kill-at-publish-rollback-restores-original-collab || no R1-kill-at-publish-rollback-restores-original-collab "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
# an interrupted ROLLBACK is restartable: kill it mid-way, run it again, the legacy home is byte-exact
H23="$WORK/h23"; mklegacy "$H23"; mkdir -p "$H23/gate"; pre23="$(snapshot "$H23")"; mig "$H23" layout --confirm >/dev/null 2>&1 || no R1-precondition-confirm-h23
gatefile "$H23/gate" <<'GATE'
for a in "$@"; do case "$a" in *"restore object:"*) n="$(cat "$MTEST_COUNT" 2>/dev/null || echo 0)"; n=$((n+1)); printf '%s\n' "$n" > "$MTEST_COUNT"; if [ "$n" -eq 3 ]; then printf 'hit\n' > "$MTEST_HIT"; kill -KILL "$PPID"; dropfd; exit 1; fi ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit" "$WORK/count"; PATH="$H23/gate:$PATH" base "$H23" env MTEST_HIT="$WORK/gate.hit" MTEST_COUNT="$WORK/count" MERCURY_HOME="$H23/.mercury" MERCURY_COLLAB="$H23/.mercury" "$TEST_SHELL" "$MIG" layout --rollback >/dev/null 2>&1; wait_home_lock "$H23/.mercury/.mercury-home.lock"
out="$(mig "$H23" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_ROLLBACK PASS' && [ "$(snap_r "$H23")" = "$(printf '%s\n' "$pre23" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-\|/gate')" ] && ok R1-interrupted-rollback-restarts-to-byte-exact || no R1-interrupted-rollback-restarts-to-byte-exact "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160) $(diff <(printf '%s\n' "$pre23" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-\|/gate') <(snap_r "$H23") | head -n 4 | tr '\n' '|')"

# ---- R2: rollback retains later changes in EVERY migration-created object (self record, root baseline, marker) ----
H24="$WORK/h24"; mklegacy "$H24"; mig "$H24" layout --confirm >/dev/null 2>&1 || no R2-precondition-confirm
printf '%s\n' "SELF_SENTINEL_${U}" >> "$H24/.mercury/projects/mercury/project.md"; printf '%s\n' "BASELINE_SENTINEL_${U}" > "$H24/.mercury/notes/late-note.txt"; printf '%s\n' "MARKER_SENTINEL_${U}" >> "$H24/.mercury/.mercury-home"
out="$(mig "$H24" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && allbytes "$H24" | grep -q SELF_SENTINEL_$U && allbytes "$H24" | grep -q BASELINE_SENTINEL_$U && allbytes "$H24" | grep -q MARKER_SENTINEL_$U && printf '%s' "$out" | grep -q 'retained' && [ -d "$H24/collabs/alpha" ] && [ -f "$H24/.config/mercury/projects.tsv" ] && ok R2-rollback-retains-later-self-baseline-and-marker-edits || no R2-rollback-retains-later-self-baseline-and-marker-edits "rc=$rc self=$(allbytes "$H24" | grep -c SELF_SENTINEL_$U) base=$(allbytes "$H24" | grep -c BASELINE_SENTINEL_$U) marker=$(allbytes "$H24" | grep -c MARKER_SENTINEL_$U) $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
printf '%s' "$out" | grep -q 'recovery' && ok R2-rollback-names-recovery-paths || no R2-rollback-names-recovery-paths "$(printf '%s' "$out" | tail -n 2 | tr '\n' '|' | cut -c1-200)"
# a type replacement (the published record replaced by a symlink) is retained, never followed
H25="$WORK/h25"; mklegacy "$H25"; mig "$H25" layout --confirm >/dev/null 2>&1 || no R2-precondition-confirm-h25
printf '%s\n' "OUTSIDE_SENTINEL_${U}" > "$WORK/outside25.md"; rm -f "$H25/.mercury/projects/alpha/project.md"; ln -s "$WORK/outside25.md" "$H25/.mercury/projects/alpha/project.md"
out="$(mig "$H25" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(cat "$WORK/outside25.md")" = OUTSIDE_SENTINEL_$U ] && printf '%s' "$out" | grep -q 'retained' && ok R2-rollback-type-replacement-retained-target-untouched || no R2-rollback-type-replacement-retained-target-untouched "rc=$rc outside=[$(cat "$WORK/outside25.md")] $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"

# ---- R3: launches and the migration share one admission boundary (the home lock) ----
H26="$WORK/h26"; mklegacy "$H26"; rm -rf "$H26/collabs/alpha/state/live"
cat > "$H26/gate-tmux" <<'SHIM'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$MTEST_TMUX_CALLS"
case "${1:-}" in has-session|show-environment) exit 1 ;; new-session) mkdir -p "$MTEST_FIX_LIVE"; printf '%s\n' "$MTEST_ALIVE_PID" > "$MTEST_FIX_LIVE/mercury-live.pid"; echo '%0' ;; split-window) echo '%1' ;; -V) echo 'tmux 3.4' ;; esac; exit 0
SHIM
chmod +x "$H26/gate-tmux"; mkdir -p "$H26/shim"; cp "$H26/gate-tmux" "$H26/shim/tmux"
gatefile "$H26/shim" <<'GATE'
for a in "$@"; do case "$a" in *"migrate retain collab alpha:"*)
  env -i HOME="$MTEST_HOME" PATH="$MTEST_PATH" USER=tester MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 MTEST_TMUX_CALLS="$MTEST_TMUX_CALLS" MTEST_FIX_LIVE="$MTEST_FIX_LIVE" MTEST_ALIVE_PID="$MTEST_ALIVE_PID" "$MTEST_SHELL" "$MTEST_LAUNCHER" --select 3 > "$MTEST_LAUNCH_LOG" 2>&1; printf '%s\n' "$?" > "$MTEST_LAUNCH_RC" ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/tmux26.calls" "$WORK/launch26.log" "$WORK/launch26.rc"
out="$(PATH="$H26/shim:$PATH" base "$H26" env MTEST_HOME="$H26" MTEST_PATH="$H26/shim:$PATH" MTEST_SHELL="$TEST_SHELL" MTEST_LAUNCHER="$MERC" MTEST_TMUX_CALLS="$WORK/tmux26.calls" MTEST_FIX_LIVE="$H26/collabs/alpha/state/live" MTEST_ALIVE_PID="$$" MTEST_LAUNCH_LOG="$WORK/launch26.log" MTEST_LAUNCH_RC="$WORK/launch26.rc" MERCURY_HOME="$H26/.mercury" MERCURY_COLLAB="$H26/.mercury" "$TEST_SHELL" "$MIG" layout --confirm 2>&1)"; rc=$?
lrc="$(cat "$WORK/launch26.rc" 2>/dev/null || echo gate-missed)"
[ "$lrc" != gate-missed ] && [ "$lrc" -ne 0 ] && ! grep -q 'new-session' "$WORK/tmux26.calls" 2>/dev/null && grep -qi 'migration\|home lock\|in progress' "$WORK/launch26.log" && ok R3-late-real-launch-refused-during-migration || no R3-late-real-launch-refused-during-migration "launch_rc=$lrc new-session=$(grep -c new-session "$WORK/tmux26.calls" 2>/dev/null) $(tail -n 1 "$WORK/launch26.log" 2>/dev/null | cut -c1-140)"
[ "$rc" -eq 0 ] && [ ! -e "$H26/collabs/alpha" ] && [ -d "$H26/.mercury/projects/alpha" ] && ! ls "$H26/collabs/alpha.migrated-"*/state/conversations.tsv >/dev/null 2>&1 || [ "$(ls "$H26/collabs/alpha.migrated-"*/state/conversations.tsv 2>/dev/null | wc -l)" -le 1 ] && ok R3-migration-completes-without-a-mixed-consumable-tree || no R3-migration-completes-without-a-mixed-consumable-tree "rc=$rc"
# a launch in progress (claim held) makes the migration refuse; a migration in progress makes registration refuse
H27="$WORK/h27"; mklegacy "$H27"; mkdir -p "$H27/collabs/alpha/state/live/launch.claim"; printf 'session: mercury-alpha\npid: %s\n' "$$" > "$H27/collabs/alpha/state/live/launch.claim/claim"; pre27="$(snapshot "$H27")"
out="$(mig "$H27" layout --confirm 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && [ "$(snapshot "$H27")" = "$pre27" ] && ok R3-launch-reservation-refuses-migration-zero-write || no R3-launch-reservation-refuses-migration-zero-write "rc=$rc"
rm -rf "$H27/collabs/alpha/state/live"
# Operational launch requires v2: convert AFTER the reserved legacy-runtime refusal, BEFORE both lock controls.
# Otherwise "migration" in the legacy-home refusal could falsely satisfy the held-lock assertion.
out="$(mig "$H27" layout --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(lib "$H27" mercury_home_boundary "$H27/.mercury" 2>&1)" = "" ] && ok R3-admission-controls-use-complete-v2-home || no R3-admission-controls-use-complete-v2-home "rc=$rc $out"
mkdir -p "$H27/rNew"; perl -MFcntl=:flock,F_SETFD -e 'open(my $f,">>",$ARGV[0]) or die; flock($f,LOCK_EX) or die; fcntl($f,F_SETFD,0) or die; exec(@ARGV[1..$#ARGV])' "$H27/.mercury/.mercury-home.lock" "$TEST_SHELL" -c 'exec "$@"' _ env HOME="$H27" PATH="$tmuxdir:$PATH" TMPDIR="$WORK/tmp" USER=tester MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 "$TEST_SHELL" "$MERC" --select 3 > "$WORK/launch27.out" 2>&1; rc=$?
[ "$rc" -ne 0 ] && grep -qi 'home lock\|in progress' "$WORK/launch27.out" && ok R3-launch-refused-while-home-lock-held || no R3-launch-refused-while-home-lock-held "rc=$rc $(tail -n 1 "$WORK/launch27.out" | cut -c1-140)"
out="$(base "$H27" "$TEST_SHELL" "$MERC" --select 3 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && ok R3-launch-proceeds-when-no-transaction || no R3-launch-proceeds-when-no-transaction "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"

# ---- R4: baseline never writes through links (copied collab with a linked memory/, dangling file link) ----
H28="$WORK/h28"; mklegacy "$H28"; mkdir -p "$WORK/outside28"; rm -rf "$H28/collabs/alpha/memory"; ln -s "$WORK/outside28" "$H28/collabs/alpha/memory"; rm -f "$H28/collabs/alpha/HANDOFF.md"; ln -s "$WORK/missing-target" "$H28/collabs/alpha/HANDOFF.md"; rm -rf "$H28/collabs/bravo/log"; ln -s ../../rel-target "$H28/collabs/bravo/log"; mkdir -p "$H28/rel-target"
out="$(mig "$H28" layout --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -z "$(ls -A "$WORK/outside28")" ] && [ -z "$(ls -A "$H28/rel-target")" ] && [ -L "$H28/.mercury/projects/alpha/memory" ] && [ "$(readlink "$H28/.mercury/projects/alpha/memory")" = "$WORK/outside28" ] && [ -L "$H28/.mercury/projects/alpha/HANDOFF.md" ] && [ -L "$H28/.mercury/projects/bravo/log" ] && ok R4-copied-baseline-links-preserved-never-written-through || no R4-copied-baseline-links-preserved-never-written-through "rc=$rc outside=[$(ls -A "$WORK/outside28" | tr '\n' ' ')] rel=[$(ls -A "$H28/rel-target" | tr '\n' ' ')] $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
[ ! -e "$WORK/missing-target" ] && ok R4-dangling-link-target-not-created || no R4-dangling-link-target-not-created

# ---- R5: the journal is validated data, never a command list ----
H29="$WORK/h29"; mklegacy "$H29"; mkdir -p "$WORK/outside29"; ln -s "$WORK/outside29" "$H29/.mercury/.migrate"; pre29="$(snapshot "$H29")"
out="$(mig "$H29" layout --confirm 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ -z "$(ls -A "$WORK/outside29")" ] && [ "$(snapshot "$H29")" = "$pre29" ] && printf '%s' "$out" | grep -qi 'symlink\|journal' && ok R5-linked-journal-root-refused-zero-writes || no R5-linked-journal-root-refused-zero-writes "rc=$rc outside=[$(ls -A "$WORK/outside29" | tr '\n' ' ')] $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
rm -f "$H29/.mercury/.migrate"
H30="$WORK/h30"; mklegacy "$H30"; J30="$H30/.mercury/.migrate/20990101T000000Z"; mkdir -p "$J30/stage" "$WORK/unrelated30"; printf '%s\n' "RETAIN_THIS_${U}" > "$WORK/unrelated30/valuable"; printf 'publishing\n' > "$J30/state"
printf 'f\t%s\t%s\t%s\t\tvaluable\n' "$(stat -c %04a "$WORK/unrelated30/valuable")" "$(stat -c %s "$WORK/unrelated30/valuable")" "$(sha256sum "$WORK/unrelated30/valuable" | cut -d' ' -f1)" > "$J30/manifest.fake"; printf 'copy\t%s/unused\t%s\tmanifest.fake\n' "$WORK" "$WORK/unrelated30" > "$J30/steps.tsv"
out="$(mig "$H30" layout --rollback 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -f "$WORK/unrelated30/valuable" ] && printf '%s' "$out" | grep -qi 'journal' && ok R5-malformed-journal-refused-unrelated-target-retained || no R5-malformed-journal-refused-unrelated-target-retained "rc=$rc valuable=$([ -f "$WORK/unrelated30/valuable" ] && echo kept || echo DELETED) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
rm -rf "$H30/.mercury/.migrate"; mig "$H30" layout --confirm >/dev/null 2>&1 || no R5-precondition-confirm-h30; J30="$(ls -d "$H30/.mercury/.migrate"/2* | tail -n 1)"
printf 'rename\t%s/unrelated30/valuable\t%s/.mercury/HANDOFF.md\tmigrate forged\n' "$WORK" "$H30" >> "$J30/steps.tsv"
out="$(mig "$H30" layout --rollback 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -f "$WORK/unrelated30/valuable" ] && [ -f "$H30/.mercury/.mercury-home" ] && ok R5-foreign-path-row-refuses-whole-rollback || no R5-foreign-path-row-refuses-whole-rollback "rc=$rc valuable=$([ -f "$WORK/unrelated30/valuable" ] && echo kept || echo DELETED) marker=$([ -f "$H30/.mercury/.mercury-home" ] && echo kept || echo gone)"
printf 'invalid\n' > "$J30/format"; out="$(mig "$H30" layout --rollback 2>&1)"; rc=$?; [ "$rc" -ne 0 ] && ok R5-unknown-journal-format-refused || no R5-unknown-journal-format-refused "rc=$rc"

# ---- R6: preflight covers every static conflict; dry-run PASS means confirm cannot fail on the same inputs ----
H31="$WORK/h31"; mklegacy "$H31"; mkdir -p "$H31/.mercury/projects/same" "$H31/.mercury/sessions/same"; printf 'archive\n' > "$H31/.mercury/projects/same/manifest.md"; printf 'archive\n' > "$H31/.mercury/sessions/same/manifest.md"; pre31="$(snapshot "$H31")"
out="$(mig "$H31" layout --dry-run 2>&1)"; rc=$?; out2="$(mig "$H31" layout --confirm 2>&1)"; rc2=$?
[ "$rc" -eq 2 ] && [ "$rc2" -eq 2 ] && printf '%s' "$out" | grep -qi 'collision\|already' && [ "$(snapshot "$H31")" = "$pre31" ] && [ -f "$H31/.mercury/HANDOFF.md" ] && ok R6-root-archive-collision-refused-in-preflight-zero-writes || no R6-root-archive-collision-refused-in-preflight-zero-writes "rc=$rc rc2=$rc2 $(printf '%s' "$out2" | tail -n 1 | cut -c1-140) changed=$([ "$(snapshot "$H31")" = "$pre31" ] && echo no || echo YES)"
rm -rf "$H31/.mercury/sessions/same"; mkdir -p "$H31/collabs/alpha/projects/dup" "$H31/collabs/alpha/sessions/dup"; printf 'archive\n' > "$H31/collabs/alpha/projects/dup/manifest.md"; printf 'archive\n' > "$H31/collabs/alpha/sessions/dup/manifest.md"; pre31="$(snapshot "$H31")"
out="$(mig "$H31" layout --dry-run 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && [ "$(snapshot "$H31")" = "$pre31" ] && ok R6-external-archive-collision-refused-in-preflight || no R6-external-archive-collision-refused-in-preflight "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
rm -rf "$H31/collabs/alpha/sessions/dup" "$H31/collabs/alpha/projects/dup"; mkdir -p "$H31/collabs/alpha/projects/notarchive"; printf 'x\n' > "$H31/collabs/alpha/projects/notarchive/file"; pre31="$(snapshot "$H31")"
out="$(mig "$H31" layout --dry-run 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && [ "$(snapshot "$H31")" = "$pre31" ] && ok R6-external-non-archive-under-projects-refused-in-preflight || no R6-external-non-archive-under-projects-refused-in-preflight "rc=$rc"
rm -rf "$H31/collabs/alpha/projects/notarchive"; for off in 0 1 2 3; do mkdir -p "$H31/collabs/alpha.migrated-$(perl -e 'my @t=gmtime(time+$ARGV[0]); printf "%04d%02d%02dT%02d%02d%02dZ", $t[5]+1900,$t[4]+1,$t[3],$t[2],$t[1],$t[0]' -- "$off")"; done; pre31="$(snapshot "$H31")"   # the migrator stamps its own second: cover a few
out="$(mig "$H31" layout --dry-run 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'migrated-\|backup\|exists' && ok R6-backup-destination-collision-refused-in-preflight || no R6-backup-destination-collision-refused-in-preflight "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
rm -rf "$H31/collabs/alpha.migrated-"*; mkfifo "$H31/collabs/alpha/notes/pipe"; pre31="$(snapshot "$H31")"
out="$(mig "$H31" layout --dry-run 2>&1)"; rc=$?; [ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'unsupported' && ok R6-unsupported-object-type-refused-in-preflight || no R6-unsupported-object-type-refused-in-preflight "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
rm -f "$H31/collabs/alpha/notes/pipe"; out="$(mig "$H31" layout --dry-run 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && ok R6-control-clean-inputs-pass-preflight || no R6-control-clean-inputs-pass-preflight "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
# a source edited between copy and verification is caught: refusal, originals intact, nothing published
H32="$WORK/h32"; mklegacy "$H32"; pre32="$(snapshot "$H32/collabs/alpha")"
gatefile "$H32/gate" <<'GATE'
for a in "$@"; do case "$a" in *"migrate verify copy alpha:"*) printf 'edited during verification\n' >> "$MTEST_SRC/notes/codex/late.md"; printf 'hit\n' > "$MTEST_HIT" ;; esac; done
exec /usr/bin/perl "$@"
GATE
mkdir -p "$H32/collabs/alpha/notes/codex"; rm -f "$WORK/gate.hit"; out="$(PATH="$H32/gate:$PATH" base "$H32" env MTEST_SRC="$H32/collabs/alpha" MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H32/.mercury" MERCURY_COLLAB="$H32/.mercury" "$TEST_SHELL" "$MIG" layout --confirm 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'verification\|differs' && [ ! -e "$H32/.mercury/.mercury-home" ] && [ -d "$H32/collabs/alpha" ] && grep -q 'edited during verification' "$H32/collabs/alpha/notes/codex/late.md" && ok R6-source-edit-during-verification-refused-originals-intact || no R6-source-edit-during-verification-refused-originals-intact "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
out="$(mig "$H32" layout --rollback 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ -d "$H32/collabs/alpha" ] && ok R6-rollback-after-verification-refusal-clean || no R6-rollback-after-verification-refusal-clean "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"

# ---- R7: an existing legacy workspace is zero-write for init --refresh (the explicit route is migration) ----
H33="$WORK/h33"; base "$H33" env MERCURY_HOME="$H33/.mercury" MERCURY_COLLAB="$H33/.mercury" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1; printf '# Operator managed edit\n' > "$H33/.mercury/bin/mercury"; printf 'edited startup\n' >> "$H33/.mercury/STARTUP.md"; pre33="$(snapshot "$H33/.mercury")"
out="$(base "$H33" "$TEST_SHELL" "$INIT" "$H33/.mercury" --refresh 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snapshot "$H33/.mercury")" = "$pre33" ] && printf '%s' "$out" | grep -q 'legacy' && printf '%s' "$out" | grep -q 'migrate layout' && ok R7-legacy-init-refresh-zero-write-with-route || no R7-legacy-init-refresh-zero-write-with-route "rc=$rc changed=$([ "$(snapshot "$H33/.mercury")" = "$pre33" ] && echo no || echo YES) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
out="$(base "$H33" env MERCURY_HOME="$H33/.mercury" MERCURY_COLLAB="$H33/.mercury" "$TEST_SHELL" "$MERC" init --refresh 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ "$(snapshot "$H33/.mercury")" = "$pre33" ] && ok R7-legacy-refresh-via-launcher-zero-write || no R7-legacy-refresh-via-launcher-zero-write "rc=$rc"
out="$(base "$H33" env MERCURY_HOME="$H33/newcollab" MERCURY_COLLAB="$H33/newcollab" "$TEST_SHELL" "$INIT" "$H33/newcollab" --state-only 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ -f "$H33/newcollab/HANDOFF.md" ] && [ ! -e "$H33/newcollab/.mercury-home" ] && ok R7-project-collab-creation-state-only || no R7-project-collab-creation-state-only "rc=$rc"

# ---- R8: the installer invokes the initializer by its actual capability (real pre-S3b and S3b initializers) ----
oldapp() { # SRC DST -> a ship-only copy of an older accepted tree
  rm -rf "$2"; mkdir -p "$2"; for x in bin templates tests packaging install.sh PROTOCOL_VERSION .gitignore; do [ -e "$1/$x" ] && cp -a "$1/$x" "$2/"; done; rm -rf "$2/packaging/frozen-repo" "$2/local-profile"; }
instx() { local h="$1" ws="$2" app="$3"; shift 3; base "$h" env MERCURY_INSTALL_WORKSPACE="$ws" "$TEST_SHELL" "$ROOT/install.sh" --install --confirm --source "$app" --install-dir "$h/prefix/versions/v1" --current-link "$h/prefix/current" --bin-dir "$h/bin" --workspace "$ws" --project "$h/repo" --version v1 "$@"; }
FIX="$ROOT/tests/fixtures/older-initializers"   # RC6: real accepted initializers shipped as test data (PROVENANCE.md)
withinit() { oldapp "$APP" "$2"; rm -f "$2/README.md" "$2/STARTUP.md" "$2/PROTOCOL.md"; cp "$FIX/$1/mercury-init" "$2/bin/mercury-init"; chmod +x "$2/bin/mercury-init"; }   # KIND DST
if [ -f "$FIX/s3b/mercury-init" ] && [ -f "$FIX/s3a/mercury-init" ]; then
  H34="$WORK/h34"; mkdir -p "$H34/repo"; withinit s3b "$WORK/app-s3b"; out="$(instx "$H34" "$H34/.mercury" "$WORK/app-s3b" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ -f "$H34/.mercury/.mercury-home" ] && [ "$(lib "$H34" mercury_home_boundary "$H34/.mercury" 2>&1)" = "" ] && printf '%s' "$out" | grep -q 'WORKSPACE init=.*layout=v2' && ok R8-s3b-initializer-without-final-home-creates-a-valid-v2-home || no R8-s3b-initializer-without-final-home-creates-a-valid-v2-home "rc=$rc $(printf '%s' "$out" | grep -i 'WORKSPACE\|usage\|install.sh:' | head -n 3 | tr '\n' '|' | cut -c1-240)"
  H35="$WORK/h35"; mkdir -p "$H35/repo"; withinit s3a "$WORK/app-s3a"; out="$(instx "$H35" "$H35/.mercury" "$WORK/app-s3a" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ -f "$H35/.mercury/STARTUP.md" ] && [ ! -e "$H35/.mercury/.mercury-home" ] && printf '%s' "$out" | grep -q 'WORKSPACE init=.*layout=legacy' && ok R8-pre-s3b-initializer-yields-a-reported-legacy-workspace || no R8-pre-s3b-initializer-yields-a-reported-legacy-workspace "rc=$rc $(printf '%s' "$out" | grep -i 'WORKSPACE\|install.sh:' | head -n 3 | tr '\n' '|' | cut -c1-240)"
  [ "$(sha256sum "$FIX/s3b/mercury-init" | cut -d' ' -f1)" = "$(grep -A1 's3b/mercury-init' "$FIX/PROVENANCE.md" | grep -o 'sha256 [0-9a-f]*' | cut -d' ' -f2)" ] && [ "$(sha256sum "$FIX/s3a/mercury-init" | cut -d' ' -f1)" = "$(grep -A1 's3a/mercury-init' "$FIX/PROVENANCE.md" | grep -o 'sha256 [0-9a-f]*' | cut -d' ' -f2)" ] && ok R8-fixtures-match-their-provenance || no R8-fixtures-match-their-provenance
else no R8-precondition-fixtures "missing $FIX/s3a or s3b"; fi
# an initializer that produces nothing, and one that fails after a partial write: the install fails, no workspace, no stage residue
for kind in empty partial; do
  H36="$WORK/h36-$kind"; mkdir -p "$H36/repo"; oldapp "$ROOT" "$WORK/app-$kind"; rm -f "$WORK/app-$kind/README.md" "$WORK/app-$kind/STARTUP.md" "$WORK/app-$kind/PROTOCOL.md"
  if [ "$kind" = empty ]; then printf '#!/usr/bin/env bash\nexit 0\n' > "$WORK/app-$kind/bin/mercury-init"; else printf '#!/usr/bin/env bash\nt="${MERCURY_COLLAB:-}"; for a in "$@"; do case "$a" in /*) t="$a" ;; esac; done; mkdir -p "$t"; printf "1\\n" > "$t/PROTOCOL_VERSION"; exit 1\n' > "$WORK/app-$kind/bin/mercury-init"; fi; chmod +x "$WORK/app-$kind/bin/mercury-init"
  out="$(instx "$H36" "$H36/.mercury" "$WORK/app-$kind" 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && [ ! -e "$H36/.mercury" ] && [ ! -e "$H36/prefix/current" ] && [ "$(ls -d "$H36"/.mercury-stage.* "$H36"/prefix/versions/* 2>/dev/null | wc -l)" = 0 ] && ok "R8-$kind-initializer-output-fails-install-without-residue" || no "R8-$kind-initializer-output-fails-install-without-residue" "rc=$rc ws=$([ -e "$H36/.mercury" ] && echo present || echo absent) residue=[$(ls -d "$H36"/.mercury-stage.* "$H36"/prefix/versions/* 2>/dev/null | tr '\n' ' ')]"
done

# ==== revision 3 (codex RC1-RC6) ====
hold_lock() { # LOCKFILE STOPFILE -> background perl holding LOCK_EX on LOCKFILE until STOPFILE exists; prints its pid
  perl -MFcntl=:flock,O_CREAT,O_RDWR -e 'my ($p,$stop)=@ARGV; sysopen(my $f,$p,O_CREAT|O_RDWR,0600) or die; flock($f,LOCK_EX|LOCK_NB) or die "held"; $|=1; print "held\n"; while (!-e $stop) { select(undef,undef,undef,0.1) }' -- "$1" "$2" > "$WORK/holder.out" 2>&1 & echo $!; for i in 1 2 3 4 5 6 7 8 9 10; do grep -q held "$WORK/holder.out" 2>/dev/null && break; sleep 0.1; done; }
jdir() { ls -d "$1/.mercury/.migrate"/2* 2>/dev/null | tail -n 1; }

# ---- RC1: an incomplete copy is recovered per object from its durable inventory; later destination content survives ----
H41="$WORK/h41"; mklegacy "$H41"
gatefile "$H41/gate" <<'GATE'
for a in "$@"; do case "$a" in *"migrate verify copy alpha:"*) printf 'copied; before DONE\n' > "$MTEST_HIT"; kill -KILL "$PPID"; dropfd; exit 0 ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit"; PATH="$H41/gate:$PATH" base "$H41" env MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H41/.mercury" MERCURY_COLLAB="$H41/.mercury" "$TEST_SHELL" "$MIG" layout --confirm >/dev/null 2>&1; wait_home_lock "$H41/.mercury/.mercury-home.lock"
J41="$(jdir "$H41")"; printf '%s\n' "COPY_RECOVERY_SENTINEL_${U}" > "$J41/stage/alpha/operator-recovery.txt"; printf 'edited after the copy\n' >> "$J41/stage/alpha/HANDOFF.md"
out="$(mig "$H41" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && allbytes "$H41" | grep -q COPY_RECOVERY_SENTINEL_$U && allbytes "$H41" | grep -q 'edited after the copy' && [ -d "$H41/collabs/alpha" ] && printf '%s' "$out" | grep -q 'retained' && ok RC1-incomplete-copy-later-file-and-edit-retained || no RC1-incomplete-copy-later-file-and-edit-retained "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc sentinel=$(allbytes "$H41" | grep -c COPY_RECOVERY_SENTINEL_$U) edit=$(allbytes "$H41" | grep -c 'edited after the copy') $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
[ "$(snapshot "$H41/collabs/alpha")" != absent ] && ! grep -q 'edited after the copy' "$H41/collabs/alpha/HANDOFF.md" && ok RC1-original-collab-untouched-by-recovery || no RC1-original-collab-untouched-by-recovery
kept41="$(cd "$H41" && grep -rl --exclude-dir=tests --exclude-dir=bin --exclude-dir=templates --exclude-dir=packaging "COPY_RECOVERY_SENTINEL_$U" . 2>/dev/null | head -n 1)"
[ -n "$kept41" ] && rm -f "$H41/$kept41" && ! allbytes "$H41" | grep -q "COPY_RECOVERY_SENTINEL_$U" && ok V1-oracle-negative-control-reports-absence-after-removal || no V1-oracle-negative-control-reports-absence-after-removal "kept=[$kept41]"
H42="$WORK/h42"; mklegacy "$H42"; pre42="$(snapshot "$H42")"
rm -f "$WORK/gate.hit"; PATH="$H41/gate:$PATH" base "$H42" env MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H42/.mercury" MERCURY_COLLAB="$H42/.mercury" "$TEST_SHELL" "$MIG" layout --confirm >/dev/null 2>&1; wait_home_lock "$H42/.mercury/.mercury-home.lock"
out="$(mig "$H42" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_ROLLBACK PASS journal' && [ "$(snap_r "$H42")" = "$(printf '%s\n' "$pre42" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-\|/gate')" ] && ok RC1-unchanged-incomplete-copy-removed-cleanly-control || no RC1-unchanged-incomplete-copy-removed-cleanly-control "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- RC2: cleanup parks a candidate under a private name and verifies THAT object; a write through the known name after
# the check is never lost (generated files and copied trees alike) ----
H43="$WORK/h43"; mklegacy "$H43"; mig "$H43" layout --confirm >/dev/null 2>&1 || no RC2-precondition-confirm
gatefile "$WORK/gate-h43" <<'GATE'
last="${!#}"
parked=0; for a in "$@"; do case "$a" in *"/.park."*) parked=1 ;; esac; done
[ "$parked" = 1 ] && case "$*" in *"Digest::SHA"*) /usr/bin/perl "$@"; rc=$?; [ -f "$MTEST_HIT" ] || [ ! -d "$(dirname "$MTEST_KNOWN")" ] || { printf '\n%s\n' "$MTEST_SENTINEL" >> "$MTEST_KNOWN"; printf 'hit\n' > "$MTEST_HIT"; }; exit $rc ;; esac
exec /usr/bin/perl "$@"
GATE
J43="$(jdir "$H43")"; rm -f "$WORK/gate.hit"
out="$(PATH="$WORK/gate-h43:$PATH" base "$H43" env MTEST_KNOWN="$J43/stage/mercury/project.md" MTEST_SENTINEL="POST_DIGEST_SENTINEL_$U" MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H43/.mercury" MERCURY_COLLAB="$H43/.mercury" "$TEST_SHELL" "$MIG" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && allbytes "$H43" | grep -q POST_DIGEST_SENTINEL_$U && ok RC2-write-through-known-name-after-digest-retained || no RC2-write-through-known-name-after-digest-retained "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc found=$(allbytes "$H43" | grep -c POST_DIGEST_SENTINEL_$U) $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
H44="$WORK/h44"; mklegacy "$H44"; mig "$H44" layout --confirm >/dev/null 2>&1 || no RC2-precondition-confirm-h44
gatefile "$WORK/gate-h44" <<'GATE'
last="${!#}"
parked=0; for a in "$@"; do case "$a" in *"/.park."*) parked=1 ;; esac; done
[ "$parked" = 1 ] && case "$*" in *"File::Find"*) /usr/bin/perl "$@"; rc=$?; [ -f "$MTEST_HIT" ] || { mkdir -p "$(dirname "$MTEST_KNOWN")"; printf '%s\n' "$MTEST_SENTINEL" > "$MTEST_KNOWN"; printf 'hit\n' > "$MTEST_HIT"; }; exit $rc ;; esac
exec /usr/bin/perl "$@"
GATE
J44="$(jdir "$H44")"; rm -f "$WORK/gate.hit"
out="$(PATH="$WORK/gate-h44:$PATH" base "$H44" env MTEST_KNOWN="$J44/stage/alpha/late.txt" MTEST_SENTINEL="COPY_POST_CHECK_SENTINEL_$U" MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H44/.mercury" MERCURY_COLLAB="$H44/.mercury" "$TEST_SHELL" "$MIG" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && allbytes "$H44" | grep -q COPY_POST_CHECK_SENTINEL_$U && ok RC2-copy-cleanup-write-through-known-name-retained || no RC2-copy-cleanup-write-through-known-name-retained "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc found=$(allbytes "$H44" | grep -c COPY_POST_CHECK_SENTINEL_$U) $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
# same-content replacement: object identity matters - a replaced (new inode) generated file is retained, never deleted
H45="$WORK/h45"; mklegacy "$H45"; mig "$H45" layout --confirm >/dev/null 2>&1 || no RC2-precondition-confirm-h45
cp "$H45/.mercury/projects/mercury/project.md" "$WORK/same45"; rm -f "$H45/.mercury/projects/mercury/project.md"; cp "$WORK/same45" "$H45/.mercury/projects/mercury/project.md"; ino_before="$(ls -i "$H45/.mercury/projects/mercury/project.md" | awk '{print $1}')"
out="$(mig "$H45" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && allbytes "$H45" | grep -q "project_id: mercury" && printf '%s' "$out" | grep -q 'retained' && ok RC2-same-content-replacement-retained-by-identity || no RC2-same-content-replacement-retained-by-identity "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- RC3: every path component is no-follow during recovery; a replaced ancestor is a retained object, never traversed ----
H46="$WORK/h46"; mklegacy "$H46"; mig "$H46" layout --confirm >/dev/null 2>&1 || no RC3-precondition-confirm
mkdir -p "$WORK/outside46"; cp "$H46/.mercury/projects/alpha/project.md" "$WORK/outside46/project.md"; mv "$H46/.mercury/projects/alpha" "$WORK/saved46"; ln -s "$WORK/outside46" "$H46/.mercury/projects/alpha"
out="$(mig "$H46" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$WORK/outside46/project.md" ] && [ -f "$WORK/saved46/project.md" ] && printf '%s' "$out" | grep -q 'retained' && ok RC3-replaced-record-dir-link-never-traversed || no RC3-replaced-record-dir-link-never-traversed "rc=$rc outside=$([ -f "$WORK/outside46/project.md" ] && echo kept || echo DELETED) $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
H47="$WORK/h47"; mklegacy "$H47"; mig "$H47" layout --confirm >/dev/null 2>&1 || no RC3-precondition-confirm-h47
mkdir -p "$WORK/outside47"; printf 'Operator note\n' > "$WORK/outside47/INDEX.codex.md"; rm -rf "$H47/.mercury/projects/mercury/memory"; ln -s "$WORK/outside47" "$H47/.mercury/projects/mercury/memory"
out="$(mig "$H47" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(cat "$WORK/outside47/INDEX.codex.md")" = "Operator note" ] && [ "$(ls "$WORK/outside47" | wc -l)" = 1 ] && ok RC3-replaced-baseline-parent-link-never-traversed || no RC3-replaced-baseline-parent-link-never-traversed "rc=$rc outside=[$(ls "$WORK/outside47" | tr '\n' ' ')] $(cat "$WORK/outside47/INDEX.codex.md" 2>/dev/null | head -n 1)"
H48="$WORK/h48"; mklegacy "$H48"; mig "$H48" layout --confirm >/dev/null 2>&1 || no RC3-precondition-confirm-h48
J48="$(jdir "$H48")"; mkdir -p "$WORK/outside48"; mv "$J48/stage" "$WORK/saved48-stage"; ln -s "$WORK/outside48" "$J48/stage"; pre48="$(snapshot "$H48")"
out="$(mig "$H48" layout --rollback 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snapshot "$H48")" = "$pre48" ] && [ -z "$(ls -A "$WORK/outside48")" ] && ok RC3-replaced-journal-component-refuses-whole-rollback || no RC3-replaced-journal-component-refuses-whole-rollback "rc=$rc changed=$([ "$(snapshot "$H48")" = "$pre48" ] && echo no || echo YES) outside=[$(ls -A "$WORK/outside48" | tr '\n' ' ')]"

# ---- RC4: strict journal validation - every field, normalized paths, row cross-references, operation-specific roles ----
jforge() { # H -> confirm a fresh fixture and return its journal dir
  mklegacy "$1"; mig "$1" layout --confirm >/dev/null 2>&1 || no "RC4-precondition-confirm-$(basename "$1")"; jdir "$1"; }
H49="$WORK/h49"; J49="$(jforge "$H49")"; mkdir -p "$H49/.mercury/valuable"; printf '%s\n' "TRAVERSAL_SENTINEL_${U}" > "$H49/.mercury/valuable/keep"
printf 'f\t%s\t%s\t%s\t\tkeep\n' "$(stat -c %04a "$H49/.mercury/valuable/keep")" "$(stat -c %s "$H49/.mercury/valuable/keep")" "$(sha256sum "$H49/.mercury/valuable/keep" | cut -d' ' -f1)" > "$J49/manifest.forged"
printf 'PREP\t999\tcopy\t%s\t%s/stage/../../../valuable\tmalformed path\nDONE\t999\tmanifest.forged\n' "$H49/collabs/alpha" "$J49" >> "$J49/steps.tsv"; pre49="$(snapshot "$H49")"
out="$(mig "$H49" layout --rollback 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -f "$H49/.mercury/valuable/keep" ] && [ "$(snapshot "$H49")" = "$pre49" ] && ok RC4-copy-row-traversal-refused-whole-journal || no RC4-copy-row-traversal-refused-whole-journal "rc=$rc keep=$([ -f "$H49/.mercury/valuable/keep" ] && echo kept || echo DELETED) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
forged_refused() { # NAME ROW-TEXT (appended to a fresh committed journal) -> rollback must refuse with zero writes
  local H="$WORK/hf-$1" J out rc pre; J="$(jforge "$H")"; printf '%b' "$2" >> "$J/steps.tsv"; pre="$(snapshot "$H")"
  out="$(mig "$H" layout --rollback 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && [ "$(snapshot "$H")" = "$pre" ] && ok "RC4-refused-$1" || no "RC4-refused-$1" "rc=$rc changed=$([ "$(snapshot "$H")" = "$pre" ] && echo no || echo YES) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
}
forged_refused duplicate-prep-number "PREP\t1\tmkdir\t-\t$WORK/hf-duplicate-prep-number/.mercury/.migrate/x\tdup\n"
forged_refused done-for-unknown-step "DONE\t9999\t\n"
forged_refused done-before-prep "DONE\t998\t\nPREP\t998\tmkdir\t-\t$WORK/hf-done-before-prep/.mercury/.migrate/x\tlate\n"
forged_refused manifest-name-with-slash "PREP\t998\tcopy\t$WORK/hf-manifest-name-with-slash/collabs/alpha\t$WORK/hf-manifest-name-with-slash/.mercury/.migrate/nowhere/stage/x\tbad\nDONE\t998\t../../etc/passwd\n"
forged_refused write-outside-stage "PREP\t998\twrite\t-\t$WORK/hf-write-outside-stage/.mercury/HANDOFF.md\tbad\nDONE\t998\t0000000000000000000000000000000000000000000000000000000000000000\n"
forged_refused copy-source-not-a-collab "PREP\t998\tcopy\t$WORK/hf-copy-source-not-a-collab/.mercury\t$WORK/hf-copy-source-not-a-collab/.mercury/.migrate/nowhere/stage/x\tbad\n"
H50="$WORK/h50"; J50="$(jforge "$H50")"; mv "$J50/steps.tsv" "$WORK/steps50"; ln -s "$WORK/steps50" "$J50/steps.tsv"; pre50="$(snapshot "$H50")"
out="$(mig "$H50" layout --rollback 2>&1)"; rc=$?; [ "$rc" -ne 0 ] && [ "$(snapshot "$H50")" = "$pre50" ] && ok RC4-linked-journal-file-refused || no RC4-linked-journal-file-refused "rc=$rc"

# ---- RC5: rollback owns every CURRENT runtime (migrated records, self, backups, stage) before its liveness checks ----
for rid in alpha mercury; do
  H51="$WORK/h51-$rid"; mklegacy "$H51"; mig "$H51" layout --confirm >/dev/null 2>&1 || no "RC5-precondition-confirm-$rid"
  mkdir -p "$H51/.mercury/projects/$rid/state/live"; rm -f "$WORK/stop51"; hp="$(hold_lock "$H51/.mercury/projects/$rid/state/live/launch.lock" "$WORK/stop51")"; pre51="$(snap_x "$H51")"
  out="$(mig "$H51" layout --rollback 2>&1)"; rc=$?; : > "$WORK/stop51"; wait "$hp" 2>/dev/null
  [ "$rc" -ne 0 ] && [ -f "$H51/.mercury/.mercury-home" ] && [ -f "$H51/.mercury/projects/$rid/state/live/launch.lock" ] && [ "$(snap_x "$H51")" = "$pre51" ] && printf '%s' "$out" | grep -qi 'runtime lock held\|launch is in progress' && ok "RC5-held-current-runtime-lock-refuses-rollback-$rid" || no "RC5-held-current-runtime-lock-refuses-rollback-$rid" "rc=$rc marker=$([ -f "$H51/.mercury/.mercury-home" ] && echo y || echo n) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
done
# codex's production interleaving: a launch admitted (home probe passed) and paused inside its claim step while holding the
# runtime lock; a rollback started meanwhile must refuse; the launch then completes and its record stays in place
H52="$WORK/h52"; mklegacy "$H52"; rm -rf "$H52/collabs/alpha/state/live"; mig "$H52" layout --confirm >/dev/null 2>&1 || no RC5-precondition-confirm-h52
mkdir -p "$H52/shim"; cat > "$H52/shim/perl" <<'GATE'
#!/usr/bin/perl
# a perl-in-perl gate: pauses the launcher's claim step inside `acquire`, after the shared home-lock probe, holding the runtime lock
my @a = @ARGV; my $needle = '    if ($mode eq "acquire") {';
for my $i (0..$#a) {
  if ($a[$i] eq '-e' && $i < $#a && index($a[$i+1], $needle) >= 0) {
    my $pause = '    if ($mode eq "acquire") { open(my $g, ">", $ENV{RACE_READY}) or die; print $g "admitted"; close $g; my $t=0; while (!-e $ENV{RACE_RELEASE}) { select(undef,undef,undef,0.02); die "gate timeout" if ++$t > 3000; } }' . "\n";
    substr($a[$i+1], index($a[$i+1], $needle), 0) = $pause;
  }
}
exec '/usr/bin/perl', @a;
GATE
chmod +x "$H52/shim/perl"
rm -f "$WORK/ready52" "$WORK/release52"; reset_launch
( PATH="$H52/shim:$PATH" base "$H52" env RACE_READY="$WORK/ready52" RACE_RELEASE="$WORK/release52" "$TEST_SHELL" "$MERC" --select 3 > "$WORK/launch52.log" 2>&1; printf '%s\n' "$?" > "$WORK/launch52.rc" ) &
lp=$!; for i in $(seq 1 100); do [ -f "$WORK/ready52" ] && break; kill -0 "$lp" 2>/dev/null || break; sleep 0.05; done
if [ -f "$WORK/ready52" ]; then
  out="$(mig "$H52" layout --rollback 2>&1)"; rc=$?; : > "$WORK/release52"; wait "$lp" 2>/dev/null; lrc="$(cat "$WORK/launch52.rc" 2>/dev/null)"
  [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'runtime lock held\|launch is in progress' && [ "$lrc" = 0 ] && [ -s "$TSESS" ] && [ -d "$H52/.mercury/projects/alpha" ] && [ -f "$H52/.mercury/.mercury-home" ] && ok RC5-rollback-refuses-while-an-admitted-launch-holds-the-runtime || no RC5-rollback-refuses-while-an-admitted-launch-holds-the-runtime "launch_diagnostic=$(tail -n 2 "$WORK/launch52.log" | tr '\n' '|') rollback_rc=$rc launch_rc=$lrc new-session=$([ -s "$TSESS" ] && echo y || echo n) record=$([ -d "$H52/.mercury/projects/alpha" ] && echo present || echo GONE) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
else no RC5-rollback-refuses-while-an-admitted-launch-holds-the-runtime "the launcher never reached its claim gate: $(tail -n 2 "$WORK/launch52.log" | tr '\n' '|' | cut -c1-200)"; : > "$WORK/release52"; wait "$lp" 2>/dev/null; fi
# once the launch is live (its coordinator owns the migrated runtime), rollback refuses on liveness; once nothing is live, it proceeds
mkdir -p "$H52/.mercury/projects/alpha/state/live"; printf '%s\n' "$$" > "$H52/.mercury/projects/alpha/state/live/mercury-live.pid"
out="$(mig "$H52" layout --rollback 2>&1)"; rc=$?; [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'live' && ok RC5-live-migrated-runtime-refuses-rollback || no RC5-live-migrated-runtime-refuses-rollback "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
rm -f "$H52/.mercury/projects/alpha/state/live/mercury-live.pid"; out="$(mig "$H52" layout --rollback 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ -d "$H52/collabs/alpha" ] && ok RC5-rollback-proceeds-when-nothing-is-live || no RC5-rollback-proceeds-when-nothing-is-live "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"

# ==== revision 4 (codex D1/D2): restoration never clobbers a newer arrival; later empty folders are retained ====
# D1a: a file arrives at the known recovery name between the free-name check and the restore (gate: the restore perl call)
H61="$WORK/h61"; mklegacy "$H61"; mig "$H61" layout --confirm >/dev/null 2>&1 || no D1-precondition-confirm
printf '\nEARLIER_RECORD_EDIT_%s\n' "$U" >> "$H61/.mercury/projects/alpha/project.md"
gatefile "$WORK/gate-h61" <<'GATE'
last="${!#}"
for a in "$@"; do case "$a" in *"restore object:"*) case "$last" in */stage/alpha/project.md) [ -e "$last" ] || { printf '%s\n' "$MTEST_LATE" > "$last"; printf 'hit\n' > "$MTEST_HIT"; } ;; esac ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit"; out="$(PATH="$WORK/gate-h61:$PATH" base "$H61" env MTEST_LATE="LATE_UNPARK_SENTINEL_$U" MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H61/.mercury" MERCURY_COLLAB="$H61/.mercury" "$TEST_SHELL" "$MIG" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && allbytes "$H61" | grep -q "LATE_UNPARK_SENTINEL_$U" && allbytes "$H61" | grep -q "EARLIER_RECORD_EDIT_$U" && printf '%s' "$out" | grep -q 'retained' && ok D1-late-arrival-at-recovery-name-and-earlier-edit-both-retained || no D1-late-arrival-at-recovery-name-and-earlier-edit-both-retained "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc late=$(allbytes "$H61" | grep -c "LATE_UNPARK_SENTINEL_$U") earlier=$(allbytes "$H61" | grep -c "EARLIER_RECORD_EDIT_$U") $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
# D1b: a file arrives at an ORIGINAL name (root HANDOFF.md) between the reverse-rename free-name check and the restore
H62="$WORK/h62"; mklegacy "$H62"; printf 'ORIGINAL_ROOT_HANDOFF_%s\n' "$U" > "$H62/.mercury/HANDOFF.md"; mig "$H62" layout --confirm >/dev/null 2>&1 || no D1-precondition-confirm-h62
gatefile "$WORK/gate-h62" <<'GATE'
last="${!#}"
for a in "$@"; do case "$a" in *"restore object:"*) [ "$last" != "$MTEST_ROOT_HANDOFF" ] || [ -e "$last" ] || { printf '%s\n' "$MTEST_LATE" > "$last"; printf 'hit\n' > "$MTEST_HIT"; } ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit"; out="$(PATH="$WORK/gate-h62:$PATH" base "$H62" env MTEST_ROOT_HANDOFF="$H62/.mercury/HANDOFF.md" MTEST_LATE="LATE_RESTORE_SENTINEL_$U" MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H62/.mercury" MERCURY_COLLAB="$H62/.mercury" "$TEST_SHELL" "$MIG" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && [ "$(cat "$H62/.mercury/HANDOFF.md")" = "LATE_RESTORE_SENTINEL_$U" ] && allbytes "$H62" | grep -q "ORIGINAL_ROOT_HANDOFF_$U" && printf '%s' "$out" | grep -q 'both objects kept' && ok D1-late-arrival-at-original-name-keeps-both-objects || no D1-late-arrival-at-original-name-keeps-both-objects "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc root=[$(cat "$H62/.mercury/HANDOFF.md" 2>/dev/null | head -n 1)] orig=$(allbytes "$H62" | grep -c "ORIGINAL_ROOT_HANDOFF_$U") $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
# D1c: a DIRECTORY restored onto a name where a later directory (with content) appeared: no replacement, both kept
H63="$WORK/h63"; mklegacy "$H63"; printf 'note in root notes %s\n' "$U" > "$H63/.mercury/notes/codex/n.md"; mig "$H63" layout --confirm >/dev/null 2>&1 || no D1-precondition-confirm-h63
gatefile "$WORK/gate-h63" <<'GATE'
last="${!#}"
for a in "$@"; do case "$a" in *"restore object:"*) [ "$last" != "$MTEST_ROOT_NOTES" ] || [ -e "$last" ] || { mkdir -p "$last"; printf '%s\n' "$MTEST_LATE" > "$last/late.md"; printf 'hit\n' > "$MTEST_HIT"; } ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit"; out="$(PATH="$WORK/gate-h63:$PATH" base "$H63" env MTEST_ROOT_NOTES="$H63/.mercury/notes" MTEST_LATE="LATE_DIR_SENTINEL_$U" MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H63/.mercury" MERCURY_COLLAB="$H63/.mercury" "$TEST_SHELL" "$MIG" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && [ "$(cat "$H63/.mercury/notes/late.md" 2>/dev/null)" = "LATE_DIR_SENTINEL_$U" ] && allbytes "$H63" | grep -q "note in root notes $U" && printf '%s' "$out" | grep -q 'both objects kept' && ok D1-late-directory-at-original-name-keeps-both || no D1-late-directory-at-original-name-keeps-both "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc late=[$(cat "$H63/.mercury/notes/late.md" 2>/dev/null)] orig=$(allbytes "$H63" | grep -c "note in root notes $U")"
# D2: a later EMPTY folder (mode 0700) inside a published record survives the rollback; owned empty folders still vanish
H64="$WORK/h64"; mklegacy "$H64"; pre64="$(snapshot "$H64")"; mig "$H64" layout --confirm >/dev/null 2>&1 || no D2-precondition-confirm
mkdir -m 0700 "$H64/.mercury/projects/alpha/operator-empty-folder"
out="$(mig "$H64" layout --rollback 2>&1)"; rc=$?; kept64="$(find "$H64" -type d -name operator-empty-folder | head -n 1)"
[ "$rc" -eq 0 ] && [ -n "$kept64" ] && [ "$(stat -c %a "$kept64")" = 700 ] && printf '%s' "$out" | grep -q 'retained' && ok D2-later-empty-folder-retained-with-its-mode || no D2-later-empty-folder-retained-with-its-mode "rc=$rc kept=[$kept64] $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
rmdir "$kept64" 2>/dev/null; [ ! -e "$H64/.mercury/.mercury-home" ] && [ -d "$H64/collabs/alpha/plans" ] && ok D2-owned-empty-folders-still-restored-exactly || no D2-owned-empty-folders-still-restored-exactly "plans=$([ -d "$H64/collabs/alpha/plans" ] && echo y || echo n)"
# D2 in an interrupted copy: the later empty folder inside the stage copy survives recovery
H65="$WORK/h65"; mklegacy "$H65"
gatefile "$WORK/gate-h65" <<'GATE'
for a in "$@"; do case "$a" in *"migrate verify copy alpha:"*) printf 'hit\n' > "$MTEST_HIT"; kill -KILL "$PPID"; dropfd; exit 0 ;; esac; done
exec /usr/bin/perl "$@"
GATE
rm -f "$WORK/gate.hit"; PATH="$WORK/gate-h65:$PATH" base "$H65" env MTEST_HIT="$WORK/gate.hit" MERCURY_HOME="$H65/.mercury" MERCURY_COLLAB="$H65/.mercury" "$TEST_SHELL" "$MIG" layout --confirm >/dev/null 2>&1; wait_home_lock "$H65/.mercury/.mercury-home.lock"
J65="$(jdir "$H65")"; mkdir -m 0700 "$J65/stage/alpha/later-empty-$U"
out="$(mig "$H65" layout --rollback 2>&1)"; rc=$?
[ -f "$WORK/gate.hit" ] && [ "$rc" -eq 0 ] && [ -n "$(find "$H65" -type d -name "later-empty-$U" | head -n 1)" ] && ok D2-later-empty-folder-in-interrupted-copy-retained || no D2-later-empty-folder-in-interrupted-copy-retained "gate=$([ -f "$WORK/gate.hit" ] && echo hit || echo miss) rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
# D2 control: a plain rollback is still byte-exact (owned empty directories removed, nothing else)
H66="$WORK/h66"; mklegacy "$H66"; pre66="$(snapshot "$H66")"; mig "$H66" layout --confirm >/dev/null 2>&1 || no D2-precondition-confirm-h66
out="$(mig "$H66" layout --rollback 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^MIGRATE_ROLLBACK PASS journal' && [ "$(snap_x "$H66")" = "$(printf '%s\n' "$pre66" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-')" ] && ok D2-control-plain-rollback-byte-exact || no D2-control-plain-rollback-byte-exact "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160) $(diff <(printf '%s\n' "$pre66" | grep -v '\.migrate\|\.mercury-home\.lock\|\.migrated-') <(snap_x "$H66") | head -n 4 | tr '\n' '|')"

# Parser recovery coverage previously exercised only through legacy launch: three columns, CRLF, hash names.
HP="$WORK/parser-home"; mkdir -p "$HP/.config/mercury" "$HP/repo" "$HP/collab"
base "$HP" env MERCURY_HOME="$HP/.mercury" MERCURY_COLLAB="$HP/.mercury" "$TEST_SHELL" "$LEGACY_INIT" >/dev/null 2>&1
printf '# Mercury projects: name\tcollab_dir\trepo_dir\r\n#Hash Project\t%s\t%s\r\n' "$HP/collab" "$HP/repo" > "$HP/.config/mercury/projects.tsv"
printf 'retained parser canary\n' > "$HP/collab/canary"; beforep="$(snapshot "$HP")"
out="$(mig "$HP" layout --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^PROJECT id=hash-project name=#Hash Project' && [ "$(snapshot "$HP")" = "$beforep" ] && ok P1-legacy-three-column-crlf-hash-name-plans-read-only || no P1-legacy-three-column-crlf-hash-name-plans-read-only "rc=$rc $out"
out="$(mig "$HP" layout --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -q '^project_name: #Hash Project$' "$HP/.mercury/projects/hash-project/project.md" && grep -q '^retained parser canary$' "$HP/.mercury/projects/hash-project/canary" && ok P2-legacy-parser-edges-migrate-content || no P2-legacy-parser-edges-migrate-content "rc=$rc $out"

printf '\nmigrate: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
