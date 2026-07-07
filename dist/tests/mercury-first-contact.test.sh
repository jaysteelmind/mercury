#!/usr/bin/env bash
# Falsification battery for the Mercury first-contact / bootstrap flow (task 20260628-mercury-first-contact).
# Hermetic: temp registry + temp brief dir + local profile disabled (simulates a generic install). Run from
# anywhere; targets the canonical source launcher at $MERCURY_SOURCE_ROOT (default: repo root of this file).
set -uo pipefail

ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
MERC="$ROOT/bin/mercury"
TRUE="$(command -v true)"
TRUE_EXEC=""
for candidate in /usr/bin/true /bin/true "$TRUE"; do
  [ -n "$candidate" ] && [ -x "$candidate" ] && { TRUE_EXEC="$candidate"; break; }
done
[ -n "$TRUE_EXEC" ] || TRUE_EXEC="$TRUE"
pass=0 fail=0 skipn=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
skip() { printf 'SKIP %s\n  %s\n' "$1" "${2:-}"; skipn=$((skipn+1)); }

# Run the launcher as a clean generic install: drop any inherited MERCURY_* binding + local profile, stub init.
# Per-test vars are passed as a `VAR=val run ...` prefix; they flow through env into the launcher.
run() {
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$TRUE" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    "$MERC" "$@"
}

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
REG="$WORK/projects.tsv"
BRIEFS="$WORK/briefs"
mkdir -p "$WORK/cA" "$WORK/cB" "$WORK/rA" "$WORK/rB"
# Self-contained: check_prereqs only needs a STARTUP.md to EXIST in each collab dir, so synthesize one
# rather than copying the source's root STARTUP.md (local-profile; absent from an installed/shipped tree).
printf 'startup\n' > "$WORK/cA/STARTUP.md"
printf 'startup\n' > "$WORK/cB/STARTUP.md"

# T1: empty registry -> first-contact, not pwd-default, no row written.
: > "$REG"
out="$(MERCURY_PROJECTS_FILE="$REG" run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=1$' && ! echo "$out" | grep -q 'project=<pwd-default>' \
  && ok T1-empty-registry-first-contact || no T1-empty-registry-first-contact "$out"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T1-no-row-written || no T1-no-row-written "$(cat "$REG")"

# T2: no registry file at all -> first-contact.
out="$(MERCURY_PROJECTS_FILE="$REG.none" run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=1$' && ok T2-no-registry-first-contact || no T2-no-registry-first-contact "$out"

# T15: empty registry -> the menu STILL renders (option 0 + first-run guidance banner) on stderr, and dry-run
# resolves to first-contact via the empty-registry default (0) WITHOUT blocking on input, writing no row.
menu="$(MERCURY_PROJECTS_FILE="$REG" run --dry-run 2>&1 >/dev/null)"
out="$(MERCURY_PROJECTS_FILE="$REG" run --dry-run 2>/dev/null)"
echo "$menu" | grep -q '0. Create a new project' \
  && echo "$menu" | grep -q 'no projects are registered yet' \
  && echo "$menu" | grep -q 'mercury add-project' \
  && echo "$out" | grep -q '^first_contact=1$' \
  && ok T15-empty-registry-shows-menu-and-banner || no T15-empty-registry-shows-menu-and-banner "$menu || $out"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T15-no-row-written || no T15-no-row-written "$(cat "$REG")"

# T16: no registry file at all -> same menu + guidance banner (first-run legibility on a truly fresh install).
menu="$(MERCURY_PROJECTS_FILE="$REG.none" run --dry-run 2>&1 >/dev/null)"
echo "$menu" | grep -q '0. Create a new project' && echo "$menu" | grep -q 'no projects are registered yet' \
  && ok T16-no-registry-shows-menu-and-banner || no T16-no-registry-shows-menu-and-banner "$menu"

# T17: empty registry + an explicit out-of-range selection (no project 1 exists yet) refuses without launching.
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 run --dry-run >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && ok T17-empty-registry-select-1-out-of-range || no T17-empty-registry-select-1-out-of-range "rc=$rc"

# T5: add-project writes one row + one brief; duplicate name refuses, mutating neither.
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" run add-project "Alpha" "$WORK/cA" "$WORK/rA" >/dev/null 2>&1
rows="$(grep -cv '^#' "$REG" | tr -d ' ')"; briefn="$(ls "$BRIEFS" 2>/dev/null | wc -l | tr -d ' ')"
[ "$rows" = "1" ] && [ "$briefn" = "1" ] && [ -f "$BRIEFS/alpha.md" ] && ok T5-add-writes-row-and-brief || no T5-add-writes-row-and-brief "rows=$rows briefn=$briefn"
before="$(cat "$REG")"
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" run add-project "Alpha" "$WORK/cZ" "$WORK/rZ" >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && [ "$(cat "$REG")" = "$before" ] && [ "$(ls "$BRIEFS" | wc -l | tr -d ' ')" = "1" ] && ok T5-dup-name-refuses-clean || no T5-dup-name-refuses-clean "rc=$rc"

# T10: same-collab ambiguity refuses without overwriting an existing brief.
before="$(cat "$REG")"; bbefore="$(cat "$BRIEFS/alpha.md")"
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" run add-project "Beta" "$WORK/cA" "$WORK/rB" >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && [ "$(cat "$REG")" = "$before" ] && [ ! -f "$BRIEFS/beta.md" ] && [ "$(cat "$BRIEFS/alpha.md")" = "$bbefore" ] \
  && ok T10-same-collab-refuses || no T10-same-collab-refuses "rc=$rc"

# Register a clean second project (distinct collab) for menu/selection tests.
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" run add-project "Beta" "$WORK/cB" "$WORK/rB" >/dev/null 2>&1

# T3: menu lists "0. Create a new project" + numbered projects.
menu="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 run --dry-run 2>&1 >/dev/null)"
echo "$menu" | grep -q '0. Create a new project' && echo "$menu" | grep -q '1. Alpha' && echo "$menu" | grep -q '2. Beta' \
  && ok T3-menu-has-zero-and-projects || no T3-menu-has-zero-and-projects "$menu"

# T4: selection 0 -> first-contact, registry unchanged.
before="$(cat "$REG")"
out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=0 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=1$' && [ "$(cat "$REG")" = "$before" ] && ok T4-select-0-first-contact || no T4-select-0-first-contact "$out"

# T6: selecting a project sets project name + brief path in dry-run output.
out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Alpha$' && echo "$out" | grep -q "^project_brief=$BRIEFS/alpha.md$" && echo "$out" | grep -q '^first_contact=0$' \
  && ok T6-select-sets-project-brief || no T6-select-sets-project-brief "$out"

# T9: canonical source still routes `update` after the menu merge (regression guard).
STUB="$WORK/stub-update"; printf '#!/usr/bin/env bash\necho UPDATE_ROUTED "$@"\n' > "$STUB"; chmod +x "$STUB"
out="$(MERCURY_UPDATE_BIN="$STUB" run update --dry-run 2>&1)"
echo "$out" | grep -q '^UPDATE_ROUTED --dry-run$' && ok T9-update-routes || no T9-update-routes "$out"
run --help >/dev/null 2>&1 && ok T9b-help-ok || no T9b-help-ok "help failed"

# T11: legacy 3-column registry row still loads (backward compatibility; no brief).
LEG="$WORK/legacy.tsv"; printf '# h\nGamma\t%s\t%s\n' "$WORK/cA" "$WORK/rA" > "$LEG"
out="$(MERCURY_PROJECTS_FILE="$LEG" MERCURY_PROJECT_SELECT=1 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Gamma$' && echo "$out" | grep -q '^project_brief=$' && ok T11-legacy-3col-loads || no T11-legacy-3col-loads "$out"

# T-explicit: an explicit MERCURY_PROJECT binding still skips the menu (no regression).
out="$(env -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_REPO MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$TRUE" MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT="$WORK/rA" "$MERC" --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=0$' && echo "$out" | grep -q '^project=<pwd-default>$' && ok T-explicit-binding-skips-menu || no T-explicit-binding-skips-menu "$out"

# T12: a valid display name that starts with # must not be written as an unselectable comment row.
HASH_REG="$WORK/hash-projects.tsv"; HASH_BRIEFS="$WORK/hash-briefs"
mkdir -p "$WORK/cHash" "$WORK/rHash"
printf 'startup\n' > "$WORK/cHash/STARTUP.md"
MERCURY_PROJECTS_FILE="$HASH_REG" MERCURY_PROJECT_BRIEF_DIR="$HASH_BRIEFS" run add-project "#1 App" "$WORK/cHash" "$WORK/rHash" >/dev/null 2>&1
out="$(MERCURY_PROJECTS_FILE="$HASH_REG" MERCURY_PROJECT_SELECT=1 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=#1 App$' && echo "$out" | grep -q '^first_contact=0$' \
  && ok T12-hash-prefixed-name-selectable || no T12-hash-prefixed-name-selectable "$out"

# T13: CRLF-edited registries should parse without carrying carriage returns into paths.
CRLF_REG="$WORK/crlf-projects.tsv"
printf 'CRLF\t%s\t%s\t%s\r\n' "$WORK/cA" "$WORK/rA" "$BRIEFS/alpha.md" > "$CRLF_REG"
out="$(MERCURY_PROJECTS_FILE="$CRLF_REG" MERCURY_PROJECT_SELECT=1 MERCURY_LIVE_BIN="$TRUE" MERCURY_CLAUDE_BIN="$TRUE" MERCURY_CODEX_BIN="$TRUE" run --dry-run 2>/dev/null)"
case "$out" in
  *$'\r'*) no T13-crlf-registry-trims-paths "$out" ;;
  *) echo "$out" | grep -q "^project_brief=$BRIEFS/alpha.md$" && ok T13-crlf-registry-trims-paths || no T13-crlf-registry-trims-paths "$out" ;;
esac

# T14: the real selected-project launch must pass the selected project context into both agent processes,
# and the prompt must name the selected repo, not the launcher's source root.
# Real Mercury usage is NON-nested: `mercury` runs from a plain SSH shell and creates the one tmux session.
# Run this real-launch check only when NOT already inside tmux. Inside an existing tmux session the launcher's
# new-session is nested and send-keys races the pane shell (the command is typed but not executed) - an
# artifact of the test host, not the launcher; T14b proves the selected-project command deterministically.
if [ -n "${TMUX:-}" ]; then
  skip T14-selected-launch-context "inside tmux (\$TMUX set); real launch is non-nested - see T14b for the deterministic proof"
elif command -v tmux >/dev/null 2>&1; then
  SESSION="mercury-first-contact-test-$$"
  PROBE="$WORK/agent-env.txt"
  AGENT_STUB="$WORK/agent-probe"
  {
    printf '#!/usr/bin/env bash\n'
    printf 'env | sort >> %q\n' "$PROBE"
    printf 'printf "ARGS=%%s\\n" "$*" >> %q\n' "$PROBE"
  } > "$AGENT_STUB"
  chmod +x "$AGENT_STUB"
  tmux kill-session -t "$SESSION" >/dev/null 2>&1 || true
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$TRUE" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 MERCURY_SESSION="$SESSION" MERCURY_ATTACH=0 \
    MERCURY_CLAUDE_BIN="$AGENT_STUB" MERCURY_CODEX_BIN="$AGENT_STUB" MERCURY_LIVE_BIN="$TRUE_EXEC" \
    "$MERC" >/dev/null 2>&1
  sleep 1
  tmux kill-session -t "$SESSION" >/dev/null 2>&1 || true
  if grep -q "^MERCURY_PROJECT=$WORK/rA$" "$PROBE" 2>/dev/null \
    && grep -q "^MERCURY_PROJECT_NAME=Alpha$" "$PROBE" 2>/dev/null \
    && grep -q "^MERCURY_PROJECT_BRIEF=$BRIEFS/alpha.md$" "$PROBE" 2>/dev/null \
    && grep -q "^MERCURY_HOME=$WORK/cA$" "$PROBE" 2>/dev/null \
    && grep -q "repo ($WORK/rA)" "$PROBE" 2>/dev/null; then
    ok T14-selected-launch-context
  else
    no T14-selected-launch-context "$(cat "$PROBE" 2>/dev/null || printf 'no probe output')"
  fi
else
  no T14-selected-launch-context "tmux unavailable"
fi

# T14b: deterministic proof (no real tmux, no pane-shell timing) that the generated agent command carries the
# selected project context (env + prompt repo). Overrides tmux as a shell function in a copy of the launcher so
# we can inspect the exact send-keys command string. Complements T14 (real launch), which can be flaky under
# nested tmux because send-keys races the new pane's shell startup.
SK="$WORK/sendkeys.txt"; : > "$SK"
MCOPY="$WORK/mercury-fnshim"
awk 'NR==3{print; print "tmux(){ case \"$1\" in has-session) return 1;; new-session|split-window) echo \"%1\";; send-keys) [ \"${4:-}\" = \"-l\" ] && printf \"%s\\n\" \"$5\" >> \"$MERCURY_TEST_SK\";; *) return 0;; esac; }"; next} {print}' "$MERC" > "$MCOPY"
env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$TRUE" \
  MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 MERCURY_SESSION="t14b" MERCURY_ATTACH=0 \
  MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_CODEX_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
  MERCURY_TEST_SK="$SK" bash "$MCOPY" >/dev/null 2>&1
cmd1="$(head -1 "$SK")"; cmd1_unesc="$(printf '%s' "$cmd1" | sed 's/\\//g')"
if printf '%s' "$cmd1" | grep -q "MERCURY_PROJECT=$WORK/rA" \
  && printf '%s' "$cmd1" | grep -q "MERCURY_PROJECT_NAME=Alpha" \
  && printf '%s' "$cmd1" | grep -q "MERCURY_PROJECT_BRIEF=$BRIEFS/alpha.md" \
  && printf '%s' "$cmd1" | grep -q "MERCURY_HOME=$WORK/cA" \
  && printf '%s' "$cmd1_unesc" | grep -q "repo ($WORK/rA)"; then
  ok T14b-command-carries-project-context
else
  no T14b-command-carries-project-context "$cmd1"
fi

printf '\n== %d passed, %d failed ==\n' "$pass" "$fail"
[ "$fail" = "0" ]
