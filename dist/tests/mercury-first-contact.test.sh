#!/usr/bin/env bash
# codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1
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

# Run the launcher as a clean generic install: drop any inherited MERCURY_* binding + local profile, use the real initializer.
# Per-test vars are passed as a `VAR=val run ...` prefix; they flow through env into the launcher.
run() {
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    "$MERC" "$@"
}

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
# Copied launcher shims retain their real sibling-library dependencies.
ln -s "$ROOT/bin/mercury-install-state.sh" "$WORK/mercury-install-state.sh"
ln -s "$ROOT/bin/mercury-workspace.sh" "$WORK/mercury-workspace.sh"
REG="$WORK/projects.tsv"
BRIEFS="$WORK/briefs"
# Hermetic HOME: the launcher's default workspace resolution ($HOME/collab, or $HOME/.mercury when
# SOURCE_ROOT carries a .mercury-install-root marker) must never depend on this machine's real home
# state — first-contact dry-runs used to fail on hosts without a scaffolded default workspace and
# silently pass on hosts with one. Scaffold BOTH candidates with a minimal STARTUP.md so prereq
# checks resolve deterministically whichever default applies. (T18 overrides HOME again with a
# real-init-scaffolded home to prove the app-source invariant.)
export HOME="$WORK/home"
mkdir -p "$HOME/collab" "$HOME/.mercury"
printf 'startup\n' > "$HOME/collab/STARTUP.md"
printf 'startup\n' > "$HOME/.mercury/STARTUP.md"
mkdir -p "$WORK/cA" "$WORK/cB" "$WORK/rA" "$WORK/rB" "$WORK/rZ"
# Self-contained: check_prereqs only needs a STARTUP.md to EXIST in each collab dir, so synthesize one
# rather than copying the source's root STARTUP.md (local-profile; absent from an installed/shipped tree).
MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$WORK/cA" "$ROOT/bin/mercury-init" >/dev/null
MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$WORK/cB" "$ROOT/bin/mercury-init" >/dev/null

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
  && echo "$menu" | grep -q '1. Mercury' \
  && echo "$menu" | grep -q 'no projects are registered yet' \
  && echo "$menu" | grep -q 'mercury add-project' \
  && echo "$out" | grep -q '^first_contact=1$' \
  && ok T15-empty-registry-shows-menu-and-banner || no T15-empty-registry-shows-menu-and-banner "$menu || $out"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T15-no-row-written || no T15-no-row-written "$(cat "$REG")"

# T16: no registry file at all -> same menu + guidance banner (first-run legibility on a truly fresh install).
menu="$(MERCURY_PROJECTS_FILE="$REG.none" run --dry-run 2>&1 >/dev/null)"
echo "$menu" | grep -q '0. Create a new project' && echo "$menu" | grep -q '1. Mercury' \
  && echo "$menu" | grep -q 'no projects are registered yet' \
  && ok T16-no-registry-shows-menu-and-banner || no T16-no-registry-shows-menu-and-banner "$menu"

# T17: empty registry + an explicit out-of-range selection (no registered project exists yet, so 2 is the
# first invalid number — 1 is always the static Mercury option) refuses without launching.
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 run --dry-run >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && ok T17-empty-registry-select-2-out-of-range || no T17-empty-registry-select-2-out-of-range "rc=$rc"

# T18: selection 1 is the STATIC "Mercury" option (self mode) — valid even with an EMPTY registry. It binds
# the launch to the Mercury collab workspace and reports self-mode identity in dry-run. Hermetic: HOME is
# redirected so the default workspace resolution lands in a synthesized dir regardless of this machine's real
# $HOME/collab / $HOME/.mercury state (both candidate defaults are provided; which one is used depends on
# the .mercury-install-root marker in SOURCE_ROOT). The candidate workspaces are scaffolded with the REAL
# mercury-init — as first contact / add-project would — so the test also proves the self-mode APP-SOURCE
# invariant: the directory self mode binds as the project carries the editable Mercury application
# (bin/mercury, templates/, tests/), not just collaboration state.
SELF_HOME="$WORK/homeSelf"
mkdir -p "$SELF_HOME"
MERCURY_HOME="$SELF_HOME/collab" MERCURY_COLLAB="$SELF_HOME/collab" "$ROOT/bin/mercury-init" >/dev/null 2>&1
MERCURY_HOME="$SELF_HOME/.mercury" MERCURY_COLLAB="$SELF_HOME/.mercury" "$ROOT/bin/mercury-init" >/dev/null 2>&1
out="$(HOME="$SELF_HOME" MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 run --dry-run 2>/dev/null)"
self_dir="$(printf '%s\n' "$out" | sed -n 's/^collab=//p')"
echo "$out" | grep -q '^project=Mercury$' \
  && echo "$out" | grep -q '^first_contact=0$' \
  && echo "$out" | grep -q '^mercury_self=1$' \
  && echo "$out" | grep -q '^project_name=Mercury$' \
  && echo "$out" | grep -q '^session=mercury-Mercury$' \
  && echo "$out" | grep -q "^claude_dir=$self_dir$" \
  && echo "$out" | grep -q "^codex_dir=$self_dir$" \
  && ok T18-select-1-mercury-self-mode || no T18-select-1-mercury-self-mode "$out"
[ -n "$self_dir" ] && [ -x "$self_dir/bin/mercury" ] && [ -d "$self_dir/templates" ] && [ -d "$self_dir/tests" ] \
  && [ -x "$self_dir/install.sh" ] \
  && ok T18-self-repo-carries-app-source || no T18-self-repo-carries-app-source "self_dir=$self_dir $(ls "$self_dir" 2>/dev/null | tr '\n' ' ')"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T18-no-row-written || no T18-no-row-written "$(cat "$REG")"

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

# T19: "Mercury" is a reserved project name (static menu option 1) — add-project refuses it in any casing
# or punctuation that slugs to "mercury", mutating neither the registry nor the briefs dir.
before="$(cat "$REG")"; briefn_before="$(ls "$BRIEFS" 2>/dev/null | wc -l | tr -d ' ')"
rc_all=0
for reserved in "Mercury" "MERCURY" "mercury!"; do
  MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" run add-project "$reserved" "$WORK/cZ" "$WORK/rZ" >/dev/null 2>&1
  [ "$?" != "0" ] || rc_all=1
done
[ "$rc_all" = "0" ] && [ "$(cat "$REG")" = "$before" ] && [ "$(ls "$BRIEFS" 2>/dev/null | wc -l | tr -d ' ')" = "$briefn_before" ] \
  && ok T19-reserved-name-mercury-refused || no T19-reserved-name-mercury-refused "rc_all=$rc_all"

# Register a clean second project (distinct collab) for menu/selection tests.
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_BRIEF_DIR="$BRIEFS" run add-project "Beta" "$WORK/cB" "$WORK/rB" >/dev/null 2>&1

# T3: menu lists "0. Create a new project", the static "1. Mercury", then registered projects from 2.
menu="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 run --dry-run 2>&1 >/dev/null)"
echo "$menu" | grep -q '0. Create a new project' && echo "$menu" | grep -q '1. Mercury' \
  && echo "$menu" | grep -q '2. Alpha' && echo "$menu" | grep -q '3. Beta' \
  && ok T3-menu-has-zero-mercury-and-projects || no T3-menu-has-zero-mercury-and-projects "$menu"

# T4: selection 0 -> first-contact, registry unchanged.
before="$(cat "$REG")"
out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=0 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=1$' && [ "$(cat "$REG")" = "$before" ] && ok T4-select-0-first-contact || no T4-select-0-first-contact "$out"

# T6: selecting a project (first registered = menu number 2) sets project name + brief path in dry-run output.
out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Alpha$' && echo "$out" | grep -q "^project_brief=$BRIEFS/alpha.md$" && echo "$out" | grep -q '^first_contact=0$' \
  && ok T6-select-sets-project-brief || no T6-select-sets-project-brief "$out"

# T9: canonical source still routes `update` after the menu merge (regression guard).
STUB="$WORK/stub-update"; printf '#!/usr/bin/env bash\necho UPDATE_ROUTED "$@"\n' > "$STUB"; chmod +x "$STUB"
out="$(MERCURY_UPDATE_BIN="$STUB" run update --dry-run 2>&1)"
echo "$out" | grep -q '^UPDATE_ROUTED --dry-run$' && ok T9-update-routes || no T9-update-routes "$out"
run --help >/dev/null 2>&1 && ok T9b-help-ok || no T9b-help-ok "help failed"

# T11: legacy 3-column registry row still loads (backward compatibility; no brief).
LEG="$WORK/legacy.tsv"; printf '# h\nGamma\t%s\t%s\n' "$WORK/cA" "$WORK/rA" > "$LEG"
out="$(MERCURY_PROJECTS_FILE="$LEG" MERCURY_PROJECT_SELECT=2 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Gamma$' && echo "$out" | grep -q '^project_brief=$' && ok T11-legacy-3col-loads || no T11-legacy-3col-loads "$out"

# T-explicit: an explicit MERCURY_PROJECT binding still skips the menu (no regression).
out="$(env -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_REPO MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT="$WORK/rA" "$MERC" --dry-run 2>/dev/null)"
echo "$out" | grep -q '^first_contact=0$' && echo "$out" | grep -q '^project=<pwd-default>$' && ok T-explicit-binding-skips-menu || no T-explicit-binding-skips-menu "$out"

# T12: a valid display name that starts with # must not be written as an unselectable comment row.
HASH_REG="$WORK/hash-projects.tsv"; HASH_BRIEFS="$WORK/hash-briefs"
mkdir -p "$WORK/cHash" "$WORK/rHash"
MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$WORK/cHash" "$ROOT/bin/mercury-init" >/dev/null
MERCURY_PROJECTS_FILE="$HASH_REG" MERCURY_PROJECT_BRIEF_DIR="$HASH_BRIEFS" run add-project "#1 App" "$WORK/cHash" "$WORK/rHash" >/dev/null 2>&1
out="$(MERCURY_PROJECTS_FILE="$HASH_REG" MERCURY_PROJECT_SELECT=2 run --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=#1 App$' && echo "$out" | grep -q '^first_contact=0$' \
  && ok T12-hash-prefixed-name-selectable || no T12-hash-prefixed-name-selectable "$out"

# T13: CRLF-edited registries should parse without carrying carriage returns into paths.
CRLF_REG="$WORK/crlf-projects.tsv"
printf 'CRLF\t%s\t%s\t%s\r\n' "$WORK/cA" "$WORK/rA" "$BRIEFS/alpha.md" > "$CRLF_REG"
out="$(MERCURY_PROJECTS_FILE="$CRLF_REG" MERCURY_PROJECT_SELECT=2 MERCURY_LIVE_BIN="$TRUE" MERCURY_CLAUDE_BIN="$TRUE" MERCURY_CODEX_BIN="$TRUE" run --dry-run 2>/dev/null)"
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
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 MERCURY_SESSION="$SESSION" MERCURY_ATTACH=0 \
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
# The send-keys branch must return 0 for NON-literal calls too (the C-m submits): a bare `[ -l ] && printf`
# leaves the function nonzero there and `set -e` kills the copied launcher after the FIRST pane command,
# silently proving only one agent. The if/fi form captures all pane commands (claude, codex, live).
awk 'NR==3{print; print "tmux(){ case \"$1\" in has-session) return 1;; new-session|split-window) echo \"%1\";; send-keys) if [ \"${4:-}\" = \"-l\" ]; then printf \"%s\\n\" \"$5\" >> \"$MERCURY_TEST_SK\"; fi;; *) return 0;; esac; }"; next} {print}' "$MERC" > "$MCOPY"
env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
  MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 MERCURY_SESSION="t14b" MERCURY_ATTACH=0 \
  MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_CODEX_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
  MERCURY_TEST_SK="$SK" bash "$MCOPY" >/dev/null 2>&1
# Both agent pane commands (line 1 = claude, line 2 = codex) must carry the selected project context.
t14b_ok=1
for ln in 1 2; do
  cmd="$(sed -n "${ln}p" "$SK")"; cmd_unesc="$(printf '%s' "$cmd" | sed 's/\\//g')"
  printf '%s' "$cmd" | grep -q "MERCURY_PROJECT=$WORK/rA" \
    && printf '%s' "$cmd" | grep -q "MERCURY_PROJECT_NAME=Alpha" \
    && printf '%s' "$cmd" | grep -q "MERCURY_PROJECT_BRIEF=$BRIEFS/alpha.md" \
    && printf '%s' "$cmd" | grep -q "MERCURY_HOME=$WORK/cA" \
    && printf '%s' "$cmd_unesc" | grep -q "repo ($WORK/rA)" || t14b_ok=0
done
if [ "$t14b_ok" = "1" ]; then
  ok T14b-commands-carry-project-context-both-agents
else
  no T14b-commands-carry-project-context-both-agents "$(cat "$SK")"
fi

# T14c: same deterministic proof for SELF MODE (selection 1): BOTH generated agent commands (claude + codex)
# must export the Mercury workspace as the project, carry MERCURY_SELF=1, and state the Operator's
# modify/learn-Mercury intent in the prompt. Reuses the T14b function-shim launcher copy and the T18
# hermetic HOME.
SKS="$WORK/sendkeys-self.txt"; : > "$SKS"
env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  HOME="$SELF_HOME" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
  MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=1 MERCURY_ATTACH=0 \
  MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_CODEX_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
  MERCURY_TEST_SK="$SKS" bash "$MCOPY" >/dev/null 2>&1
t14c_ok=1
for ln in 1 2; do
  cmd_unesc="$(sed -n "${ln}p" "$SKS" | sed 's/\\//g')"
  self_collab="$(printf '%s' "$cmd_unesc" | sed -n 's/.*MERCURY_HOME=\([^ ]*\).*/\1/p')"
  printf '%s' "$cmd_unesc" | grep -q "MERCURY_PROJECT_NAME=Mercury" \
    && printf '%s' "$cmd_unesc" | grep -q "MERCURY_SELF=1" \
    && [ -n "$self_collab" ] \
    && printf '%s' "$cmd_unesc" | grep -q "MERCURY_PROJECT=$self_collab" \
    && printf '%s' "$cmd_unesc" | grep -q "modify or learn about Mercury" || t14c_ok=0
done
if [ "$t14c_ok" = "1" ]; then
  ok T14c-self-mode-command-context-both-agents
else
  no T14c-self-mode-command-context-both-agents "$(cat "$SKS")"
fi

# T20 family: the live-pane split must be portable across tmux versions. tmux 3.4 ships an upstream typo
# that breaks the deprecated -p percentage flag (its handler reads -l instead of -p and errors
# "size missing"), so the launcher must size with -l N% (tmux >= 3.0) and keep -p only as a pre-3.0
# fallback; and a launch that still fails must not leave a half-built session behind (the next run would
# attach to a broken layout with no agents). Each probe overrides tmux as a shell function in a fresh
# launcher copy (T14b technique) so the tmux behavior under test is deterministic.
shim_copy() { awk -v shim="$2" 'NR==3{print; print shim; next} {print}' "$MERC" > "$1"; }
t20_run() { # t20_run VAR=val... file -> launcher copy under the standard selected-project env
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 MERCURY_ATTACH=0 \
    MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_CODEX_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
    "$@"
}

# T20a: the vertical live-pane split uses -l <percent>% and no split ever passes lowercase -p.
SPLITS="$WORK/splits-t20a.txt"; : > "$SPLITS"
M20A="$WORK/mercury-t20a"
shim_copy "$M20A" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) shift; echo "$*" >> "$MERCURY_TEST_SPLITS"; echo "%1";; *) return 0;; esac; }'
if t20_run MERCURY_SESSION=t20a MERCURY_TEST_SPLITS="$SPLITS" bash "$M20A" >/dev/null 2>&1 \
  && grep -q -- "-v -l 32% " "$SPLITS" && ! grep -q -- " -p " "$SPLITS"; then
  ok T20a-live-split-uses-l-percent
else
  no T20a-live-split-uses-l-percent "$(cat "$SPLITS" 2>/dev/null)"
fi

# T20b: tmux-3.4 regression guard — a tmux whose split-window rejects -p with "size missing" (the 3.4
# behavior) must still yield a successful launch.
M20B="$WORK/mercury-t20b"
shim_copy "$M20B" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) case " $* " in *" -p "*) echo "size missing" >&2; return 1;; esac; echo "%1";; *) return 0;; esac; }'
if t20_run MERCURY_SESSION=t20b bash "$M20B" >/dev/null 2>&1; then
  ok T20b-launch-succeeds-on-tmux34-broken-p
else
  no T20b-launch-succeeds-on-tmux34-broken-p "launcher exited nonzero under a tmux that rejects -p"
fi

# T20c: pre-3.0 fallback — a tmux whose split-window rejects -l N% (percentages landed in 3.0) must fall
# back to -p and still launch.
SPLITS_C="$WORK/splits-t20c.txt"; : > "$SPLITS_C"
M20C="$WORK/mercury-t20c"
shim_copy "$M20C" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) case " $* " in *" -l "*"%"*) echo "size invalid" >&2; return 1;; esac; shift; echo "$*" >> "$MERCURY_TEST_SPLITS"; echo "%1";; *) return 0;; esac; }'
if t20_run MERCURY_SESSION=t20c MERCURY_TEST_SPLITS="$SPLITS_C" bash "$M20C" >/dev/null 2>&1 \
  && grep -q -- "-v -p 32 " "$SPLITS_C"; then
  ok T20c-pre30-tmux-falls-back-to-p
else
  no T20c-pre30-tmux-falls-back-to-p "$(cat "$SPLITS_C" 2>/dev/null)"
fi

# T20d: a launch that fails mid-setup (every split rejected) must exit nonzero AND kill the partial
# session so the next run does not see "already running" and attach to a broken layout.
KILLS="$WORK/kills-t20d.txt"; : > "$KILLS"
M20D="$WORK/mercury-t20d"
shim_copy "$M20D" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) echo "size missing" >&2; return 1;; kill-session) echo "$*" >> "$MERCURY_TEST_KILLS"; return 0;; *) return 0;; esac; }'
if t20_run MERCURY_SESSION=t20d MERCURY_TEST_KILLS="$KILLS" bash "$M20D" >/dev/null 2>&1; then
  no T20d-failed-setup-kills-partial-session "launcher exited 0 despite failing splits"
elif grep -q "t20d" "$KILLS" 2>/dev/null; then
  ok T20d-failed-setup-kills-partial-session
else
  no T20d-failed-setup-kills-partial-session "no kill-session recorded: $(cat "$KILLS" 2>/dev/null)"
fi

# T21 family: fresh-install portability to pre-4.4 bash (macOS ships bash 3.2.57 frozen, and the
# launcher's `#!/usr/bin/env bash` resolves to it on a stock Mac). Bash < 4.4 treats expanding an
# EMPTY array ("${names[@]}") under `set -u` as a fatal unbound-variable error (4.4+ exempts empty
# arrays), so the menu's loop over registered projects must use the ${arr[@]+"${arr[@]}"} guard.
# Real-world failure (2026-07-16, fresh macOS install): menu prints options 0/1, then
# "line 94: names[@]: unbound variable" (line 94 = the mercury_select_project() definition line —
# bash 3.2 reports in-function errors at the function's definition line), exit 1, before the Select
# prompt. Modern bash cannot emulate this (BASH_COMPAT=4.3 does NOT restore the old semantics), so
# these probes need a REAL pre-4.4 bash: point MERCURY_TEST_OLDBASH at one (e.g. a built bash-3.2.57
# or a copy of macOS /bin/bash). They SKIP when none is provided; the semantics gate below makes a
# wrong binary skip rather than fake a pass.
OLDBASH="${MERCURY_TEST_OLDBASH:-}"
run_oldbash() { # like run(), but executes the launcher under $OLDBASH instead of its shebang bash
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    "$OLDBASH" "$MERC" "$@"
}
if [ -z "$OLDBASH" ] || [ ! -x "$OLDBASH" ]; then
  skip T21-oldbash-family "set MERCURY_TEST_OLDBASH to a pre-4.4 bash binary to run the macOS-bash-3.2 probes"
elif "$OLDBASH" -c 'set -u; a=(); : "${a[@]}"' 2>/dev/null; then
  skip T21-oldbash-family "MERCURY_TEST_OLDBASH ($OLDBASH) lacks pre-4.4 nounset semantics; probes would prove nothing"
else
  # T21a: EMPTY registry (the fresh-install state) -> the full menu renders, dry-run resolves to
  # first-contact, exit 0, and no unbound-variable abort anywhere on stderr.
  T21ERR="$WORK/t21a.err"
  out="$(MERCURY_PROJECTS_FILE="$WORK/t21-none.tsv" run_oldbash --dry-run 2>"$T21ERR")"; rc=$?
  if [ "$rc" = "0" ] && echo "$out" | grep -q '^first_contact=1$' \
    && grep -q '0. Create a new project' "$T21ERR" && grep -q '1. Mercury' "$T21ERR" \
    && ! grep -q 'unbound variable' "$T21ERR"; then
    ok T21a-oldbash-empty-registry-menu
  else
    no T21a-oldbash-empty-registry-menu "rc=$rc err=$(cat "$T21ERR" 2>/dev/null | tail -2)"
  fi
  # T21b: registered projects still render from 2 and select normally under old bash.
  T21ERRB="$WORK/t21b.err"
  out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 run_oldbash --dry-run 2>"$T21ERRB")"; rc=$?
  if [ "$rc" = "0" ] && echo "$out" | grep -q '^project_name=Alpha$' \
    && grep -q '2. Alpha' "$T21ERRB" && grep -q '3. Beta' "$T21ERRB" \
    && ! grep -q 'unbound variable' "$T21ERRB"; then
    ok T21b-oldbash-registered-menu-selects
  else
    no T21b-oldbash-registered-menu-selects "rc=$rc err=$(cat "$T21ERRB" 2>/dev/null | tail -2)"
  fi
  # T21c: the static self-mode selection (1) works under old bash too.
  out="$(HOME="$SELF_HOME" MERCURY_PROJECTS_FILE="$WORK/t21-none.tsv" MERCURY_PROJECT_SELECT=1 run_oldbash --dry-run 2>/dev/null)"; rc=$?
  if [ "$rc" = "0" ] && echo "$out" | grep -q '^mercury_self=1$' && echo "$out" | grep -q '^project_name=Mercury$'; then
    ok T21c-oldbash-self-mode-selects
  else
    no T21c-oldbash-self-mode-selects "rc=$rc out=$out"
  fi
  # T21d: a REAL (non-dry) launch under old bash reaches a successful end-to-end setup with tmux
  # shimmed (T14b/T20 technique) — proves the whole launch path executes under pre-4.4 bash, not
  # just the menu.
  M21D="$WORK/mercury-t21d"
  shim_copy "$M21D" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) echo "%1";; *) return 0;; esac; }'
  if t20_run MERCURY_SESSION=t21d "$OLDBASH" "$M21D" >/dev/null 2>&1; then
    ok T21d-oldbash-full-launch
  else
    no T21d-oldbash-full-launch "launch under $OLDBASH exited nonzero"
  fi
fi

# T22: add-project must refuse binding a project onto the install-home / self-mode workspace
# (DEFAULT_MERCURY_HOME): that dir is SHARED Mercury state (menu option 1 / first contact bind it), and
# a project registered there mixes cross-project HANDOFF/notes state so the coordinator can hold a
# stale baton and never dispatch the new project's first baton (fresh-install field failure
# 2026-07-22). Covers both defaults: $HOME/.mercury when SOURCE_ROOT carries .mercury-install-root
# (installed launcher), $HOME/collab otherwise.
INSTALLROOT="$WORK/installroot"
mkdir -p "$INSTALLROOT"
for rel in bin templates tests packaging install.sh; do ln -s "$ROOT/$rel" "$INSTALLROOT/$rel"; done
touch "$INSTALLROOT/.mercury-install-root"
run_installed() { # like run(), but SOURCE_ROOT carries the install marker (installed-launcher context)
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$INSTALLROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    "$MERC" "$@"
}
G_REG="$WORK/projects-guard.tsv"
G_BRIEFS="$WORK/briefs-guard"

# T22a: installed context — collab=$HOME/.mercury (the install home) refused before ANY write.
: > "$G_REG"
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "MLOps" "$HOME/.mercury" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" != "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && [ "$(ls "$G_BRIEFS" 2>/dev/null | wc -l | tr -d ' ')" = "0" ] \
  && echo "$err" | grep -qi 'dedicated collab dir' \
  && ok T22a-add-refuses-install-home || no T22a-add-refuses-install-home "rc=$rc err=$err"

# T22b: non-normalized aliases of the install home (trailing slash, symlink) are refused too.
ln -s "$HOME/.mercury" "$WORK/selflink"
rc_all=0
for alias_path in "$HOME/.mercury/" "$WORK/selflink"; do
  MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "Aliased" "$alias_path" "$WORK/rA" >/dev/null 2>&1
  [ "$?" != "0" ] || rc_all=1
done
[ "$rc_all" = "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && ok T22b-add-refuses-install-home-aliases || no T22b-add-refuses-install-home-aliases "rc_all=$rc_all reg=$(cat "$G_REG" 2>/dev/null)"

# T22c: non-installed context (no marker) — the default self workspace is $HOME/collab; refused there.
SOURCE_LIKE_ROOT="$WORK/source-like-root"
mkdir -p "$SOURCE_LIKE_ROOT"
env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$SOURCE_LIKE_ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
  MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
  MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" \
  "$MERC" add-project "Collabish" "$HOME/collab" "$WORK/rA" >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && ok T22c-add-refuses-default-collab-home || no T22c-add-refuses-default-collab-home "rc=$rc reg=$(cat "$G_REG" 2>/dev/null)"

# T22d: a DEDICATED dir is still accepted in the installed context (no false positive). Fresh
# registry/briefs: this must hold regardless of what the refusal probes above did.
: > "$G_REG"; rm -rf "$G_BRIEFS"
MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "MLOps" "$HOME/.mercury-mlops" "$WORK/rA" >/dev/null 2>&1
rc=$?
[ "$rc" = "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "1" ] && [ -f "$G_BRIEFS/mlops.md" ] \
  && ok T22d-add-accepts-dedicated-dir || no T22d-add-accepts-dedicated-dir "rc=$rc reg=$(cat "$G_REG" 2>/dev/null)"

# T22f: a collab dir NESTED INSIDE the self workspace is refused too (fresh-install field failure #3,
# 2026-07-22: ~/.mercury/projects/<name> registered cleanly, planting a project workspace inside the
# self workspace's own local state and inviting coordination split-brain).
: > "$G_REG"; rm -rf "$G_BRIEFS"
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "Nested" "$HOME/.mercury/projects/nested" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" != "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && [ "$(ls "$G_BRIEFS" 2>/dev/null | wc -l | tr -d ' ')" = "0" ] \
  && echo "$err" | grep -qi 'inside the shared Mercury self workspace' \
  && ok T22f-add-refuses-nested-collab || no T22f-add-refuses-nested-collab "rc=$rc err=$err"

# T22j: the nested guard follows an existing symlink parent even when the final collab dir does not
# exist yet (add-project would create it later).
ln -sfn "$HOME/.mercury" "$WORK/selflink-nested"
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "SymlinkNested" "$WORK/selflink-nested/projects/sym" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" != "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && echo "$err" | grep -qi 'inside the shared Mercury self workspace' \
  && ok T22j-add-refuses-symlink-parent-nested-collab || no T22j-add-refuses-symlink-parent-nested-collab "rc=$rc err=$err"

# T22k: dot-dot THROUGH a non-existent intermediate must not escape normalization: the deepest existing
# parent stops below the "..", so the tail's dot segments must be squashed textually (sound: components
# that do not exist cannot be symlinks). Without this, $HOME/<nope>/../.mercury/<x> registers and
# mkdir -p would materialize it INSIDE the self workspace.
: > "$G_REG"; rm -rf "$G_BRIEFS"
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "DotDot" "$HOME/.does-not-exist/../.mercury/projects/dd" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" != "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && echo "$err" | grep -qi 'inside the shared Mercury self workspace' \
  && ok T22k-add-refuses-dotdot-nonexistent-tail || no T22k-add-refuses-dotdot-nonexistent-tail "rc=$rc err=$err"
# ...and a dot-dot tail that resolves to a SAFE sibling must still register (no false positive).
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "DotDotSafe" "$HOME/.does-not-exist/../.mercury-ddsafe" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" = "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "1" ] \
  && ok T22k-dotdot-safe-sibling-registers || no T22k-dotdot-safe-sibling-registers "rc=$rc err=$err reg=$(cat "$G_REG" 2>/dev/null)"

# T22g: the reverse containment — a collab dir that CONTAINS the self workspace (e.g. $HOME itself) —
# is refused: mercury-init would scaffold a project workspace around the shared self workspace.
: > "$G_REG"; rm -rf "$G_BRIEFS"
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "Container" "$HOME" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" != "0" ] && [ "$(grep -cv '^#' "$G_REG" 2>/dev/null | tr -d ' ')" = "0" ] \
  && echo "$err" | grep -qi 'contain the shared Mercury self workspace' \
  && ok T22g-add-refuses-containing-collab || no T22g-add-refuses-containing-collab "rc=$rc err=$err"

# T22h: registration inside a BOUND session prints the session-binding note (coordination stays in the
# session's current workspace until relaunch/selection — the split-brain that stranded a first-contact
# baton: agent wrote HANDOFF into the new collab while the coordinator watched the bound home). No
# note when there is no explicit session binding.
: > "$G_REG"; rm -rf "$G_BRIEFS"
err="$(env MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$INSTALLROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
  MERCURY_HOME="$HOME/.mercury" MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" \
  "$MERC" add-project "NoteProj" "$HOME/.mercury-note" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
# Semantic contract (not full-prose pins): the note must lead with CONTINUITY (work continues in this
# session, anchored to the repo), state the coordination rule with the bound home, and must NOT read
# as a restart/relaunch instruction — the exact over-correction that regressed first-contact UX.
[ "$rc" = "0" ] \
  && echo "$err" | grep -qi 'continue.*this session' \
  && echo "$err" | grep -q "$WORK/rA" \
  && echo "$err" | grep -qi 'coordination files' \
  && echo "$err" | grep -q "$HOME/.mercury" \
  && ! echo "$err" | grep -qiE 'restart|relaunch' \
  && ok T22h-add-notes-session-binding || no T22h-add-notes-session-binding "rc=$rc err=$err"
: > "$G_REG"; rm -rf "$G_BRIEFS"
err="$(MERCURY_PROJECTS_FILE="$G_REG" MERCURY_PROJECT_BRIEF_DIR="$G_BRIEFS" run_installed add-project "NoNote" "$HOME/.mercury-nonote" "$WORK/rA" 2>&1 >/dev/null)"
rc=$?
[ "$rc" = "0" ] && ! echo "$err" | grep -qi 'coordination files' \
  && ok T22h-no-note-without-binding || no T22h-no-note-without-binding "rc=$rc err=$err"

# T22l: the shipped first-contact docs pin the continuity contract semantically: STARTUP keeps the
# "no relaunch needed" continuity phrase, frames the new collab as a FUTURE-launch concern, and both
# doc template pairs stay byte-identical with their workspace copies when the source-local top-level
# docs are present. Exported/installed trees intentionally ship only the workspace templates.
DOC_STARTUP="$ROOT/templates/workspace/generic/STARTUP.md"
DOC_README="$ROOT/templates/workspace/generic/README.md"
[ -f "$ROOT/STARTUP.md" ] && DOC_STARTUP="$ROOT/STARTUP.md"
[ -f "$ROOT/README.md" ] && DOC_README="$ROOT/README.md"
grep -q 'no relaunch needed' "$DOC_STARTUP" \
  && grep -qi 'future.*launch' "$DOC_STARTUP" \
  && ok T22l-startup-continuity-wording || no T22l-startup-continuity-wording "$(grep -n 'relaunch\|future' "$DOC_STARTUP" 2>/dev/null | head -4)"
if [ -f "$ROOT/STARTUP.md" ] || [ -f "$ROOT/README.md" ]; then
  diff -q "$ROOT/STARTUP.md" "$ROOT/templates/workspace/generic/STARTUP.md" >/dev/null 2>&1 \
    && diff -q "$ROOT/README.md" "$ROOT/templates/workspace/generic/README.md" >/dev/null 2>&1 \
    && ok T22l-doc-template-pairs-identical || no T22l-doc-template-pairs-identical "STARTUP or README differs from its template copy"
else
  [ -f "$DOC_STARTUP" ] && [ -f "$DOC_README" ] \
    && ok T22l-doc-template-pairs-identical || no T22l-doc-template-pairs-identical "workspace README/STARTUP templates are missing"
fi

# T22e: doctor surfaces a PRE-EXISTING bad row (registered before the guard existed) as a WARN, and
# reports clean registries as PASS. Doctor exit code is not asserted: other generic checks may fail in
# this hermetic env; the registry check itself is advisory (WARN never fails doctor).
BAD_REG="$WORK/projects-bad.tsv"
printf '# Mercury projects: name<TAB>collab_dir<TAB>repo_dir<TAB>brief_path\n' > "$BAD_REG"
printf 'Good\t%s\t%s\t-\n' "$HOME/.mercury-good" "$WORK/rA" >> "$BAD_REG"
printf 'MLBad\t%s\t%s\t-\n' "$HOME/.mercury" "$WORK/rA" >> "$BAD_REG"
printf 'MLNested\t%s\t%s\t-\n' "$HOME/.mercury/projects/nested" "$WORK/rA" >> "$BAD_REG"
printf 'MLContainer\t%s\t%s\t-\n' "$HOME" "$WORK/rA" >> "$BAD_REG"
printf 'MLSymlinkNested\t%s\t%s\t-\n' "$WORK/selflink-nested/projects/sym" "$WORK/rA" >> "$BAD_REG"
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$INSTALLROOT" \
  MERCURY_HOME="$ROOT" MERCURY_PROJECTS_FILE="$BAD_REG" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
echo "$dout" | grep -q 'WARN registry.collab-binding' && echo "$dout" | grep -q 'MLBad' \
  && ! echo "$dout" | grep -q 'Good.*collab-binding\|collab-binding.*Good' \
  && ok T22e-doctor-warns-on-bad-row || no T22e-doctor-warns-on-bad-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
# T22i: the same doctor pass also flags the NESTED row (containment, not just equality).
echo "$dout" | grep -q 'MLNested' \
  && ok T22i-doctor-warns-on-nested-row || no T22i-doctor-warns-on-nested-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
echo "$dout" | grep -q 'MLContainer' \
  && ok T22i-doctor-warns-on-containing-row || no T22i-doctor-warns-on-containing-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
echo "$dout" | grep -q 'MLSymlinkNested' \
  && ok T22i-doctor-warns-on-symlink-nested-row || no T22i-doctor-warns-on-symlink-nested-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
GOOD_REG="$WORK/projects-good.tsv"
printf 'Good\t%s\t%s\t-\n' "$HOME/.mercury-good" "$WORK/rA" > "$GOOD_REG"
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$INSTALLROOT" \
  MERCURY_HOME="$ROOT" MERCURY_PROJECTS_FILE="$GOOD_REG" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
echo "$dout" | grep -q 'PASS registry.collab-binding' \
  && ok T22e-doctor-passes-clean-registry || no T22e-doctor-passes-clean-registry "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
echo "$dout" | grep -q '^PASS generic.verify' \
  && ok T22e-doctor-generic-verify-passes-under-bare-install-root || no T22e-doctor-generic-verify-passes-under-bare-install-root "$(echo "$dout" | grep 'generic.verify' || echo "$dout" | tail -3)"


# ---- T30 family (task 20260827-project-home-layout, slice S0: app-tree execution + whoami) ----
# The launcher, every subcommand and the live coordinator must execute from the launcher's OWN tree
# ($SOURCE_ROOT/bin), never from a copy inside the collab; a collab holding only project state (no bin/,
# codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1
rm -rf "$WORK/cA/bin" # Exercise routing against a state-only legacy workspace.
# even no STARTUP.md) must launch, an arbitrary directory must still be refused, and `mercury whoami`
# must recover the binding fail-closed. `run_app` deliberately omits the MERCURY_LIVE_BIN override that
# `run` sets, so the launcher's DEFAULT live path is under test.
run_app() {
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_LIVE_BIN \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    "$MERC" "$@"
}
# A "state-only" collab: scaffolded by the REAL mercury-init (so it carries PROTOCOL.md etc.), then its
# STARTUP.md removed — the shape a project collab takes once docs live only in the app tree.
mkdir -p "$WORK/cState" "$WORK/rG" "$WORK/cEmpty" "$WORK/rH" "$WORK/rM"
MERCURY_HOME="$WORK/cState" MERCURY_COLLAB="$WORK/cState" "$ROOT/bin/mercury-init" >/dev/null 2>&1
rm -f "$WORK/cState/STARTUP.md"; rm -rf "$WORK/cState/bin"
REG30="$WORK/projects-30.tsv"
printf 'Alpha\t%s\t%s\t-\nGamma\t%s\t%s\t-\nEmpty\t%s\t%s\t-\nMissing\t%s\t%s\t-\n' \
  "$WORK/cA" "$WORK/rA" "$WORK/cState" "$WORK/rG" "$WORK/cEmpty" "$WORK/rH" "$WORK/cMissing" "$WORK/rM" > "$REG30"
# T30a: a registered collab WITHOUT bin/ dry-runs with the live coordinator under the launcher's own tree.
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=2 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" = "0" ] && echo "$out" | grep -q "^live=$ROOT/bin/mercury-live$" \
  && echo "$out" | grep -q "^collab=$WORK/cA$" && echo "$out" | grep -q "^app=$ROOT$" \
  && ok T30a-binless-collab-runs-live-from-app-tree || no T30a-binless-collab-runs-live-from-app-tree "rc=$rc $out"
[ ! -e "$WORK/cA/bin" ] && ok T30a-collab-still-has-no-bin || no T30a-collab-still-has-no-bin "$(ls "$WORK/cA")"
# T30b: `mercury doctor` bound to that bin-less collab finds its sibling verifier and PASSes generic.verify.
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_MEMORY_BIN -u MERCURY_VERIFY_BIN -u MERCURY_SOURCE_ROOT \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$WORK/cA" MERCURY_COLLAB="$WORK/cA" \
  MERCURY_PROJECTS_FILE="$REG30" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
echo "$dout" | grep -q '^PASS generic.verify' \
  && ok T30b-doctor-binless-collab-verify-passes || no T30b-doctor-binless-collab-verify-passes "$(echo "$dout" | grep 'generic.verify' || echo "$dout" | tail -3)"
# T30b2: the verifier checks the tree it physically lives in even when MERCURY_SOURCE_ROOT names a bare
# install root (the T22 fixture shape) — doctor and verifier must agree on one notion of "own tree".
mkdir -p "$WORK/bareroot"; : > "$WORK/bareroot/.mercury-install-root"
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_MEMORY_BIN -u MERCURY_VERIFY_BIN \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$WORK/bareroot" MERCURY_HOME="$WORK/cA" MERCURY_COLLAB="$WORK/cA" \
  MERCURY_PROJECTS_FILE="$REG30" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
echo "$dout" | grep -q '^PASS generic.verify' \
  && ok T30b2-verify-checks-own-tree-not-source-root-hint || no T30b2-verify-checks-own-tree-not-source-root-hint "$(echo "$dout" | grep 'generic.verify' || echo "$dout" | tail -3)"
# T30c: whoami is fail-closed outside an agent pane and prints the binding inside one. The gate is the
# launcher-only MERCURY_AGENT marker: MERCURY_HOME alone (an Operator export, a profile, a tmux window
# that inherited the server env) must NOT count as bound. Every probe scrubs inherited pane env first.
WHO="env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_AGENT -u MERCURY_APP -u MERCURY_SELF -u MERCURY_FIRST_CONTACT -u MERCURY_IMPORT_MODE -u MERCURY_PROJECT_BRIEF -u MERCURY_PROJECT_NAME -u MERCURY_LAUNCH_ID MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT=$ROOT"
werr="$($WHO "$MERC" whoami 2>&1 >/dev/null)"; wrc=$?
[ "$wrc" = "2" ] && echo "$werr" | grep -qi 'no project bound' \
  && ok T30c-whoami-unbound-exits-2 || no T30c-whoami-unbound-exits-2 "rc=$wrc $werr"
werr="$($WHO MERCURY_HOME="$WORK/cA" MERCURY_COLLAB="$WORK/cA" "$MERC" whoami 2>&1 >/dev/null)"; wrc=$?
[ "$wrc" = "2" ] && ok T30c-whoami-home-without-agent-marker-exits-2 || no T30c-whoami-home-without-agent-marker-exits-2 "rc=$wrc $werr"
wout="$($WHO MERCURY_AGENT=claude-code MERCURY_HOME="$WORK/cA" MERCURY_COLLAB="$WORK/cA" MERCURY_APP="$ROOT" MERCURY_LAUNCH_ID=l-test \
  MERCURY_PROJECT="$WORK/rA" MERCURY_REPO="$WORK/rA" MERCURY_PROJECT_NAME=Alpha "$MERC" whoami 2>&1)"; wrc=$?
[ "$wrc" = "0" ] && echo "$wout" | grep -q '^agent=claude-code$' && echo "$wout" | grep -q "^collab=$WORK/cA$" \
  && echo "$wout" | grep -q "^repo=$WORK/rA$" && echo "$wout" | grep -q '^project_name=Alpha$' \
  && echo "$wout" | grep -q "^app=$ROOT$" && echo "$wout" | grep -q '^app_version=' \
  && echo "$wout" | grep -q "^startup=$WORK/cA/STARTUP.md$" && echo "$wout" | grep -q '^launch_id=l-test$' \
  && echo "$wout" | grep -q '^mode=project$' && echo "$wout" | grep -q '^source=launcher$' \
  && ok T30c-whoami-bound-prints-binding || no T30c-whoami-bound-prints-binding "rc=$wrc $wout"
# T30c2: whoami never derives the repo from cwd (first contact has none), reports the mode, and resolves
# docs the collab lacks from the session's app tree.
wout="$(cd "$WORK/rA" && $WHO MERCURY_AGENT=codex MERCURY_HOME="$WORK/cState" MERCURY_COLLAB="$WORK/cState" MERCURY_APP="$ROOT" \
  MERCURY_FIRST_CONTACT=1 "$MERC" whoami 2>&1)"
echo "$wout" | grep -q '^repo=$' && echo "$wout" | grep -q '^mode=first-contact$' \
  && echo "$wout" | grep -q "^startup=$ROOT/templates/workspace/generic/STARTUP.md$" \
  && echo "$wout" | grep -q "^protocol=$WORK/cState/PROTOCOL.md$" \
  && ok T30c2-whoami-no-cwd-repo-inference || no T30c2-whoami-no-cwd-repo-inference "$wout"
# T30c3: whoami takes no arguments (a stray --help must not print a binding) and refuses a relative collab.
$WHO MERCURY_AGENT=codex MERCURY_HOME="$WORK/cA" "$MERC" whoami --help >/dev/null 2>&1; [ $? = 2 ] \
  && ok T30c3-whoami-rejects-arguments || no T30c3-whoami-rejects-arguments
(cd "$WORK" && $WHO MERCURY_AGENT=codex MERCURY_HOME=cA "$MERC" whoami >/dev/null 2>&1); [ $? = 2 ] \
  && ok T30c3-whoami-refuses-relative-collab || no T30c3-whoami-refuses-relative-collab
# T30d: a state-only collab (no STARTUP.md, has PROTOCOL.md) is pointed at the app's copy; a collab WITH
# STARTUP.md keeps its own; an EMPTY directory and a MISSING directory are still refused (pre-S0 parity).
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=3 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" = "0" ] && echo "$out" | grep -q "^startup=$ROOT/templates/workspace/generic/STARTUP.md$" \
  && ok T30d-startup-falls-back-to-app-copy || no T30d-startup-falls-back-to-app-copy "rc=$rc $out"
[ ! -e "$WORK/cState/STARTUP.md" ] && ok T30d-dry-run-writes-no-startup || no T30d-dry-run-writes-no-startup "$(ls "$WORK/cState")"
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=2 run_app --dry-run 2>&1)"
echo "$out" | grep -q "^startup=$WORK/cA/STARTUP.md$" \
  && ok T30d-collab-startup-kept-when-present || no T30d-collab-startup-kept-when-present "$out"
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=4 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" != "0" ] && echo "$out" | grep -q 'not a Mercury workspace' \
  && ok T30d-empty-dir-still-refused || no T30d-empty-dir-still-refused "rc=$rc $out"
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=5 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" != "0" ] && echo "$out" | grep -q 'workspace missing' \
  && ok T30d-missing-dir-still-refused || no T30d-missing-dir-still-refused "rc=$rc $out"
[ -z "$(ls -A "$WORK/cEmpty")" ] && [ ! -e "$WORK/cMissing" ] \
  && ok T30d-refusals-write-nothing || no T30d-refusals-write-nothing "$(ls -A "$WORK/cEmpty" 2>&1; ls "$WORK/cMissing" 2>&1)"
# T30e: every routed subcommand arm executes the tool from the launcher's OWN tree. A fake app tree whose
# tools only echo proves the routing; the bound collab stays bin-less throughout.
FAKEAPP="$WORK/fakeapp"; mkdir -p "$FAKEAPP/bin"
for t in mercury-doctor mercury-verify mercury-session mercurynew mercury-plan mercury-forensics; do
  printf '#!/usr/bin/env bash\nprintf "ARM_ROUTED %s %%s\\n" "$*"\n' "$t" > "$FAKEAPP/bin/$t"; chmod +x "$FAKEAPP/bin/$t"
done
arms_ok=1; arms_out=""
for spec in "doctor|mercury-doctor" "--check|mercury-verify" "sessions|mercury-session list" "plan list|mercury-plan list" \
            "forensics status|mercury-forensics status" "new --dry-run|mercurynew --dry-run" "resume x|mercury-session restore x"; do
  cmd="${spec%%|*}"; want="${spec#*|}"
  # shellcheck disable=SC2086
  aout="$(env -u MERCURY_PROJECT -u MERCURY_REPO MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$FAKEAPP" \
    MERCURY_HOME="$WORK/cA" MERCURY_COLLAB="$WORK/cA" "$MERC" $cmd 2>&1)"
  echo "$aout" | grep -q "^ARM_ROUTED $want" || { arms_ok=0; arms_out="$arms_out [$cmd -> $(echo "$aout" | head -1)]"; }
done
[ "$arms_ok" = "1" ] && [ ! -e "$WORK/cA/bin" ] && ok T30e-subcommand-arms-route-to-app-tree || no T30e-subcommand-arms-route-to-app-tree "$arms_out"
# T30f: mercurynew resolves mercury-session as its own sibling (a copy of the script beside a stub).
SIB="$WORK/sib"; mkdir -p "$SIB"; cp "$ROOT/bin/mercurynew" "$SIB/mercurynew"
printf '#!/usr/bin/env bash\nprintf "SESSION_STUB %%s\\n" "$*"\n' > "$SIB/mercury-session"; chmod +x "$SIB/mercury-session" "$SIB/mercurynew"
nout="$(env -u MERCURY_SESSION_BIN -u MERCURY_BIN MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$WORK/cA" MERCURY_COLLAB="$WORK/cA" "$SIB/mercurynew" --dry-run 2>&1)"
echo "$nout" | grep -q '^SESSION_STUB --dry-run archive' \
  && ok T30f-mercurynew-uses-sibling-session-tool || no T30f-mercurynew-uses-sibling-session-tool "$nout"

printf '\n== %d passed, %d failed ==\n' "$pass" "$fail"
[ "$fail" = "0" ]
