#!/usr/bin/env bash
# 2026-10-30 — protocol_version: 1
# The returning-project bootstrap must not tell a standby agent to record readiness.
# STARTUP's returning-project step 2 says "In single mode only the active agent records readiness", but the
# launcher appends ONE BOOT_CONTEXT sentence to BOTH agents whenever workflow is active. If that sentence
# states the readiness duty unconditionally, the standby agent is handed an instruction that contradicts its
# own operating contract - it either records readiness it should not, or has to resolve the conflict itself.
# The sentence must therefore carry the single-mode rule. Hermetic: temp HOME, real v2 home, tmux shim,
# agent stubs; never this host's runtime.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_IDENTITY_LINE MERCURY_AGENT \
  MERCURY_APP MERCURY_LAUNCH_ID MERCURY_SESSION MERCURY_LIVE_DIR MERCURY_PROJECT_ID MERCURY_WORKFLOW \
  MERCURY_STARTUP_DOC MERCURY_PROTOCOL_DOC MERCURY_PROJECT_NAME
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
H="$WORK/home"; mkdir -p "$H/.local/bin" "$WORK/tmp" "$WORK/repo"
MERC="$ROOT/bin/mercury"; INIT="$ROOT/bin/mercury-init"
TLOG="$WORK/tmux.log"; TSK="$WORK/sendkeys.log"; TSKN="$WORK/sendkeys.nul"

# tmux shim: records calls and the exact pane payloads; respawn-pane becomes the send-keys the pane would run.
cat > "$H/.local/bin/tmux" <<'SHIM'
#!/usr/bin/env bash
printf 'TMUX %s\n' "$*" >> "${MTEST_TMUX_LOG:-/dev/null}"
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
case "${1:-}" in
  has-session) exit 1 ;;
  new-session) echo '%0' ;;
  split-window) echo '%1' ;;
  send-keys) if [ "${4:-}" = -l ]; then printf '%s\n' "$5" >> "${MTEST_SK:-/dev/null}"; printf '%s\0' "$5" >> "${MTEST_SK_NUL:-/dev/null}"; fi ;;
  show-environment) exit 1 ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$H/.local/bin/tmux"

# jaiharness stub: the launcher never runs the CLI itself except `host stop` for the project's own jai home.
mkdir -p "$WORK/stubs"; JH_STUB="$WORK/stubs/jaiharness"
printf '#!/usr/bin/env bash\nexit 0\n' > "$JH_STUB"; chmod +x "$JH_STUB"

run() { env -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID -u TMUX \
  HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$H/.local/bin:$PATH" \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
  MERCURY_INIT_BIN="$INIT" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" \
  MERCURY_CLAUDE_BIN=/bin/true MERCURY_JAIHARNESS_BIN="$JH_STUB" \
  MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 \
  MTEST_TMUX_LOG="$TLOG" MTEST_SK="$TSK" MTEST_SK_NUL="$TSKN" "$@"; }
# Team commands act on the selected project binding: MERCURY_HOME is the home ROOT, MERCURY_COLLAB the project.
runp() { env -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID -u TMUX \
  HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$H/.local/bin:$PATH" \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
  MERCURY_HOME="$H/.mercury" MERCURY_COLLAB="$COLLAB" MERCURY_PROJECT_ID=alpha \
  MERCURY_CLAUDE_BIN=/bin/true MERCURY_JAIHARNESS_BIN="$JH_STUB" \
  MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 \
  MTEST_TMUX_LOG="$TLOG" MTEST_SK="$TSK" MTEST_SK_NUL="$TSKN" "$@"; }

# The pane command is `cd <dir> && env <words...>`; evaluate the words exactly as the pane shell would.
argv_of() { local cmd="$1"; cmd="${cmd#*&& env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
pane_argv() { argv_of "$(sed -n "${1}p" "$TSK")"; }
last_word_after() { awk -v f="$1" 'hit{v=$0; hit=0} $0==f{hit=1} END{print v}'; }

env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" MERCURY_SOURCE_ROOT="$ROOT" "$INIT" --layout v2 >/dev/null 2>&1
run "$MERC" add-project Alpha "$WORK/repo" >/dev/null 2>&1
COLLAB="$H/.mercury/projects/alpha"
[ -f "$COLLAB/project.md" ] || { echo "FAIL setup: no project record"; exit 1; }

# Single mode with claude-code active: jaiharness is the standby agent that must not be told to record readiness.
rev="$(runp "$MERC" team status 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin)["revision"])' 2>/dev/null)"
runp "$MERC" team mode claude-code --expect-revision "${rev:-0}" --operator-request 'Test: single mode with claude-code active.' >/dev/null 2>&1
mode="$(runp "$MERC" team status 2>/dev/null | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["work_mode"],d["active_agent"])' 2>/dev/null)"
[ "$mode" = "single claude-code" ] && ok "setup-single-mode-active-claude-code" || no "setup-single-mode-active-claude-code" "got=[$mode]"

: > "$TLOG"; : > "$TSK"; : > "$TSKN"
run "$MERC" --select 3 >"$WORK/launch.out" 2>&1; rc=$?
[ "$rc" -eq 0 ] && ok "returning-launch-completes" || no "returning-launch-completes" "rc=$rc $(tail -5 "$WORK/launch.out")"

# Claude receives the startup prompt as its positional argument; --append-system-prompt carries only the
# identity line. jaiharness has no instruction flag, so its prompt waits in the project's live dir.
claude_prompt="$(pane_argv 1 | tail -1)"
jh_file="$(ls "$COLLAB"/state/live/launch-prompt.jaiharness 2>/dev/null | head -1)"
jh_prompt="$(cat "$jh_file" 2>/dev/null)"

[ -n "$claude_prompt" ] && ok "claude-prompt-captured" || no "claude-prompt-captured" "empty"
[ -n "$jh_prompt" ] && ok "jaiharness-prompt-captured" || no "jaiharness-prompt-captured" "missing $jh_file"

# The bootstrap sentence must still be present in both prompts (the fix narrows it, it does not remove it).
for pair in "claude:$claude_prompt" "jaiharness:$jh_prompt"; do
  who="${pair%%:*}"; text="${pair#*:}"
  case "$text" in
    *"Mercury-generated bootstrap"*) ok "bootstrap-present-$who" ;;
    *) no "bootstrap-present-$who" "no bootstrap sentence" ;;
  esac
  case "$text" in
    *"record readiness with mercury workflow ready"*) ok "readiness-instruction-present-$who" ;;
    *) no "readiness-instruction-present-$who" "readiness instruction missing" ;;
  esac
  # The load-bearing assertion: the readiness duty is qualified by the single-mode rule.
  case "$text" in
    *"in single mode only the active agent records readiness"*) ok "single-mode-qualifier-$who" ;;
    *) no "single-mode-qualifier-$who" "readiness duty stated without the single-mode rule" ;;
  esac
  # The unqualified duty must be gone: "Both agents must ... record readiness" with no mode qualifier.
  case "$text" in
    *"Both agents must load project context and current roles, then record readiness with mercury workflow ready (use --lead"*)
      no "no-unqualified-readiness-duty-$who" "old unqualified wording still present" ;;
    *) ok "no-unqualified-readiness-duty-$who" ;;
  esac
done

# The --lead guidance for a documented standing assignment must survive the rewording.
case "$claude_prompt" in
  *"--lead AGENT only for a documented standing assignment when team status is unassigned"*) ok "lead-guidance-preserved" ;;
  *) no "lead-guidance-preserved" "standing-lead guidance lost" ;;
esac

printf 'bootstrap-readiness: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
