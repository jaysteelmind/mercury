#!/usr/bin/env bash
# 2026-09-22 — protocol_version: 1: multiple projects may share a repository.
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-18T21:09:00-05:00 — protocol_version: 1: operational v2 coverage
# 2026-09-18 — protocol_version: 1: v2 first-contact coverage; legacy launch assertions become refusals
# 2026-09-18T20:26:51-05:00 — protocol_version: 1: new-project admission and retained recovery coverage
# 2026-09-18T19:13:35-05:00 — protocol_version: 1: canonical binding assertions retain brief prompt coverage.
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-09T19:03:27-05:00 — protocol_version: 1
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
# 2026-09-22 — protocol_version: 1: copied-home smoke must not depend on installed agent CLIs.
export MERCURY_CLAUDE_BIN="${MERCURY_CLAUDE_BIN:-$TRUE_EXEC}" MERCURY_JAIHARNESS_BIN="${MERCURY_JAIHARNESS_BIN:-$TRUE_EXEC}"
pass=0 fail=0 skipn=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
skip() { printf 'SKIP %s\n  %s\n' "$1" "${2:-}"; skipn=$((skipn+1)); }

# Run the launcher as a clean generic install: drop any inherited MERCURY_* binding + local profile, use the real initializer.
# Per-test vars are passed as a `VAR=val run ...` prefix; they flow through env into the launcher.
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/tmp"
# Hermetic runtime (S1): the launcher inspects the legacy per-user /tmp runtime and the collab's own
# state/live; a private TMPDIR/USER keeps every probe away from this host's live session.
# The full binding is scrubbed, not just the four path vars: an agent pane also exports
# MERCURY_PROJECT_ID/SESSION/IDENTITY_LINE/LIVE_DIR/WORKFLOW, and a leaked PROJECT_ID makes the launcher
# refuse a fixture record as a relabel ("bound to project_id mercury"), which broke the build gate while
# Mercury was live.
BINDING_SCRUB=(-u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_PROJECT_ID
  -u MERCURY_SESSION -u MERCURY_IDENTITY_LINE -u MERCURY_LIVE_DIR -u MERCURY_WORKFLOW
  -u MERCURY_STARTUP_DOC -u MERCURY_PROTOCOL_DOC -u MERCURY_LAUNCH_NAME)
run() {
  env "${BINDING_SCRUB[@]}" \
    TMPDIR="$WORK/tmp" USER=mercury-test \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
    "$MERC" "$@"
}

# Copied launcher shims retain their real sibling-library dependencies.
ln -s "$ROOT/bin/mercury-install-state.sh" "$WORK/mercury-install-state.sh"
ln -s "$ROOT/bin/mercury-workspace.sh" "$WORK/mercury-workspace.sh"
ln -s "$ROOT/bin/mercury-resolve.sh" "$WORK/mercury-resolve.sh"   # S3a: the shared resolver is a sibling library of the launcher copies
REG="$WORK/projects.tsv"
BRIEFS="$WORK/briefs"
# Hermetic HOME: the launcher's shared $HOME/.mercury default must never depend on this machine's real home
# state — first-contact dry-runs used to fail on hosts without a scaffolded default workspace and
# silently pass on hosts with one. Scaffold BOTH candidates with a minimal STARTUP.md so prereq
# checks resolve deterministically whichever default applies. (T18 overrides HOME again with a
# real-init-scaffolded home to prove the app-source invariant.)
export HOME="$WORK/home"
mkdir -p "$WORK/rA" "$WORK/rB" "$WORK/rZ"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$HOME" "$ROOT/bin/mercury-init" --layout v2 >/dev/null
CA="$HOME/.mercury/projects/alpha"; CB="$HOME/.mercury/projects/beta"
snap_records() { (cd "$HOME/.mercury/projects" && find . -type f -exec cksum {} \; | LC_ALL=C sort) | cksum; }

# T1: empty registry -> first-contact, not pwd-default, no row written.
: > "$REG"
out="$(MERCURY_PROJECTS_FILE="$REG" run --dry-run 2>/dev/null)"
grep -q '^first_contact=1$' <<<"$out" && ! grep -q 'project=<pwd-default>' <<<"$out" \
  && ok T1-empty-registry-first-contact || no T1-empty-registry-first-contact "$out"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T1-no-row-written || no T1-no-row-written "$(cat "$REG")"

# T2: no registry file at all -> first-contact.
out="$(MERCURY_PROJECTS_FILE="$REG.none" run --dry-run 2>/dev/null)"
grep -q '^first_contact=1$' <<<"$out" && ok T2-no-registry-first-contact || no T2-no-registry-first-contact "$out"

# T15: empty registry -> the menu STILL renders (option 0 + first-run guidance banner) on stderr, and dry-run
# resolves to first-contact via the empty-registry default (0) WITHOUT blocking on input, writing no row.
menu="$(MERCURY_PROJECTS_FILE="$REG" run --dry-run 2>&1 >/dev/null)"
out="$(MERCURY_PROJECTS_FILE="$REG" run --dry-run 2>/dev/null)"
grep -q '0. Register a new project' <<<"$menu" \
  && grep -q '2. Mercury' <<<"$menu" \
  && grep -q 'no projects are registered yet' <<<"$menu" \
  && grep -q 'mercury add-project' <<<"$menu" \
  && grep -q '^first_contact=1$' <<<"$out" \
  && ok T15-empty-registry-shows-menu-and-banner || no T15-empty-registry-shows-menu-and-banner "$menu || $out"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T15-no-row-written || no T15-no-row-written "$(cat "$REG")"

# T16: no registry file at all -> same menu + guidance banner (first-run legibility on a truly fresh install).
menu="$(MERCURY_PROJECTS_FILE="$REG.none" run --dry-run 2>&1 >/dev/null)"
grep -q '0. Register a new project' <<<"$menu" && grep -q '2. Mercury' <<<"$menu" \
  && grep -q 'no projects are registered yet' <<<"$menu" \
  && ok T16-no-registry-shows-menu-and-banner || no T16-no-registry-shows-menu-and-banner "$menu"

# T17: empty registry + an explicit out-of-range selection (no registered project exists yet, so 3 is the
# first invalid number — 2 is always the static Mercury option) refuses without launching.
MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 run --dry-run >/dev/null 2>&1
rc=$?
[ "$rc" != "0" ] && ok T17-empty-registry-select-3-out-of-range || no T17-empty-registry-select-3-out-of-range "rc=$rc"

# T18: selection 2 is the STATIC "Mercury" option (self mode) — valid even with an EMPTY registry. It binds
# the launch to the Mercury collab workspace and reports self-mode identity in dry-run. Hermetic: HOME is
# redirected so the default workspace resolution lands in a synthesized dir regardless of this machine's real
# home state (the old collab path is also populated to catch accidental fallback). Workspaces use the REAL
# mercury-init — as first contact / add-project would — so the test also proves the self-mode APP-SOURCE
# invariant: the directory self mode binds as the project carries the editable Mercury application
# (bin/mercury, templates/, tests/), not just collaboration state.
SELF_HOME="$WORK/homeSelf"
mkdir -p "$SELF_HOME"
# 2026-09-18 — protocol_version: 1: real pre-v2 initializer for retained legacy fixtures.
. "$ROOT/tests/fixtures/older-initializers/legacy-app.sh"
LEGACY_APP="$WORK/legacy-fixture-app"
mercury_test_legacy_app "$ROOT" "$LEGACY_APP" || exit 2
LEGACY_INIT="$LEGACY_APP/bin/mercury-init"
MERCURY_HOME="$SELF_HOME/collab" MERCURY_COLLAB="$SELF_HOME/collab" "$LEGACY_INIT" >/dev/null 2>&1
MERCURY_HOME="$SELF_HOME/.mercury" MERCURY_COLLAB="$SELF_HOME/.mercury" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
out="$(HOME="$SELF_HOME" MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 run --dry-run 2>/dev/null)"
self_dir="$(printf '%s\n' "$out" | sed -n 's/^claude_dir=//p')"
grep -q '^project=Mercury$' <<<"$out" \
  && grep -q '^first_contact=0$' <<<"$out" \
  && grep -q '^mercury_self=1$' <<<"$out" \
  && grep -q '^project_name=Mercury$' <<<"$out" \
  && grep -q '^session=mercury-mercury$' <<<"$out" \
  && grep -q "^claude_dir=$self_dir$" <<<"$out" \
  && grep -q "^jaiharness_dir=$self_dir$" <<<"$out" \
  && ok T18-select-2-mercury-self-mode || no T18-select-2-mercury-self-mode "$out"
[ -n "$self_dir" ] && [ -x "$self_dir/bin/mercury" ] && [ -d "$self_dir/templates" ] && [ -d "$self_dir/tests" ] \
  && [ -x "$self_dir/install.sh" ] \
  && ok T18-self-repo-carries-app-source || no T18-self-repo-carries-app-source "self_dir=$self_dir $(ls "$self_dir" 2>/dev/null | tr '\n' ' ')"
[ "$(grep -cv '^#' "$REG" 2>/dev/null | tr -d ' ')" = "0" ] && ok T18-no-row-written || no T18-no-row-written "$(cat "$REG")"

# T5: registration publishes a record; duplicate id refuses without touching any record.
run add-project Alpha "$WORK/rA" >/dev/null 2>&1
[ -f "$CA/project.md" ] && [ ! -e "$CA/bin" ] && ok T5-add-writes-record-and-state || no T5-add-writes-record-and-state
before="$(snap_records)"
run add-project Alpha "$WORK/rZ" >/dev/null 2>&1; rc=$?
[ "$rc" -ne 0 ] && [ "$(snap_records)" = "$before" ] && ok T5-dup-name-refuses-clean || no T5-dup-name-refuses-clean "rc=$rc"
# T10: collab allocation stays independent when another name binds the same repository.
run add-project Beta "$WORK/rA" >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ -f "$CB/project.md" ] && [ "$CA" != "$CB" ] && ok T10-same-repo-accepted || no T10-same-repo-accepted "rc=$rc"
before="$(snap_records)"
# T19: reserved display-name slugs still cannot steal the self record.
rc_all=0
for reserved in Mercury MERCURY 'mercury!'; do
 run add-project "$reserved" "$WORK/rZ" >/dev/null 2>&1; [ "$?" -ne 0 ] || rc_all=1
done
[ "$rc_all" -eq 0 ] && [ "$(snap_records)" = "$before" ] && ok T19-reserved-name-mercury-refused || no T19-reserved-name-mercury-refused
run project set beta repo "$WORK/rB" >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && ok T10b-repository-change || no T10b-repository-change "rc=$rc"

# T3: menu lists "0. Register a new project", the static "2. Mercury", then registered projects from 3.
menu="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 run --dry-run 2>&1 >/dev/null)"
grep -q '0. Register a new project' <<<"$menu" && grep -q '2. Mercury' <<<"$menu" \
  && grep -q '3. Alpha' <<<"$menu" && grep -q '4. Beta' <<<"$menu" \
  && ok T3-menu-has-zero-mercury-and-projects || no T3-menu-has-zero-mercury-and-projects "$menu"

# T4: selection 0 -> first-contact, registry unchanged.
before="$(cat "$REG")"
out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=0 run --dry-run 2>/dev/null)"
grep -q '^first_contact=1$' <<<"$out" && [ "$(cat "$REG")" = "$before" ] && ok T4-select-0-first-contact || no T4-select-0-first-contact "$out"

# T6: selecting a project (first registered = menu number 3) sets project name + brief path in dry-run output.
out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 run --dry-run 2>/dev/null)"
grep -q '^project_name=Alpha$' <<<"$out" && grep -q "^project_brief=$CA/project.md$" <<<"$out" && grep -q '^first_contact=0$' <<<"$out" \
  && ok T6-select-sets-project-brief || no T6-select-sets-project-brief "$out"

# T9: canonical source still routes `update` after the menu merge (regression guard).
STUB="$WORK/stub-update"; printf '#!/usr/bin/env bash\necho UPDATE_ROUTED "$@"\n' > "$STUB"; chmod +x "$STUB"
out="$(MERCURY_UPDATE_BIN="$STUB" run update --dry-run 2>&1)"
grep -q '^UPDATE_ROUTED --dry-run$' <<<"$out" && ok T9-update-routes || no T9-update-routes "$out"
run --help >/dev/null 2>&1 && ok T9b-help-ok || no T9b-help-ok "help failed"

# T11: legacy 3-column registry row still loads (backward compatibility; no brief).
LEG="$WORK/legacy.tsv"; printf '# h\nGamma\t%s\t%s\n' "$CA" "$WORK/rA" > "$LEG"
out="$(MERCURY_PROJECTS_FILE="$LEG" MERCURY_PROJECT_SELECT=3 run --dry-run 2>/dev/null)"
grep -q '^project_name=Alpha$' <<<"$out" && ! grep -q '^project_name=Gamma$' <<<"$out" && ok T11-legacy-3col-never-selects || no T11-legacy-3col-never-selects "$out"

# T-explicit (S1): an inherited MERCURY_PROJECT no longer selects a launch — the menu renders with a notice
# and the dry-run takes the menu default; `--select` / MERCURY_PROJECT_SELECT are the explicit selectors.
out="$(env -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_REPO MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT="$WORK/rA" "$MERC" --dry-run 2>"$WORK/texp.err")"
grep -q '^first_contact=0$' <<<"$out" && ! grep -q '^project=<pwd-default>$' <<<"$out" && grep -q 'Mercury projects:' "$WORK/texp.err" && grep -qi 'ignored' "$WORK/texp.err" && ok T-explicit-inherited-binding-shows-menu || no T-explicit-inherited-binding-shows-menu "$out $(grep -i 'ignored' "$WORK/texp.err" | head -1)"

# T12: a valid display name that starts with # must not be written as an unselectable comment row.
HASH_HOME="$WORK/hash-home"; mkdir -p "$HASH_HOME" "$WORK/rHash"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$HASH_HOME" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
HOME="$HASH_HOME" run add-project '#1 App' "$WORK/rHash" >/dev/null 2>&1
out="$(HOME="$HASH_HOME" MERCURY_PROJECT_SELECT=3 run --dry-run 2>/dev/null)"
grep -q '^project_name=#1 App$' <<<"$out" && grep -q '^first_contact=0$' <<<"$out" \
  && ok T12-hash-prefixed-name-selectable || no T12-hash-prefixed-name-selectable "$out"

# T13: CRLF-edited registries should parse without carrying carriage returns into paths.
CRLF_REG="$WORK/crlf-projects.tsv"
printf 'CRLF\t%s\t%s\t%s\r\n' "$CA" "$WORK/rA" "$CA/project.md" > "$CRLF_REG"
out="$(MERCURY_PROJECTS_FILE="$CRLF_REG" MERCURY_PROJECT_SELECT=3 MERCURY_LIVE_BIN="$TRUE" MERCURY_CLAUDE_BIN="$TRUE" MERCURY_JAIHARNESS_BIN="$TRUE" run --dry-run 2>/dev/null)"
case "$out" in
  *$'\r'*) no T13-crlf-registry-cannot-override-record "$out" ;;
  *) grep -q "^project_brief=$CA/project.md$" <<<"$out" && ok T13-crlf-registry-cannot-override-record || no T13-crlf-registry-cannot-override-record "$out" ;;
esac

# T14: the real selected-project launch must pass the selected project context into both agent processes,
# and the prompt must name the selected repo, not the launcher's source root.
# Private tmux socket and scrubbed nested-session variables isolate this check from the host.
if command -v tmux >/dev/null 2>&1; then
  T14_TMUX="$(command -v tmux)"; T14_SOCK="$WORK/t14.sock"
  mkdir -p "$HOME/.local/bin"
  printf '#!/usr/bin/env bash\nexec %q -S %q -f /dev/null "$@"\n' "$T14_TMUX" "$T14_SOCK" > "$HOME/.local/bin/tmux"
  chmod +x "$HOME/.local/bin/tmux"
  SESSION="mercury-first-contact-test-$$"
  PROBE="$WORK/agent-env.txt"
  AGENT_STUB="$WORK/agent-probe"
  {
    printf '#!/usr/bin/env bash\n'
    printf 'case " $* " in *" debug prompt-input "*) exit 2;; esac\n'   # the launcher renders jaiharness instructions through this verb
    printf 'env | sort >> %q\n' "$PROBE"
    printf 'printf "ARGS=%%s\\n" "$*" >> %q\n' "$PROBE"
  } > "$AGENT_STUB"
  chmod +x "$AGENT_STUB"
  "$T14_TMUX" -S "$T14_SOCK" kill-session -t "=$SESSION" >/dev/null 2>&1 || true
  # S1: the session name is an explicit argument (an inherited MERCURY_SESSION never selects); the legacy
  # runtime gate looks at the per-user /tmp runtime, so TMPDIR/USER are private; the launcher's bounded
  # wait for the coordinator's claim is shortened (the stub coordinator never claims).
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_SESSION -u TMUX -u TMUX_PANE \
    TMPDIR="$WORK/tmp" USER=mercury-test MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=1 \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 MERCURY_ATTACH=0 \
    MERCURY_CLAUDE_BIN="$AGENT_STUB" MERCURY_JAIHARNESS_BIN="$AGENT_STUB" MERCURY_LIVE_BIN="$TRUE_EXEC" \
    "$MERC" --session "$SESSION" > "$WORK/t14-launch.log" 2>&1
  sleep 1
  "$T14_TMUX" -S "$T14_SOCK" kill-session -t "=$SESSION" >/dev/null 2>&1 || true
  if grep -q "^MERCURY_REPO=$WORK/rA$" "$PROBE" 2>/dev/null \
    && grep -q "^MERCURY_PROJECT_NAME=Alpha$" "$PROBE" 2>/dev/null \
    && ! grep -Eq "^MERCURY_PROJECT=|^MERCURY_PROJECT_BRIEF=" "$PROBE" 2>/dev/null \
    && grep -q "^MERCURY_HOME=$HOME/.mercury$" "$PROBE" 2>/dev/null \
    && grep -q "repo ($WORK/rA)" "$PROBE" 2>/dev/null; then
    ok T14-selected-launch-context
  else
    no T14-selected-launch-context "$(cat "$PROBE" 2>/dev/null || printf 'no probe output') | launcher: $(tail -n 3 "$WORK/t14-launch.log" 2>/dev/null | tr '\n' ' ')"
  fi
  "$T14_TMUX" -S "$T14_SOCK" kill-server >/dev/null 2>&1 || true
  rm -f "$HOME/.local/bin/tmux"
else
  no T14-selected-launch-context "tmux unavailable"
fi

# T14b: deterministic proof (no real tmux, no pane-shell timing) that the generated agent command carries the
# selected project context (env + prompt repo). Overrides tmux as a shell function in a copy of the launcher so
# we can inspect the exact startup command string. Complements the real-tmux INJECT regression,
# which proves long prompts reach agents without racing interactive shell startup.
SK="$WORK/sendkeys.txt"; : > "$SK"
MCOPY="$WORK/mercury-fnshim"
# The wrapper has PATH setup on line 1, the complete %q-quoted payload on line 2,
# and the interactive-shell fallback on line 3. Inspect the payload without executing it.
awk 'NR==3{print; print "tmux(){ case \"$1\" in has-session) return 1;; new-session|split-window) echo \"%1\";; respawn-pane) printf \"%s\\n\" \"$5\" | sed -n 2p >> \"$MERCURY_TEST_SK\";; *) return 0;; esac; }"; next} {print}' "$MERC" > "$MCOPY"
env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
  MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 MERCURY_ATTACH=0 \
  MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_JAIHARNESS_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
  TMPDIR="$WORK/tmp" USER=mercury-test MERCURY_TEST_SK="$SK" bash "$MCOPY" --session t14b >/dev/null 2>&1
# Both agent pane commands (line 1 = claude, line 2 = jaiharness) must carry the selected project context.
# The jaiharness CLI takes no prompt argument; its launch prompt waits in the collab's live dir.
launch_payload() { sed -n "${1}p" "$2" | sed 's/\\//g'; [ "$1" != 2 ] || cat "$3/state/live/launch-prompt.jaiharness" 2>/dev/null; }
t14b_ok=1
for ln in 1 2; do
  cmd="$(sed -n "${ln}p" "$SK")"; cmd_unesc="$(launch_payload "$ln" "$SK" "$CA")"
  printf '%s' "$cmd" | grep -q "MERCURY_REPO=$WORK/rA" \
    && printf '%s' "$cmd" | grep -q "MERCURY_PROJECT_NAME=Alpha" \
    && ! printf '%s' "$cmd" | grep -Eq "MERCURY_PROJECT=|MERCURY_PROJECT_BRIEF=" \
    && printf '%s' "$cmd_unesc" | grep -Fq "$CA/project.md" \
    && printf '%s' "$cmd" | grep -q "MERCURY_HOME=$HOME/.mercury" \
    && printf '%s' "$cmd_unesc" | grep -q "repo ($WORK/rA)" || t14b_ok=0
done
if [ "$t14b_ok" = "1" ]; then
  ok T14b-commands-carry-project-context-both-agents
else
  no T14b-commands-carry-project-context-both-agents "$(cat "$SK")"
fi

# T14c: same deterministic proof for SELF MODE (selection 2): BOTH generated agent commands (claude + jaiharness)
# must export the Mercury workspace as the project, carry MERCURY_SELF=1, and state the Operator's
# modify/learn-Mercury intent in the prompt. Reuses the T14b function-shim launcher copy and the T18
# hermetic HOME.
SKS="$WORK/sendkeys-self.txt"; : > "$SKS"
env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  HOME="$SELF_HOME" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
  MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=2 MERCURY_ATTACH=0 \
  MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_JAIHARNESS_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
  TMPDIR="$WORK/tmp" USER=mercury-test MERCURY_TEST_SK="$SKS" bash "$MCOPY" >/dev/null 2>&1
t14c_ok=1
for ln in 1 2; do
  cmd_unesc="$(launch_payload "$ln" "$SKS" "$SELF_HOME/.mercury/projects/mercury")"
  self_collab="$(printf '%s' "$cmd_unesc" | sed -n 's/.*MERCURY_HOME=\([^ ]*\).*/\1/p')"
  printf '%s' "$cmd_unesc" | grep -q "MERCURY_PROJECT_NAME=Mercury" \
    && printf '%s' "$cmd_unesc" | grep -q "MERCURY_SELF=1" \
    && [ -n "$self_collab" ] \
    && printf '%s' "$cmd_unesc" | grep -q "MERCURY_REPO=$self_collab" \
    && printf '%s' "$cmd_unesc" | grep -q "modify or learn about Mercury" || t14c_ok=0
done
if [ "$t14c_ok" = "1" ]; then
  ok T14c-self-mode-command-context-both-agents
else
  no T14c-self-mode-command-context-both-agents "$(cat "$SKS")"
fi

# T20 family: the live-pane split must be portable across tmux versions. tmux 3.4 ships an upstream typo
# that breaks the deprecated -p percentage flag (its handler reads -l instead of -p and errors
# "size missing"), so explicit percentage overrides must use -l N% (tmux >= 3.0) and keep -p only as a
# pre-3.0 fallback. The default uses eight lines. A failed launch must not leave a half-built session (the next run would
# attach to a broken layout with no agents). Each probe overrides tmux as a shell function in a fresh
# launcher copy (T14b technique) so the tmux behavior under test is deterministic.
shim_copy() { awk -v shim="$2" 'NR==3{print; print shim; next} {print}' "$MERC" > "$1"; }
t20_run() { # t20_run VAR=val... file -> launcher copy under the standard selected-project env
  env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
    TMPDIR="$WORK/tmp" USER=mercury-test \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" \
    MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 MERCURY_ATTACH=0 \
    MERCURY_CLAUDE_BIN="$TRUE_EXEC" MERCURY_JAIHARNESS_BIN="$TRUE_EXEC" MERCURY_LIVE_BIN="$TRUE_EXEC" \
    "$@"
}

# T20a: the default vertical split uses eight lines, not a percentage.
SPLITS="$WORK/splits-t20a.txt"; : > "$SPLITS"
M20A="$WORK/mercury-t20a"
shim_copy "$M20A" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) shift; echo "$*" >> "$MERCURY_TEST_SPLITS"; echo "%1";; *) return 0;; esac; }'
if t20_run MERCURY_TEST_SPLITS="$SPLITS" bash "$M20A" --session t20a >/dev/null 2>&1 \
  && grep -q -- "-v -l 8 " "$SPLITS" && ! grep -q -- " -p " "$SPLITS"; then
  ok T20a-live-split-uses-eight-lines
else
  no T20a-live-split-uses-eight-lines "$(cat "$SPLITS" 2>/dev/null)"
fi

# Explicit percentages retain the portable -l N% route.
: > "$SPLITS"
if t20_run MERCURY_LIVE_PERCENT=40 MERCURY_TEST_SPLITS="$SPLITS" bash "$M20A" --session t20a-percent >/dev/null 2>&1 \
  && grep -q -- "-v -l 40% " "$SPLITS" && ! grep -q -- " -p " "$SPLITS"; then
  ok T20a-explicit-percent-override
else
  no T20a-explicit-percent-override "$(cat "$SPLITS" 2>/dev/null)"
fi

# T20b: tmux-3.4 regression guard — a tmux whose split-window rejects -p with "size missing" (the 3.4
# behavior) must still yield a successful launch.
M20B="$WORK/mercury-t20b"
shim_copy "$M20B" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) case " $* " in *" -p "*) echo "size missing" >&2; return 1;; esac; echo "%1";; *) return 0;; esac; }'
if t20_run bash "$M20B" --session t20b >/dev/null 2>&1; then
  ok T20b-launch-succeeds-on-tmux34-broken-p
else
  no T20b-launch-succeeds-on-tmux34-broken-p "launcher exited nonzero under a tmux that rejects -p"
fi

# T20c: pre-3.0 fallback — a tmux whose split-window rejects -l N% (percentages landed in 3.0) must fall
# back to -p and still launch.
SPLITS_C="$WORK/splits-t20c.txt"; : > "$SPLITS_C"
M20C="$WORK/mercury-t20c"
shim_copy "$M20C" 'tmux(){ case "$1" in has-session) return 1;; new-session) echo "%0";; split-window) case " $* " in *" -l "*"%"*) echo "size invalid" >&2; return 1;; esac; shift; echo "$*" >> "$MERCURY_TEST_SPLITS"; echo "%1";; *) return 0;; esac; }'
if t20_run MERCURY_LIVE_PERCENT=32 MERCURY_TEST_SPLITS="$SPLITS_C" bash "$M20C" --session t20c >/dev/null 2>&1 \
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
if t20_run MERCURY_TEST_KILLS="$KILLS" bash "$M20D" --session t20d >/dev/null 2>&1; then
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
  out="$(HOME="$SELF_HOME" MERCURY_PROJECTS_FILE="$WORK/t21-none.tsv" run_oldbash --dry-run 2>"$T21ERR")"; rc=$?
  if [ "$rc" = "0" ] && grep -q '^first_contact=1$' <<<"$out" \
    && grep -q '0. Register a new project' "$T21ERR" && grep -q '2. Mercury' "$T21ERR" \
    && ! grep -q 'unbound variable' "$T21ERR"; then
    ok T21a-oldbash-empty-registry-menu
  else
    no T21a-oldbash-empty-registry-menu "rc=$rc err=$(cat "$T21ERR" 2>/dev/null | tail -2)"
  fi
  # T21b: registered projects still render from 3 and select normally under old bash.
  T21ERRB="$WORK/t21b.err"
  out="$(MERCURY_PROJECTS_FILE="$REG" MERCURY_PROJECT_SELECT=3 run_oldbash --dry-run 2>"$T21ERRB")"; rc=$?
  if [ "$rc" = "0" ] && grep -q '^project_name=Alpha$' <<<"$out" \
    && grep -q '3. Alpha' "$T21ERRB" && grep -q '4. Beta' "$T21ERRB" \
    && ! grep -q 'unbound variable' "$T21ERRB"; then
    ok T21b-oldbash-registered-menu-selects
  else
    no T21b-oldbash-registered-menu-selects "rc=$rc err=$(cat "$T21ERRB" 2>/dev/null | tail -2)"
  fi
  # T21c: the static self-mode selection (2) works under old bash too.
  out="$(HOME="$SELF_HOME" MERCURY_PROJECTS_FILE="$WORK/t21-none.tsv" MERCURY_PROJECT_SELECT=2 run_oldbash --dry-run 2>/dev/null)"; rc=$?
  if [ "$rc" = "0" ] && grep -q '^mercury_self=1$' <<<"$out" && grep -q '^project_name=Mercury$' <<<"$out"; then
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

# T22: an explicit collab argument is retired, including every old self/nesting alias shape.
# This replaces the old three-argument containment guards; records choose their own collab.
INSTALLROOT="$WORK/installroot"; mkdir -p "$INSTALLROOT"
for rel in bin templates tests packaging install.sh; do ln -s "$ROOT/$rel" "$INSTALLROOT/$rel"; done
touch "$INSTALLROOT/.mercury-install-root"
GH="$WORK/guard-home"; mkdir -p "$GH" "$WORK/guard-repo" "$WORK/note-repo" "$WORK/nonote-repo"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$GH" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
run_installed() { env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME HOME="$GH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$INSTALLROOT" "$MERC" "$@"; }
ln -s "$GH/.mercury" "$WORK/selflink"; before="$(HOME="$GH" snap_records)"
for spec in "a|$GH/.mercury" "b|$WORK/selflink" "c|$GH/.mercury/" "f|$GH/.mercury/projects/nested" "j|$WORK/selflink/projects/sym" "k|$GH/nope/../.mercury/projects/dd" "g|$GH"; do
 tag="${spec%%|*}"; target="${spec#*|}"
 err="$(run_installed add-project Retired "$target" "$WORK/guard-repo" 2>&1)"; rc=$?
 [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q 'two arguments' && [ "$(HOME="$GH" snap_records)" = "$before" ] && ok "T22$tag-explicit-collab-refused" || no "T22$tag-explicit-collab-refused" "rc=$rc $err"
done
# V2 repository guards carry forward the self/nesting/path-normalization safety property.
mkdir -p "$GH/.mercury/projects/mercury/nested" "$GH/exists"
for spec in "home|$GH/.mercury" "alias|$WORK/selflink" "trailing|$GH/.mercury/" "tree|$GH/.mercury/projects" "nested|$GH/.mercury/projects/mercury/nested" "symlink|$WORK/selflink/projects/mercury" "dotdot|$GH/exists/../.mercury/projects/mercury" "missing-dotdot|$GH/nope/../.mercury/projects/mercury"; do
 tag="${spec%%|*}"; target="${spec#*|}"; before="$(HOME="$GH" snap_records)"
 err="$(run_installed add-project RepoGuard "$target" 2>&1)"; rc=$?
 [ "$rc" -eq 2 ] && [ "$(HOME="$GH" snap_records)" = "$before" ] && [ ! -e "$GH/.mercury/projects/repoguard" ] && ok "T22-repo-$tag-refused" || no "T22-repo-$tag-refused" "rc=$rc $err"
done
for reserved in Mercury Bootstrap p-20260918-123456; do
 before="$(HOME="$GH" snap_records)"; err="$(run_installed add-project "$reserved" "$WORK/guard-repo" 2>&1)"; rc=$?
 [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -qi reserved && [ "$(HOME="$GH" snap_records)" = "$before" ] && ok "T22-reserved-$reserved-refused" || no "T22-reserved-$reserved-refused" "rc=$rc $err"
done
out="$(run_installed add-project MLOps "$WORK/guard-repo" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$GH/.mercury/projects/mlops/project.md" ] && [ ! -e "$GH/.mercury/projects/mlops/bin" ] && ok T22d-add-allocates-dedicated-state-collab || no T22d-add-allocates-dedicated-state-collab "$out"
mkdir -p "$GH/exists" "$WORK/g-safe"
out="$(run_installed add-project DotDotSafe "$GH/exists/../../g-safe" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$GH/.mercury/projects/dotdotsafe/project.md" ] && ok T22k-dotdot-safe-repo-registers || no T22k-dotdot-safe-repo-registers "$out"
# Registration from another bound collab preserves continuity here, while an unbound command has no note.
err="$(env -u MERCURY_PROJECT -u MERCURY_REPO HOME="$GH" MERCURY_HOME="$GH/.mercury" MERCURY_COLLAB="$GH/.mercury/projects/mercury" MERCURY_DISABLE_LOCAL_PROFILE=1 "$MERC" add-project NoteProj "$WORK/note-repo" 2>&1 >/dev/null)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$err" | grep -qi 'continue.*this session' && printf '%s' "$err" | grep -q "$WORK/note-repo" && printf '%s' "$err" | grep -qi 'coordination files' && ! printf '%s' "$err" | grep -qiE 'restart|relaunch' && ok T22h-add-notes-session-binding || no T22h-add-notes-session-binding "$err"
err="$(run_installed add-project NoNote "$WORK/nonote-repo" 2>&1 >/dev/null)"; rc=$?
[ "$rc" -eq 0 ] && ! printf '%s' "$err" | grep -qi 'coordination files' && ok T22h-no-note-without-binding || no T22h-no-note-without-binding "$err"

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
ln -s "$HOME/.mercury" "$WORK/selflink-nested"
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
grep -q 'WARN registry.collab-binding' <<<"$dout" && grep -q 'MLBad' <<<"$dout" \
  && ! grep -q 'Good.*collab-binding\|collab-binding.*Good' <<<"$dout" \
  && ok T22e-doctor-warns-on-bad-row || no T22e-doctor-warns-on-bad-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
# T22i: the same doctor pass also flags the NESTED row (containment, not just equality).
grep -q 'MLNested' <<<"$dout" \
  && ok T22i-doctor-warns-on-nested-row || no T22i-doctor-warns-on-nested-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
grep -q 'MLContainer' <<<"$dout" \
  && ok T22i-doctor-warns-on-containing-row || no T22i-doctor-warns-on-containing-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
grep -q 'MLSymlinkNested' <<<"$dout" \
  && ok T22i-doctor-warns-on-symlink-nested-row || no T22i-doctor-warns-on-symlink-nested-row "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
GOOD_REG="$WORK/projects-good.tsv"
printf 'Good\t%s\t%s\t-\n' "$HOME/.mercury-good" "$WORK/rA" > "$GOOD_REG"
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$INSTALLROOT" \
  MERCURY_HOME="$ROOT" MERCURY_PROJECTS_FILE="$GOOD_REG" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
grep -q 'PASS registry.collab-binding' <<<"$dout" \
  && ok T22e-doctor-passes-clean-registry || no T22e-doctor-passes-clean-registry "$(echo "$dout" | grep -i 'registry' || echo "$dout" | tail -3)"
grep -q '^PASS generic.verify' <<<"$dout" \
  && ok T22e-doctor-generic-verify-passes-under-bare-install-root || no T22e-doctor-generic-verify-passes-under-bare-install-root "$(echo "$dout" | grep 'generic.verify' || echo "$dout" | tail -3)"


# ---- T30 family (task 20260827-project-home-layout, slice S0: app-tree execution + whoami) ----
# The launcher, every subcommand and the live coordinator must execute from the launcher's OWN tree
# ($SOURCE_ROOT/bin), never from a copy inside the collab; a collab holding only project state (no bin/,
# 2026-09-09T19:03:27-05:00 — protocol_version: 1
export HOME="$WORK/home30"; mkdir -p "$HOME" "$WORK/rG" "$WORK/cEmpty" "$WORK/rH" "$WORK/rM"
env -u MERCURY_HOME -u MERCURY_COLLAB "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
run add-project Alpha "$WORK/rA" >/dev/null 2>&1
run add-project Gamma "$WORK/rG" >/dev/null 2>&1
run add-project --provisional pending >/dev/null 2>&1
CA="$HOME/.mercury/projects/alpha"; CS="$HOME/.mercury/projects/gamma"; CP="$HOME/.mercury/projects/pending"
printf 'custom startup\n' > "$CA/STARTUP.md"
run_app() { env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_COLLAB -u MERCURY_HOME -u MERCURY_LIVE_BIN MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" "$MERC" "$@"; }
REG30="$WORK/projects-30.tsv"
printf 'Empty\t%s\t%s\t-\nMissing\t%s\t%s\t-\n' "$WORK/cEmpty" "$WORK/rH" "$WORK/cMissing" "$WORK/rM" > "$REG30"
# T30a: a registered collab WITHOUT bin/ dry-runs with the live coordinator under the launcher's own tree.
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=3 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" = "0" ] && grep -q "^live=$ROOT/bin/mercury-live$" <<<"$out" \
  && grep -q "^collab=$CA$" <<<"$out" && grep -q "^app=$ROOT$" <<<"$out" \
  && ok T30a-binless-collab-runs-live-from-app-tree || no T30a-binless-collab-runs-live-from-app-tree "rc=$rc $out"
[ ! -e "$CA/bin" ] && ok T30a-collab-still-has-no-bin || no T30a-collab-still-has-no-bin "$(ls "$CA")"
# T30b: `mercury doctor` bound to that bin-less collab finds its sibling verifier and PASSes generic.verify.
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_MEMORY_BIN -u MERCURY_VERIFY_BIN -u MERCURY_SOURCE_ROOT \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CA" \
  MERCURY_PROJECTS_FILE="$REG30" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
grep -q '^PASS generic.verify' <<<"$dout" \
  && ok T30b-doctor-binless-collab-verify-passes || no T30b-doctor-binless-collab-verify-passes "$(echo "$dout" | grep 'generic.verify' || echo "$dout" | tail -3)"
# T30b2: the verifier checks the tree it physically lives in even when MERCURY_SOURCE_ROOT names a bare
# install root (the T22 fixture shape) — doctor and verifier must agree on one notion of "own tree".
mkdir -p "$WORK/bareroot"; : > "$WORK/bareroot/.mercury-install-root"
dout="$(env -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_MEMORY_BIN -u MERCURY_VERIFY_BIN \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$WORK/bareroot" MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CA" \
  MERCURY_PROJECTS_FILE="$REG30" "$ROOT/bin/mercury-doctor" --profile generic 2>&1)"
grep -q '^PASS generic.verify' <<<"$dout" \
  && ok T30b2-verify-checks-own-tree-not-source-root-hint || no T30b2-verify-checks-own-tree-not-source-root-hint "$(echo "$dout" | grep 'generic.verify' || echo "$dout" | tail -3)"
# T30c: whoami is fail-closed outside an agent pane and prints the binding inside one. The gate is the
# launcher-only MERCURY_AGENT marker: MERCURY_HOME alone (an Operator export, a profile, a tmux window
# that inherited the server env) must NOT count as bound. Every probe scrubs inherited pane env first.
# 2026-09-18 — protocol_version: 1: preserve source paths with spaces in shipped smoke.
WHO=(env "${BINDING_SCRUB[@]}" -u MERCURY_AGENT -u MERCURY_APP -u MERCURY_SELF -u MERCURY_FIRST_CONTACT -u MERCURY_IMPORT_MODE -u MERCURY_PROJECT_BRIEF -u MERCURY_PROJECT_NAME -u MERCURY_LAUNCH_ID MERCURY_DISABLE_LOCAL_PROFILE=1 "MERCURY_SOURCE_ROOT=$ROOT")
werr="$("${WHO[@]}" "$MERC" whoami 2>&1 >/dev/null)"; wrc=$?
[ "$wrc" = "2" ] && grep -qi 'no project bound' <<<"$werr" \
  && ok T30c-whoami-unbound-exits-2 || no T30c-whoami-unbound-exits-2 "rc=$wrc $werr"
werr="$("${WHO[@]}" MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CA" "$MERC" whoami 2>&1 >/dev/null)"; wrc=$?
[ "$wrc" = "2" ] && ok T30c-whoami-home-without-agent-marker-exits-2 || no T30c-whoami-home-without-agent-marker-exits-2 "rc=$wrc $werr"
wout="$("${WHO[@]}" MERCURY_AGENT=claude-code MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CA" MERCURY_APP="$ROOT" MERCURY_LAUNCH_ID=l-test \
  MERCURY_PROJECT="$WORK/rA" MERCURY_REPO="$WORK/rA" MERCURY_PROJECT_NAME=Alpha "$MERC" whoami 2>&1)"; wrc=$?
[ "$wrc" = "0" ] && grep -q '^agent=claude-code$' <<<"$wout" && grep -q "^collab=$CA$" <<<"$wout" \
  && grep -q "^repo=$WORK/rA$" <<<"$wout" && grep -q '^project_name=Alpha$' <<<"$wout" \
  && grep -q "^app=$ROOT$" <<<"$wout" && grep -q '^app_version=' <<<"$wout" \
  && grep -q "^startup=$CA/STARTUP.md$" <<<"$wout" && grep -q '^launch_id=l-test$' <<<"$wout" \
  && grep -q '^mode=project$' <<<"$wout" && grep -q '^source=launcher$' <<<"$wout" \
  && ok T30c-whoami-bound-prints-binding || no T30c-whoami-bound-prints-binding "rc=$wrc $wout"
# Use here-strings in assertions: grep -q can close an echo pipe early under pipefail.
# T30c2: whoami never derives the repo from cwd (first contact has none), reports the mode, and resolves
# docs the collab lacks from the session's app tree.
wout="$(cd "$WORK/rA" && "${WHO[@]}" MERCURY_AGENT=jaiharness MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CP" MERCURY_PROJECT_ID=pending MERCURY_APP="$ROOT" \
  MERCURY_FIRST_CONTACT=1 "$MERC" whoami 2>&1)"
grep -q '^repo=$' <<<"$wout" && grep -q '^mode=first-contact$' <<<"$wout" \
  && grep -q "^startup=$ROOT/templates/workspace/generic/STARTUP.md$" <<<"$wout" \
  && grep -q "^protocol=$ROOT/templates/workspace/generic/PROTOCOL.md$" <<<"$wout" \
  && ok T30c2-whoami-no-cwd-repo-inference || no T30c2-whoami-no-cwd-repo-inference "$wout"
# T30c3: whoami takes no arguments (a stray --help must not print a binding) and refuses a relative collab.
"${WHO[@]}" MERCURY_AGENT=jaiharness MERCURY_HOME="$CA" "$MERC" whoami --help >/dev/null 2>&1; [ $? = 2 ] \
  && ok T30c3-whoami-rejects-arguments || no T30c3-whoami-rejects-arguments
(cd "$WORK" && "${WHO[@]}" MERCURY_AGENT=jaiharness MERCURY_HOME=cA "$MERC" whoami >/dev/null 2>&1); [ $? = 2 ] \
  && ok T30c3-whoami-refuses-relative-collab || no T30c3-whoami-refuses-relative-collab
# T30d: a state-only collab (no STARTUP.md, has PROTOCOL.md) is pointed at the app's copy; a collab WITH
# STARTUP.md keeps its own; an EMPTY directory and a MISSING directory are still refused (pre-S0 parity).
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=4 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" = "0" ] && grep -q "^startup=$ROOT/templates/workspace/generic/STARTUP.md$" <<<"$out" \
  && ok T30d-startup-falls-back-to-app-copy || no T30d-startup-falls-back-to-app-copy "rc=$rc $out"
[ ! -e "$CS/STARTUP.md" ] && ok T30d-dry-run-writes-no-startup || no T30d-dry-run-writes-no-startup "$(ls "$CS")"
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=3 run_app --dry-run 2>&1)"
grep -q "^startup=$CA/STARTUP.md$" <<<"$out" \
  && ok T30d-collab-startup-kept-when-present || no T30d-collab-startup-kept-when-present "$out"
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=5 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" != "0" ] && grep -q 'not selectable\|out of range' <<<"$out" \
  && ok T30d-empty-dir-still-refused || no T30d-empty-dir-still-refused "rc=$rc $out"
out="$(MERCURY_PROJECTS_FILE="$REG30" MERCURY_PROJECT_SELECT=6 run_app --dry-run 2>&1)"; rc=$?
[ "$rc" != "0" ] && grep -q 'not selectable\|out of range' <<<"$out" \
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
    MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CA" "$MERC" $cmd 2>&1)"
  grep -q "^ARM_ROUTED $want" <<<"$aout" || { arms_ok=0; arms_out="$arms_out [$cmd -> $(echo "$aout" | head -1)]"; }
done
[ "$arms_ok" = "1" ] && [ ! -e "$CA/bin" ] && ok T30e-subcommand-arms-route-to-app-tree || no T30e-subcommand-arms-route-to-app-tree "$arms_out"
# T30f: mercurynew uses its sibling launcher; archive/reset is retired, session tool not required.
SIB="$WORK/sib"; mkdir -p "$SIB"; cp "$ROOT/bin/mercurynew" "$ROOT/bin/mercury-resolve.sh" "$SIB/"
printf '#!/usr/bin/env bash\nprintf "LAUNCH_STUB %%s\\n" "$*"\n' > "$SIB/mercury"; chmod +x "$SIB/mercury" "$SIB/mercurynew"
NEW_HOME="$WORK/new-home"; mkdir -p "$NEW_HOME"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$NEW_HOME" MERCURY_SOURCE_ROOT="$ROOT" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
nout="$(env -u MERCURY_SESSION_BIN -u MERCURY_BIN HOME="$NEW_HOME" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$HOME/.mercury" MERCURY_COLLAB="$CA" "$SIB/mercurynew" 2>&1)"
grep -q '^LAUNCH_STUB --select 0' <<<"$nout" \
  && ok T30f-mercurynew-uses-sibling-launcher || no T30f-mercurynew-uses-sibling-launcher "$nout"

printf '\n== %d passed, %d failed ==\n' "$pass" "$fail"
[ "$fail" = "0" ]
