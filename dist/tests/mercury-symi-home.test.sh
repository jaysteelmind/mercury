#!/usr/bin/env bash
# 2026-10-30 — protocol_version: 1
# 2026-11-15 — protocol_version: 1: symi home (SYMI_HOME, base ~/.symi-jai); the pane also gets the equal JAI_HOME.
# The symi pane gets a per-project jai home (<collab>/state/symi-home). jai serves every TUI of one home
# from ONE long-lived host, and model shell tools inherit that HOST's environment, not the pane's: a host started by
# another launch (or by a test) would run every `mercury` command under a stale binding (wrong agent, app, launch).
# A Mercury-owned home per project, whose host this launch stops while holding the project's runtime claim, makes the
# host start from this pane with this launch's binding. The Operator's model settings are linked in from the base
# home ($SYMI_HOME, else $JAI_HOME, else ~/.symi-jai); a project-local settings file is never replaced. Hermetic: temp HOME,
# real v2 home, tmux shim, stub symi that logs `host stop` with the SYMI_HOME and JAI_HOME it saw.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_SOURCE_ROOT MERCURY_LIVE_DIR MERCURY_SESSION MERCURY_LAUNCH_ID MERCURY_IDENTITY_LINE MERCURY_PROJECTS_FILE MERCURY_PROJECT_ID MERCURY_FIRST_CONTACT MERCURY_IMPORT_MODE MERCURY_AGENT MERCURY_APP MERCURY_NEW_PROJECT MERCURY_PROJECT_LABEL MERCURY_SELF JAI_HOME SYMI_HOME
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
case "$TEST_SHELL" in */*) TEST_SHELL="$(cd "$(dirname "$TEST_SHELL")" && pwd)/$(basename "$TEST_SHELL")" ;; esac
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
MERC="$ROOT/bin/mercury"; INIT="$ROOT/bin/mercury-init"
H="$WORK/home"; mkdir -p "$H" "$WORK/tmp" "$WORK/rA" "$WORK/rB"
HR="$H/.mercury"; P="$HR/projects"
SHIM="$WORK/shim"; mkdir -p "$SHIM"
cat > "$SHIM/tmux" <<'SHIM'
#!/usr/bin/env bash
# Pane options, bindings and saved-original options are recorded whole (their target and value are the evidence);
# every other call by its verb, so the recorded lines stay single-line even though pane commands carry newlines.
STOCK_UP='if-shell -F "#{||:#{alternate_on},#{pane_in_mode},#{mouse_any_flag}}" { send-keys -M } { copy-mode -e }'
case "${1:-}" in
  set-option|bind-key|unbind-key|show-option|show-options) printf '%s\n' "$*" >> "${MTEST_TMUX_CALLS:-/dev/null}" ;;
  *) printf '%s\n' "${1:-}" >> "${MTEST_TMUX_CALLS:-/dev/null}" ;;
esac
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
PROBE="${MTEST_TMUX_CALLS:-/dev/null}.probe"
case "${1:-}" in
  has-session) exit 1 ;;
  new-session) echo '%0' ;;
  split-window) echo '%1' ;;
  send-keys) if [ "${4:-}" = -l ]; then printf '%s\n' "$5" >> "${MTEST_SK:-/dev/null}"; fi ;;
  show-environment) exit 1 ;;
  # What this server has bound now: MTEST_ROOT_UP defaults to tmux's stock text, MTEST_ROOT_DOWN to unbound.
  list-keys)
    if [ "${3:-}" = mercury-wheel-probe ]; then
      v="$(cat "$PROBE" 2>/dev/null || true)"
      [ -n "$v" ] && printf 'bind-key -T mercury-wheel-probe F1 %s\n' "$v"
    else
      case "${4:-}" in
        WheelUpPane)   v="${MTEST_ROOT_UP-$STOCK_UP}"; [ -n "$v" ] && printf 'bind-key -T root WheelUpPane %s\n' "$v" ;;
        WheelDownPane) v="${MTEST_ROOT_DOWN-}";        [ -n "$v" ] && printf 'bind-key -T root WheelDownPane %s\n' "$v" ;;
      esac
    fi ;;
  # The launcher renders a known legacy command into this throwaway table so it compares text the way this server does.
  bind-key)
    if [ "${3:-}" = mercury-wheel-probe ]; then shift 4; printf '%s' "$*" > "$PROBE"; fi ;;
  unbind-key) if [ "${3:-}" = mercury-wheel-probe ]; then : > "$PROBE"; fi ;;
  # Saved originals are session options; unset prints nothing and exits 1, as tmux does with -q.
  show-option|show-options)
    case "$*" in
      *mercury-wheel-orig-WheelUpPane*)   if [ -n "${MTEST_OPT_UP-}" ];   then printf '%s\n' "$MTEST_OPT_UP";   else exit 1; fi ;;
      *mercury-wheel-orig-WheelDownPane*) if [ -n "${MTEST_OPT_DOWN-}" ]; then printf '%s\n' "$MTEST_OPT_DOWN"; else exit 1; fi ;;
    esac ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$SHIM/tmux"
JAI="$WORK/symi"
cat > "$JAI" <<'JAI'
#!/usr/bin/env bash
printf 'symi %s SYMI_HOME=%s JAI_HOME=%s\n' "$*" "${SYMI_HOME:-}" "${JAI_HOME:-}" >> "${MTEST_TMUX_CALLS:-/dev/null}"
[ "${1:-} ${2:-}" = 'host stop' ] && exit "${MTEST_JAI_STOP_RC:-0}"
exit 0
JAI
chmod +x "$JAI"
base() {
  env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_SOURCE_ROOT -u MERCURY_PROJECTS_FILE -u TMUX -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID \
    HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$SHIM:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
    MERCURY_CLAUDE_BIN=/bin/true MERCURY_SYMI_BIN="$JAI" MERCURY_LIVE_BIN=/bin/true MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 \
    MERCURY_PROJECTS_FILE="$WORK/no-registry.tsv" "$@"; }
LENV=()
launch() { # TAG launcher-args... (extra env in LENV) -> rc; evidence in $WORK/TAG.{calls,sk,out}
  local tag="$1"; shift
  : > "$WORK/$tag.calls"; : > "$WORK/$tag.sk"
  base env MTEST_TMUX_CALLS="$WORK/$tag.calls" MTEST_SK="$WORK/$tag.sk" ${LENV[@]+"${LENV[@]}"} "$TEST_SHELL" "$MERC" "$@" > "$WORK/$tag.out" 2>&1
}
argv_of() { local cmd="$1"; cmd="${cmd#*&& env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
pane_argv() { argv_of "$(sed -n "${2}p" "$WORK/$1.sk")"; }   # TAG N (1 = claude, 2 = symi)
pane_env() { pane_argv "$1" "$2" | awk -v k="$3=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
mkrecord() { # DIR ID NAME REPO
  mkdir -p "$1"; printf 'protocol_version: 1\nrecord: project\nproject_id: %s\nproject_name: %s\nstate: ready\nrepo_dir: %s\ncreated: 2026-10-01T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-10-01T00:00:00Z\n\n# Project Brief: %s\n' "$2" "$3" "$4" "$3" > "$1/project.md"; }
mode_of() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }

base "$TEST_SHELL" "$INIT" "$HR" --layout v2 > "$WORK/init.out" 2>&1 || { echo "FATAL: cannot create the v2 fixture: $(tail -n 2 "$WORK/init.out")"; exit 1; }
mkrecord "$P/alpha" alpha Alpha "$WORK/rA"
mkrecord "$P/beta" beta Beta "$WORK/rB"
mkdir -p "$H/.symi-jai"; printf 'agent-default-model:\n  model: base\n' > "$H/.symi-jai/settings.yaml"
JH="$P/alpha/state/symi-home"

# ---- J1: the symi pane runs with the project's own jai home; claude's pane does not get one ----
launch j1 --select 3; rc=$?
[ "$rc" -eq 0 ] && [ "$(pane_env j1 2 SYMI_HOME)" = "$JH" ] && [ "$(pane_env j1 2 JAI_HOME)" = "$JH" ] && [ -z "$(pane_env j1 1 SYMI_HOME)" ] && [ -z "$(pane_env j1 1 JAI_HOME)" ] \
  && ok J1-symi-pane-uses-project-symi-home || no J1-symi-pane-uses-project-symi-home "rc=$rc symi=[$(pane_env j1 2 SYMI_HOME)] jai=[$(pane_env j1 2 JAI_HOME)] $(tail -n 2 "$WORK/j1.out" | tr '\n' ' ' | cut -c1-200)"
[ -d "$JH" ] && [ "$(mode_of "$JH")" = 700 ] && ok J1-home-is-private || no J1-home-is-private "mode=$(mode_of "$JH" 2>/dev/null)"
[ -L "$JH/settings.yaml" ] && [ "$(readlink "$JH/settings.yaml")" = "$H/.symi-jai/settings.yaml" ] \
  && ok J1-settings-linked-from-base-home || no J1-settings-linked-from-base-home "$(ls -la "$JH" 2>&1 | tr '\n' ' ' | cut -c1-200)"

# ---- J2: a fresh home has no recorded host, so the launcher never runs the CLI; a recorded host is stopped (with
# the project home, never the shared one) before the session exists ----
! grep -q '^symi' "$WORK/j1.calls" && ok J2-fresh-home-runs-no-cli || no J2-fresh-home-runs-no-cli "$(grep symi "$WORK/j1.calls" | tr '\n' ' ')"
printf '{"protocol":1}' > "$JH/.host.json"
launch j2 --select 3; rc=$?
stop_line="$(grep -n "^symi host stop SYMI_HOME=$JH JAI_HOME=$JH\$" "$WORK/j2.calls" | head -n 1 | cut -d: -f1)"
ns_line="$(grep -n '^new-session' "$WORK/j2.calls" | head -n 1 | cut -d: -f1)"
[ "$rc" -eq 0 ] && [ -n "$stop_line" ] && [ -n "$ns_line" ] && [ "$stop_line" -lt "$ns_line" ] \
  && ok J2-project-host-stopped-before-session || no J2-project-host-stopped-before-session "rc=$rc stop=$stop_line ns=$ns_line $(grep symi "$WORK/j2.calls" | tr '\n' ' ' | cut -c1-200)"
[ "$(grep -c '^symi' "$WORK/j2.calls")" = 1 ] && ok J2-only-host-stop-is-run || no J2-only-host-stop-is-run "$(grep symi "$WORK/j2.calls" | tr '\n' ' ')"
rm -f "$JH/.host.json"

# ---- J3: a home jai has not adopted yet is adopted by this launch; an adopted one is not re-adopted ----
pane_argv j1 2 | grep -qx -- --adopt-home && [ "$(pane_argv j1 2 | tail -n 2 | head -n 1)" = --cwd ] && ok J3-new-home-adopted || no J3-new-home-adopted "$(pane_argv j1 2 | tail -n 4 | tr '\n' ' ')"
printf '{"protocol":1}' > "$JH/.host-adoption.json"
launch j3 --select 3; rc=$?
[ "$rc" -eq 0 ] && ! pane_argv j3 2 | grep -qx -- --adopt-home && [ "$(pane_env j3 2 SYMI_HOME)" = "$JH" ] \
  && ok J3-adopted-home-not-readopted || no J3-adopted-home-not-readopted "rc=$rc $(pane_argv j3 2 | tail -n 4 | tr '\n' ' ')"

# ---- J4: the Operator's SYMI_HOME (else JAI_HOME) is the base for settings, never the pane's home ----
mkdir -p "$WORK/opjai"; printf 'agent-default-model:\n  model: op\n' > "$WORK/opjai/settings.yaml"
JHB="$P/beta/state/symi-home"
LENV=("SYMI_HOME=$WORK/opjai"); launch j4 --select 4; rc=$?; LENV=()
[ "$rc" -eq 0 ] && [ "$(pane_env j4 2 SYMI_HOME)" = "$JHB" ] && [ "$(pane_env j4 2 JAI_HOME)" = "$JHB" ] && [ "$(readlink "$JHB/settings.yaml")" = "$WORK/opjai/settings.yaml" ] \
  && ok J4-operator-symi-home-is-settings-base || no J4-operator-symi-home-is-settings-base "rc=$rc symi=[$(pane_env j4 2 SYMI_HOME)] link=[$(readlink "$JHB/settings.yaml" 2>/dev/null)]"
mkdir -p "$WORK/opjai2"; printf 'agent-default-model:\n  model: op2\n' > "$WORK/opjai2/settings.yaml"; rm -rf "$JHB"
LENV=("JAI_HOME=$WORK/opjai2"); launch j4b --select 4; rc=$?; LENV=()
[ "$rc" -eq 0 ] && [ "$(pane_env j4b 2 SYMI_HOME)" = "$JHB" ] && [ "$(readlink "$JHB/settings.yaml")" = "$WORK/opjai2/settings.yaml" ] \
  && ok J4-operator-jai-home-is-fallback-settings-base || no J4-operator-jai-home-is-fallback-settings-base "rc=$rc symi=[$(pane_env j4b 2 SYMI_HOME)] link=[$(readlink "$JHB/settings.yaml" 2>/dev/null)]"

# ---- J5: a project-local settings file (edited inside the project) is kept, not replaced by the link ----
rm -f "$JH/settings.yaml"; printf 'local: yes\n' > "$JH/settings.yaml"
launch j5 --select 3; rc=$?
[ "$rc" -eq 0 ] && [ ! -L "$JH/settings.yaml" ] && [ "$(cat "$JH/settings.yaml")" = 'local: yes' ] \
  && ok J5-local-settings-preserved || no J5-local-settings-preserved "rc=$rc $(ls -la "$JH/settings.yaml" 2>&1)"

# ---- J6: no base settings -> no dangling link, launch proceeds ----
rm -rf "$H/.symi-jai" "$JHB"
launch j6 --select 4; rc=$?
[ "$rc" -eq 0 ] && [ -d "$JHB" ] && [ ! -e "$JHB/settings.yaml" ] && [ ! -L "$JHB/settings.yaml" ] \
  && ok J6-missing-base-settings-not-linked || no J6-missing-base-settings-not-linked "rc=$rc $(ls -la "$JHB" 2>&1 | tr '\n' ' ' | cut -c1-200)"

# ---- J7: a host that cannot be stopped refuses the launch before any tmux session exists ----
printf '{"protocol":1}' > "$JH/.host.json"
LENV=(MTEST_JAI_STOP_RC=3); launch j7 --select 3; rc=$?; LENV=()
[ "$rc" -ne 0 ] && ! grep -q '^new-session' "$WORK/j7.calls" && grep -qi 'symi host' "$WORK/j7.out" \
  && ok J7-unstoppable-host-refuses-before-session || no J7-unstoppable-host-refuses-before-session "rc=$rc $(tail -n 2 "$WORK/j7.out" | tr '\n' ' ' | cut -c1-200)"
[ ! -e "$P/alpha/state/live/session" ] && ok J7-refusal-leaves-no-session-reservation || no J7-refusal-leaves-no-session-reservation "$(cat "$P/alpha/state/live/session" 2>&1)"
LENV=(); launch j7b --select 3; rc=$?
[ "$rc" -eq 0 ] && ok J7-runtime-claim-released-after-refusal || no J7-runtime-claim-released-after-refusal "rc=$rc $(tail -n 2 "$WORK/j7b.out" | tr '\n' ' ' | cut -c1-200)"

# ---- J8: a dry run neither creates the home nor stops a host ----
rm -rf "$JH"; : > "$WORK/j8.calls"
base env MTEST_TMUX_CALLS="$WORK/j8.calls" "$TEST_SHELL" "$MERC" --select 3 --dry-run > "$WORK/j8.out" 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ ! -e "$JH" ] && ! grep -q '^symi' "$WORK/j8.calls" \
  && ok J8-dry-run-touches-nothing || no J8-dry-run-touches-nothing "rc=$rc home=$([ -e "$JH" ] && echo present || echo absent) $(grep symi "$WORK/j8.calls" | tr '\n' ' ')"

# ---- J9: the symi pane can be selected with the mouse under tmux ----
# The symi CLI is a full-screen TUI that asks the terminal for mouse reporting (?1000h), so tmux forwards every
# drag to the pane. `--no-mouse` alone does NOT make the pane selectable: tmux 3.6's root MouseDrag1Pane tests
# #{alternate_on} as well, so a TUI still on the alternate screen keeps receiving the drag and tmux never enters
# copy mode. The launcher pairs the flag with a pane-scoped `alternate-screen off`, which keeps the drag inside
# tmux and puts the transcript into tmux history. A generic symi pane must carry both; --cwd stays last so the
# project binding is unchanged.
launch j9 --select 3; rc=$?
j9=ok
pane_argv j9 2 | grep -qx -- --no-mouse || j9=no-mouse-flag
[ "$(pane_argv j9 2 | tail -n 2 | head -n 1)" = --cwd ] || j9=cwd-not-last
[ "$(grep -c '^set-option -p -t %[0-9]* alternate-screen off$' "$WORK/j9.calls")" = 1 ] || j9=pane-option
[ "$rc" -eq 0 ] && [ "$j9" = ok ] && ok J9-symi-pane-selectable \
  || no J9-symi-pane-selectable "rc=$rc [$j9] argv=$(pane_argv j9 2 | tr '\n' ' ' | cut -c1-160) setopt=$(grep 'alternate-screen' "$WORK/j9.calls" | tr '\n' ' ' | cut -c1-80)"

# ---- J10: a trusted wrapper keeps its own CLI contract: Mercury adds no switches and no pane options ----
LENV=(MERCURY_PROFILE=trusted MERCURY_TRUSTED_CLAUDE_BIN=/bin/true MERCURY_TRUSTED_SYMI_BIN="$JAI")
launch j10 --select 3; rc=$?; LENV=()
[ "$rc" -eq 0 ] && ! pane_argv j10 2 | grep -qx -- --no-mouse && ! grep -q 'alternate-screen' "$WORK/j10.calls" && ! grep -q '^bind-key\|@mercury-wheel' "$WORK/j10.calls" \
  && ok J10-trusted-wrapper-flags-untouched || no J10-trusted-wrapper-flags-untouched "rc=$rc $(pane_argv j10 2 | tr '\n' ' ' | cut -c1-160)"

# ---- J11: MERCURY_SYMI_PANE_FLAGS opts out (an explicitly empty value passes no switches and no pane option) ----
LENV=(MERCURY_SYMI_PANE_FLAGS=); launch j11 --select 3; rc=$?; LENV=()
[ "$rc" -eq 0 ] && ! pane_argv j11 2 | grep -qx -- --no-mouse && ! grep -q 'alternate-screen' "$WORK/j11.calls" && ! grep -q '^bind-key\|@mercury-wheel' "$WORK/j11.calls" \
  && ok J11-pane-flags-override || no J11-pane-flags-override "rc=$rc $(pane_argv j11 2 | tr '\n' ' ' | cut -c1-160)"

# ---- J12: the wheel scrolls the transcript of a --no-mouse pane ----
# --no-mouse hands wheel translation to the terminal, and the alternate screen off leaves the pane with NO tmux
# scrollback (the TUI repaints in place), so tmux's stock copy-mode wheel scrolls nothing. The launcher marks THIS
# pane and routes its wheel to the scroll keys the CLI documents, keeping tmux's own conditional for every other
# pane. Without this the Operator can select but cannot scroll (reported 2026-11-16).
launch j12 --select 3; rc=$?
j12=ok
grep -q '^set-option -p -t %[0-9]* @mercury-wheel 1$' "$WORK/j12.calls" || j12=no-pane-marker
grep -qF 'bind-key -n WheelUpPane if-shell -F #{==:#{@mercury-wheel},1} send-keys -t = Up' "$WORK/j12.calls" || j12=no-up-binding
grep -F 'bind-key -n WheelUpPane' "$WORK/j12.calls" | grep -qF 'send-keys -t = Up' || j12=up-not-a-key
grep -F 'bind-key -n WheelUpPane' "$WORK/j12.calls" | grep -qF 'alternate_on' || j12=fallback-dropped
grep -F 'bind-key -n WheelDownPane' "$WORK/j12.calls" | grep -qF 'send-keys -t = Down' || j12=no-down-binding
grep -F 'bind-key -n WheelDownPane' "$WORK/j12.calls" | grep -qF 'send-keys -M -t=' || j12=no-down-fallback
[ "$rc" -eq 0 ] && [ "$j12" = ok ] && ok J12-wheel-scrolls-a-no-mouse-pane \
  || no J12-wheel-scrolls-a-no-mouse-pane "rc=$rc [$j12] $(grep -F 'bind-key' "$WORK/j12.calls" | tr '\n' ' ' | cut -c1-200)"

# ---- J13: an Operator's own wheel binding is carried over verbatim, never replaced ----
# This fixture keeps tmux's own tokens (alternate_on + mouse_any_flag) and changes only the else branch, which is
# exactly the case a stock-vs-custom heuristic gets wrong: the customisation ("scroll-up 3") must survive inside
# the fallback so every unmarked pane behaves as the Operator configured.
CUSTOM_UP='if-shell -F "#{||:#{alternate_on},#{pane_in_mode},#{mouse_any_flag}}" "send-keys -M" "copy-mode -e ; send-keys -X -N 3 scroll-up"'
LENV=(MTEST_ROOT_UP="$CUSTOM_UP"); launch j13 --select 3; rc=$?; LENV=()
j13=ok
grep -F 'bind-key -n WheelUpPane' "$WORK/j13.calls" | grep -qF 'send-keys -t = Up' || j13=no-translation
grep -F 'bind-key -n WheelUpPane' "$WORK/j13.calls" | grep -qF 'scroll-up' || j13=customisation-dropped
[ "$rc" -eq 0 ] && [ "$j13" = ok ] && ok J13-custom-wheel-binding-carried-over \
  || no J13-custom-wheel-binding-carried-over "rc=$rc [$j13] $(grep -F 'bind-key' "$WORK/j13.calls" | tr '\n' ' ' | cut -c1-260)"

# ---- J14: no launcher mouse binding may lack a fallback ----
# The v5.6.2 regression was a single binding without an else branch, which silently took over tmux's implicit
# forwarding for keys it never meant to own. The invariant is broader than any one key, so whatever key grows a
# wrapper next, a fallback-less binding fails here.
launch j14 --select 3; rc=$?
j14=ok
for spec in Up Down; do
  line="$(grep -F "bind-key -n Wheel${spec}Pane" "$WORK/j14.calls" | head -1)"
  [ -n "$line" ] || { j14="missing-wheel-${spec}"; continue; }
  case "$line" in *'#{==:#{@mercury-wheel},1}'*) ;; *) j14="no-gate-${spec}" ;; esac
  tail_text="${line#*send-keys -t = $spec}"
  [ "$tail_text" != "$line" ] || j14="no-then-${spec}"
  [ -n "${tail_text// /}" ] || j14="no-fallback-${spec}"
done
[ "$rc" -eq 0 ] && [ "$j14" = ok ] && ok J14-every-mouse-binding-has-a-fallback \
  || no J14-every-mouse-binding-has-a-fallback "rc=$rc [$j14] $(grep -F 'bind-key' "$WORK/j14.calls" | tr '\n' ' ' | cut -c1-300)"

# ---- J15: repair the one known broken text; leave every legacy wheel-up wrapper untouched ----
# A server wrapped before saved originals existed has no @mercury-wheel-orig option, so "unset" can never be read as
# "nothing was bound": wheel-up is left silently (it already has a correct else branch) and only the exact v5.6.2
# wheel-down text is re-wrapped with tmux's implicit forwarding.
LEGACY_DOWN='if-shell -F "#{==:#{@mercury-wheel},1}" "send-keys -t = Down"'
LEGACY_UP='if-shell -F "#{==:#{@mercury-wheel},1}" "send-keys -t = Up" "if-shell -F \"#{||:#{alternate_on},#{pane_in_mode},#{mouse_any_flag}}\" \"send-keys -M -t =\" \"copy-mode -e -t ="'
LENV=(MTEST_ROOT_DOWN="$LEGACY_DOWN" MTEST_ROOT_UP="$LEGACY_UP"); launch j15 --select 3; rc=$?; LENV=()
j15=ok
[ "$(grep -cF 'bind-key -n WheelUpPane' "$WORK/j15.calls")" = 0 ] || j15=wheel-up-written
grep -F 'bind-key -n WheelDownPane' "$WORK/j15.calls" | grep -qF 'send-keys -M -t=' || j15=down-not-repaired
grep -qF '@mercury-wheel-orig-WheelDownPane @unbound' "$WORK/j15.calls" || j15=no-sentinel
grep -q 'unrecognised' "$WORK/j15.out" && j15=advised-known-legacy
[ "$rc" -eq 0 ] && [ "$j15" = ok ] && ok J15-known-legacy-repaired-wheel-up-untouched \
  || no J15-known-legacy-repaired-wheel-up-untouched "rc=$rc [$j15] $(grep -F 'bind-key\|@mercury-wheel-orig' "$WORK/j15.calls" | tr '\n' ' ' | cut -c1-300)"

# ---- J16: saved original is honoured; a stale one is recaptured when the binding is not ours ----
# State 9 (ours + saved @unbound) rebuilds the wrapper from the original rather than guessing.
HOTFIX_DOWN='if-shell -F "#{==:#{@mercury-wheel},1}" "send-keys -t = Down" "send-keys -M -t ="'
LENV=(MTEST_ROOT_DOWN="$HOTFIX_DOWN" MTEST_OPT_DOWN='@unbound'); launch j16 --select 3; rc=$?; LENV=()
[ "$rc" -eq 0 ] && grep -F 'bind-key -n WheelDownPane' "$WORK/j16.calls" | grep -qF 'send-keys -M -t=' \
  && ok J16-saved-original-honoured || no J16-saved-original-honoured "rc=$rc $(grep -F 'bind-key' "$WORK/j16.calls" | tr '\n' ' ' | cut -c1-220)"
# Operator rebinds the key and reloads: the binding is no longer ours, so the stale option must be recaptured.
LENV=(MTEST_ROOT_DOWN='my-own-wheel-down' MTEST_OPT_DOWN='@unbound'); launch j16b --select 3; rc=$?; LENV=()
[ "$rc" -eq 0 ] && grep -qF '@mercury-wheel-orig-WheelDownPane my-own-wheel-down' "$WORK/j16b.calls" \
  && grep -F 'bind-key -n WheelDownPane' "$WORK/j16b.calls" | grep -qF 'my-own-wheel-down' \
  && ok J16-operator-rebind-recaptured || no J16-operator-rebind-recaptured "rc=$rc $(grep -F 'bind-key\|@mercury-wheel-orig' "$WORK/j16b.calls" | tr '\n' ' ' | cut -c1-300)"

# ---- J17: an unknown wrapper is never normalised ----
LENV=(MTEST_ROOT_DOWN='if-shell -F "#{==:#{@mercury-wheel},1}" "send-keys -t = Down" "display-message hi"'); launch j17 --select 3; rc=$?; LENV=()
[ "$rc" -eq 0 ] && [ "$(grep -cF 'bind-key -n WheelDownPane' "$WORK/j17.calls")" = 0 ] && grep -q 'unrecognised' "$WORK/j17.out" \
  && ok J17-unknown-wrapper-left-alone || no J17-unknown-wrapper-left-alone "rc=$rc binds=$(grep -cF 'bind-key -n WheelDownPane' "$WORK/j17.calls") out=$(grep -i unrecognised "$WORK/j17.out" | tr '\n' ' ')"

printf '\nsymi-home: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
