#!/usr/bin/env bash
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-18T21:12:00-05:00 — protocol_version: 1: record fixtures; preserve ownership and runtime race checks
# 2026-09-18T20:26:51-05:00 — protocol_version: 1: new-project admission and retained recovery coverage
# 2026-09-18T19:13:35-05:00 — protocol_version: 1: canonical REPO plus real-tmux retired-alias checks.
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-10 — protocol_version: 1
# S1 (20260827-project-home-layout, continued under 20260909-easy-updates): runtime scoping to the collab
# (<collab>/state/live), env hygiene (no exported MERCURY_* reaching the tmux server; explicit bindings on
# LIVE_CMD and the panes), session identity mercury-<id> with exact `=` targets, bootstrap binding with
# attach/refuse rules, instance.md best-effort contract, doctor per-collab logic. Hermetic: temp HOME,
# workspaces scaffolded by the real initializer, a tmux SHIM on the tool's own PATH, coordinator function
# region sourced like the FSM suites (never a real coordinator, never this host's runtime).
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
MERC="$ROOT/bin/mercury"; LIVE_SRC="$ROOT/bin/mercury-live"; DOC="$ROOT/bin/mercury-doctor"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"   # the tools under test run in this shell (real bash 3.2.57 in the battery)
WORK="$(mktemp -d)"; trap 'kill $(jobs -p) 2>/dev/null; wait 2>/dev/null; rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
H="$WORK/home"; mkdir -p "$H/.config/mercury" "$H/.local/bin" "$WORK/tmp"; REG="$H/.config/mercury/projects.tsv"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
mkdir -p "$WORK/rA" "$WORK/rB"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" "$ROOT/bin/mercury" add-project "Alpha Beta" "$WORK/rA" >/dev/null 2>&1
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" "$ROOT/bin/mercury" add-project Bravo "$WORK/rB" >/dev/null 2>&1
: > "$REG"
P="$H/.mercury/projects"; SELF="$P/mercury"
TLOG="$WORK/tmux.log"; TENV="$WORK/tmux.env"; TSK="$WORK/sendkeys.log"
SESENV="$WORK/sesenv"; mkdir -p "$SESENV"; export MTEST_SESENV_DIR="$SESENV"
bind_session() { printf 'MERCURY_COLLAB=%s\nMERCURY_PROJECT_ID=%s\n' "$2" "$3" > "$SESENV/$1"; }
unbind_all() { rm -f "$SESENV"/*; }
# tmux shim: records every call, the exported MERCURY_* names at new-session time, and send-keys payloads
cat > "$H/.local/bin/tmux" <<'SHIM'
#!/usr/bin/env bash
printf 'TMUX %s\n' "$*" >> "${MTEST_TMUX_LOG:-/dev/null}"
# Capture the actual startup payload, excluding PATH setup and the return-to-shell footer.
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
case "${1:-}" in
  has-session) t="${3:-}"; t="${t#=}"; if [ "${MTEST_HAS_SESSION:-no}" = yes ] || [ -f "${MTEST_SESENV_DIR:-/nonexistent}/$t" ]; then exit 0; fi; exit 1 ;;
  new-session) env | grep '^MERCURY_' | cut -d= -f1 | LC_ALL=C sort > "${MTEST_TMUX_ENV:-/dev/null}"
    if [ -n "${MTEST_GATE:-}" ]; then case " $* " in *" -s ${MTEST_GATE_SESSION:-mercury-mercury} "*) : > "$MTEST_GATE"; end=$((SECONDS+30)); while [ ! -e "${MTEST_RESUME:?}" ]; do [ "$SECONDS" -lt "$end" ] || exit 92; sleep 0.05; done ;; esac; fi
    printf '%%0%s\n' "${MTEST_SESSION_ID:+ $MTEST_SESSION_ID}" ;;
  split-window) if [ "${MTEST_SPLIT_FAIL:-no}" = yes ]; then echo 'size missing' >&2; exit 1; fi; echo '%1' ;;
  send-keys) if [ "${4:-}" = -l ]; then printf '%s\n' "$5" >> "${MTEST_SK:-/dev/null}"
      case "$5" in *mercury-live*" run") if [ -n "${MTEST_FAKE_COORD_PID:-}" ]; then d="$(printf '%s\n' "$5" | sed -n 's/.*MERCURY_LIVE_DIR=\([^ ]*\).*/\1/p')"; [ -n "$d" ] && mkdir -p "$d" && printf '%s\n' "$MTEST_FAKE_COORD_PID" > "$d/mercury-live.pid"; fi ;; esac; fi ;;
  show-environment) t="${3:-}"; t="${t#=}"; f="${MTEST_SESENV_DIR:-/nonexistent}/$t"
    if [ "${2:-}" = -g ]; then cat "${MTEST_GLOBAL_ENV:-/dev/null}" 2>/dev/null; exit 0; fi
    if [ -n "${4:-}" ]; then grep "^${4}=" "$f" 2>/dev/null || { echo "unknown variable: $4" >&2; exit 1; }; else cat "$f" 2>/dev/null; fi ;;
  kill-session) printf 'KILL %s\n' "$*" >> "${MTEST_TMUX_LOG:-/dev/null}" ;;
  attach|attach-session) printf 'ATTACH %s\n' "$*" >> "${MTEST_TMUX_LOG:-/dev/null}" ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$H/.local/bin/tmux"
run() { env -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID -u TMUX \
  HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$H/.local/bin:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
  MERCURY_INIT_BIN="$ROOT/bin/mercury-init" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_PROJECTS_FILE="$REG" \
  MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_ATTACH=1 \
  MTEST_TMUX_LOG="$TLOG" MTEST_TMUX_ENV="$TENV" MTEST_SK="$TSK" "$TEST_SHELL" "$@"; }
reset_logs() { : > "$TLOG"; : > "$TENV"; : > "$TSK"; }

# ---- S1-5: provisional dry-run identity fields, no allocation ----
out="$(MERCURY_PROJECT_LABEL=planned run "$MERC" --select 0 --dry-run 2>/dev/null)"; rc=$?
echo "$out" | grep -q '^first_contact=1$' && echo "$out" | grep -q '^project_id=planned$' && echo "$out" | grep -q '^session=mercury-planned$' && echo "$out" | grep -q "^live_dir=$P/planned/state/live$" && [ ! -e "$P/planned" ] && ok S1-5-provisional-dry-run-fields-zero-write || no S1-5-provisional "$out"
out="$(MERCURY_PROJECT_LABEL=planned-import run "$MERC" --select 1 --dry-run 2>/dev/null)"
echo "$out" | grep -q '^import_mode=1$' && echo "$out" | grep -q '^project_id=planned-import$' && echo "$out" | grep -q '^session=mercury-planned-import$' && [ ! -e "$P/planned-import" ] && ok S1-5-import-plans-distinct-provisional || no S1-5-import "$out"
out="$(run "$MERC" --select 2 --dry-run 2>/dev/null)"
echo "$out" | grep -q '^mercury_self=1$' && echo "$out" | grep -q '^project_id=mercury$' && echo "$out" | grep -q '^session=mercury-mercury$' && echo "$out" | grep -q "^live_dir=$SELF/state/live$" && ok S1-5-self-mode-identity || no S1-5-self "$(echo "$out" | grep -E 'project_id|session|live_dir')"
out="$(run "$MERC" --select 3 --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_name=Alpha Beta$' && echo "$out" | grep -q '^project_id=alpha-beta$' && echo "$out" | grep -q '^session=mercury-alpha-beta$' && echo "$out" | grep -q "^live_dir=$P/alpha-beta/state/live$" && [ ! -e "$P/alpha-beta/state/live" ] && ok S1-5-registered-row-slug-identity || no S1-5-row "$(echo "$out" | grep -E 'project_id|session|live_dir|project_name')"
out="$(MERCURY_PROJECT_SELECT=4 run "$MERC" --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_id=bravo$' && ok S1-5-env-selector-still-works || no S1-5-env-selector "$(echo "$out" | grep project_id)"

# ---- S1-6: inherited bindings show the menu + notice; explicit selectors stay menu-less ----
out="$(MERCURY_PROJECT="$WORK/rA" run "$MERC" --dry-run 2>"$WORK/err")"
grep -q 'Mercury projects:' "$WORK/err" && grep -qi 'ignored' "$WORK/err" && echo "$out" | grep -q '^project_id=alpha-beta$' && ok S1-6-inherited-binding-shows-menu-with-notice || no S1-6-inherited "$(echo "$out" | grep -E 'project=|project_id') $(grep -i 'ignored\|projects:' "$WORK/err" | head -2)"
out="$(MERCURY_HOME="$P/bravo" MERCURY_PROJECT="$WORK/rB" run "$MERC" --select 0 --dry-run 2>"$WORK/err")"
echo "$out" | grep -q '^first_contact=1$' && echo "$out" | grep -q "^collab=$P/p-" && ! grep -q 'Mercury projects:' "$WORK/err" && ok S1-6-explicit-selector-menu-less-ignores-inherited-paths || no S1-6-selector "$(echo "$out" | grep -E 'first_contact|collab=') $(head -2 "$WORK/err")"
SIB="$WORK/sib"; mkdir -p "$SIB"; cp "$ROOT/bin/mercurynew" "$ROOT/bin/mercury-resolve.sh" "$SIB/"   # the shared resolver is a sibling library (S3a)
printf '#!/usr/bin/env bash\ncase "$*" in *archive*) echo s-1;; esac\n' > "$SIB/mercury-session"; printf '#!/usr/bin/env bash\nprintf "MERCURY_STUB %%s\\n" "$*"\n' > "$SIB/mercury"; chmod +x "$SIB"/*
NEW_HOME="$WORK/new-home"; mkdir -p "$NEW_HOME"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$NEW_HOME" MERCURY_SOURCE_ROOT="$ROOT" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
nout="$(env -u MERCURY_SESSION_BIN -u MERCURY_BIN -u MERCURY_LIVE_DIR HOME="$NEW_HOME" USER=tester TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$P/alpha-beta" MERCURY_COLLAB="$P/alpha-beta" "$SIB/mercurynew" lbl 2>&1)"
echo "$nout" | grep -q '^MERCURY_STUB .*--select 0' && ok S1-6-mercurynew-passes-explicit-selector || no S1-6-mercurynew "$nout"

# ---- S1-3: a real (shimmed) launch: no exported MERCURY_* at new-session, -e session env, exact targets,
#            explicit bindings on LIVE_CMD and the panes, launcher-written session file ----
reset_logs; out="$(MTEST_SESSION_ID='$7' run "$MERC" --select 2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ ! -s "$TENV" ] && ok S1-3-no-exported-mercury-vars-reach-tmux-server || no S1-3-server-env "rc=$rc names=$(tr '\n' ' ' < "$TENV") $(echo "$out" | tail -2)"
grep -q '^TMUX new-session .*-s mercury-mercury' "$TLOG" && grep -q -- '-e MERCURY_LIVE_DIR=' "$TLOG" && grep -q -- '-e MERCURY_SESSION=mercury-mercury' "$TLOG" && grep -q -- '-e MERCURY_LAUNCH_ID=l-' "$TLOG" && ok S1-3-session-env-via-new-session-e || no S1-3-e "$(grep new-session "$TLOG" | head -1)"
grep -q '^TMUX has-session -t =mercury-mercury' "$TLOG" && grep -q '^ATTACH attach -t =mercury-mercury' "$TLOG" && grep -q 'set-option -t =mercury-mercury' "$TLOG" && ! grep -qE '^TMUX (has-session|kill-session|set-option) -t mercury' "$TLOG" && ok S1-3-exact-session-targets || no S1-3-targets "$(grep -E '^(TMUX (has-session|kill-session|set-option)|ATTACH)' "$TLOG" | tr '\n' ' ' | cut -c1-300) | launcher: $(echo "$out" | tail -1 | cut -c1-160)"
grep -qF 'set-option -t $7 @mercury_claude_pane %0' "$TLOG" && grep -qF 'set-option -t $7 @mercury_codex_pane %1' "$TLOG" && ok S1-3-transfer-pane-bindings-use-created-session-id || no S1-3-transfer-pane-bindings "$out"
live_cmd="$(grep -E "mercury-live'? run" "$TSK" | tail -1)"
echo "$live_cmd" | grep -q "MERCURY_LIVE_DIR=$SELF/state/live" && echo "$live_cmd" | grep -q 'MERCURY_SESSION=mercury-mercury' && echo "$live_cmd" | grep -q 'MERCURY_LAUNCH_ID=l-' && echo "$live_cmd" | grep -q 'MERCURY_PROJECT_ID=mercury' && ok S1-3-live-cmd-carries-explicit-binding || no S1-3-livecmd "$live_cmd"
pane_cmd="$(grep 'MERCURY_AGENT=claude-code' "$TSK" | tail -1)"
echo "$pane_cmd" | grep -q 'MERCURY_PROJECT_ID=mercury' && echo "$pane_cmd" | grep -q "MERCURY_LIVE_DIR=$SELF/state/live" && echo "$pane_cmd" | grep -q 'MERCURY_SESSION=mercury-mercury' && ok S1-3-pane-commands-carry-explicit-binding || no S1-3-panes "$pane_cmd"
[ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && ok S1-3-launcher-writes-session-file || no S1-3-session-file "$(ls "$SELF/state/live" 2>/dev/null | tr '\n' ' ')"

# ---- S1-4: alive pid + session file -> attach; different session -> refuse (both directions); legacy refuse ----
sleep 300 & lp=$!; mkdir -p "$SELF/state/live"; printf '%s\n' "$lp" > "$SELF/state/live/mercury-live.pid"; printf 'mercury-mercury\n' > "$SELF/state/live/session"
bind_session mercury-mercury "$SELF" mercury; bind_session mercury-alternate "$SELF" mercury
reset_logs; out="$(MTEST_HAS_SESSION=yes run "$MERC" --select 2 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -q '^ATTACH attach -t =mercury-mercury' "$TLOG" && ! grep -q 'new-session' "$TLOG" && ok S1-4-alive-pid-same-session-attaches || no S1-4-attach "rc=$rc $(cat "$TLOG" | head -3) $(echo "$out" | tail -1)"
reset_logs; out="$(MTEST_HAS_SESSION=yes run "$MERC" --select 2 --session mercury-alternate 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && echo "$out" | grep -q 'mercury-mercury' && ! grep -q 'new-session\|ATTACH' "$TLOG" && [ "$(cat "$SELF/state/live/session")" = mercury-mercury ] && ok S1-4-cross-session-live-refused-alternate || no S1-4-cross0 "rc=$rc $(echo "$out" | tail -1)"
printf 'mercury-alternate\n' > "$SELF/state/live/session"
reset_logs; out="$(MTEST_HAS_SESSION=yes run "$MERC" --select 2 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && echo "$out" | grep -q 'mercury-alternate' && ! grep -q 'new-session\|ATTACH' "$TLOG" && ok S1-4-cross-session-live-refused-select-1 || no S1-4-cross1 "rc=$rc $(echo "$out" | tail -1)"
reset_logs; out="$(MTEST_HAS_SESSION=yes run "$MERC" --select 2 --session mercury-alternate 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -q '^ATTACH attach -t =mercury-alternate' "$TLOG" && ok S1-4-bootstrap-live-alternate-attaches || no S1-4-boot-attach "rc=$rc $(head -3 "$TLOG")"
kill $lp 2>/dev/null; wait $lp 2>/dev/null; rm -f "$SELF/state/live/mercury-live.pid" "$SELF/state/live/session"; unbind_all
sleep 300 & lp=$!; mkdir -p "$WORK/tmp/mercury-live-tester"; printf '%s\n' "$lp" > "$WORK/tmp/mercury-live-tester/mercury-live.pid"
reset_logs; out="$(run "$MERC" --select 2 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -q "$lp" && ! grep -q 'new-session' "$TLOG" && ok S1-4-legacy-runtime-alive-refused || no S1-4-legacy "rc=$rc $(echo "$out" | tail -1)"
kill $lp 2>/dev/null; wait $lp 2>/dev/null; rm -rf "$WORK/tmp/mercury-live-tester"

# ---- S1-1 / S1-8: coordinator function region — per-collab runtime, coexistence, instance.md contract ----
FUNCS="$WORK/funcs.sh"; awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" | sed 's/^set -euo pipefail/# neutralized for hermetic sourcing/' > "$FUNCS"
coord() { # collab session seconds [extra bash code before claim]
  env -u MERCURY_LIVE_DIR -u LIVE_DIR HOME="$H" USER=tester TMPDIR="$WORK/tmp" MERCURY_HOME="$1" MERCURY_COLLAB="$1" MERCURY_SESSION="$2" MERCURY_LAUNCH_ID=l-test \
    "$TEST_SHELL" -c 'source "$1"; eval "${4:-}"; claim_single_instance; echo "LIVE_DIR=$LIVE_DIR"; sleep "$2"; release_single_instance; echo "rc=$?"' _ "$FUNCS" "$3" "$2" "${4:-}"; }
coord "$P/alpha-beta" mercury-alpha-beta 3 > "$WORK/coordA.out" 2>&1 & pa=$!
coord "$P/bravo" mercury-bravo 3 > "$WORK/coordB.out" 2>&1 & pb=$!
sleep 1.5
pidA="$(cat "$P/alpha-beta/state/live/mercury-live.pid" 2>/dev/null)"; pidB="$(cat "$P/bravo/state/live/mercury-live.pid" 2>/dev/null)"
[ -n "$pidA" ] && [ -n "$pidB" ] && [ "$pidA" != "$pidB" ] && kill -0 "$pidA" 2>/dev/null && kill -0 "$pidB" 2>/dev/null && ok S1-1-two-collabs-two-coordinators-coexist || no S1-1-coexist "pidA=$pidA pidB=$pidB $(head -2 "$WORK/coordA.out")"
grep -q "^pid: $pidA$" "$P/alpha-beta/state/live/instance.md" 2>/dev/null && grep -q "^collab: $P/alpha-beta$" "$P/alpha-beta/state/live/instance.md" && grep -q '^session: mercury-alpha-beta$' "$P/alpha-beta/state/live/instance.md" && grep -q '^launch_id: l-test$' "$P/alpha-beta/state/live/instance.md" && ok S1-8-instance-md-written-under-scoped-runtime || no S1-8-instance "$(cat "$P/alpha-beta/state/live/instance.md" 2>/dev/null)"
wait $pa; wait $pb
[ ! -e "$P/alpha-beta/state/live/mercury-live.pid" ] && [ ! -e "$P/alpha-beta/state/live/instance.md" ] && grep -q '^rc=0$' "$WORK/coordA.out" && grep -q '^rc=0$' "$WORK/coordB.out" && ok S1-1-release-removes-pid-and-instance || no S1-1-release "$(ls "$P/alpha-beta/state/live" | tr '\n' ' ') $(tail -1 "$WORK/coordA.out")"
# failure contract: mktemp failure (unwritable / vanished dir) -> pid owned, no instance.md, exit 0
coord "$P/alpha-beta" mercury-alpha-beta 0 'mktemp() { return 1; }' > "$WORK/coordF.out" 2>&1; frc=$?
grep -q '^rc=0$' "$WORK/coordF.out" && [ "$frc" -eq 0 ] && ! grep -qi 'instance' "$WORK/coordF.out" && ok S1-8-mktemp-failure-leaves-no-instance-exit-0 || no S1-8-mktemp "frc=$frc $(cat "$WORK/coordF.out" | head -3)"
# no ps on PATH -> start empty, file still written
coord "$P/alpha-beta" mercury-alpha-beta 1 'ps() { return 1; }; release_single_instance() { :; }' > "$WORK/coordP.out" 2>&1 &
sleep 0.6; grep -q '^start: $' "$P/alpha-beta/state/live/instance.md" 2>/dev/null && grep -q '^pid: ' "$P/alpha-beta/state/live/instance.md" && ok S1-8-no-ps-start-empty-file-written || no S1-8-nops "$(cat "$P/alpha-beta/state/live/instance.md" 2>/dev/null)"; wait
rm -f "$P/alpha-beta/state/live/mercury-live.pid" "$P/alpha-beta/state/live/instance.md"
# release with instance.md already deleted -> exit 0
coord "$P/alpha-beta" mercury-alpha-beta 0 'rm -f "$MERCURY_HOME/state/live/instance.md"' > "$WORK/coordR.out" 2>&1; rrc=$?
[ "$rrc" -eq 0 ] && grep -q '^rc=0$' "$WORK/coordR.out" && ok S1-8-release-tolerates-missing-instance || no S1-8-release "rrc=$rrc $(tail -1 "$WORK/coordR.out")"
grep -q "^LIVE_DIR=$P/alpha-beta/state/live$" "$WORK/coordR.out" && ok S1-1-live-dir-defaults-to-collab-state-live || no S1-1-livedir "$(grep LIVE_DIR "$WORK/coordR.out")"

# ---- S1-2: doctor per-collab logic (fake process table, local mode) ----
PS="$WORK/ps.txt"; ST="$WORK/ps-start.txt"
printf '4242 1 bash /x/bin/mercury-live run\n4343 1 bash /x/bin/mercury-live run\n' > "$PS"; printf '4242\tMon Sep  1 10:00:00 2026\n4343\tMon Sep  1 10:00:00 2026\n' > "$ST"
doc() { env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_LIVE_DIR HOME="$H" USER=tester TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_PROJECTS_FILE="$REG" MERCURY_DOCTOR_MODE=local MERCURY_DOCTOR_PS_FILE="$PS" MERCURY_DOCTOR_PS_START_FILE="$ST" "$TEST_SHELL" "$DOC" "$@"; }
mkdir -p "$P/alpha-beta/state/live" "$P/bravo/state/live"; printf '4242\n' > "$P/alpha-beta/state/live/mercury-live.pid"
printf 'pid: 4242\ncollab: %s\nsession: mercury-bravo\nlaunch_id: l-b\nstart: Mon Sep  1 10:00:00 2026\napp: /x\n' "$P/bravo" > "$P/alpha-beta/state/live/instance.md"
out="$(doc --project 'Alpha Beta' 2>&1)"
echo "$out" | grep -q '^FAIL runtime.coordinator .*'"$P/bravo" && echo "$out" | grep -q "live_dir=$P/alpha-beta/state/live" && ok S1-2-doctor-project-fails-on-other-collabs-instance || no S1-2-other "$(echo "$out" | grep 'runtime.coordinator\|live_dir' | head -2)"
printf 'pid: 4242\ncollab: %s\nsession: mercury-alpha-beta\nlaunch_id: l-a\nstart: Mon Sep  1 10:00:00 2026\napp: /x\n' "$P/alpha-beta" > "$P/alpha-beta/state/live/instance.md"
out="$(doc --project 'Alpha Beta' 2>&1)"
echo "$out" | grep -q '^PASS runtime.coordinator' && ok S1-2-doctor-passes-on-own-valid-instance || no S1-2-own "$(echo "$out" | grep 'runtime.coordinator' | head -1)"
printf 'pid: 4242\ncollab: %s\nsession: mercury-bravo\nlaunch_id: l-b\nstart: Tue Sep  2 11:11:11 2026\napp: /x\n' "$P/bravo" > "$P/alpha-beta/state/live/instance.md"
out="$(doc --project 'Alpha Beta' 2>&1)"
echo "$out" | grep -q '^PASS runtime.coordinator' && ok S1-2-stale-instance-reused-pid-treated-unknown || no S1-2-stale "$(echo "$out" | grep 'runtime.coordinator' | head -1)"
CW="$WORK/ps-cwd.txt"; printf '4242\t%s\n4343\t%s\n' "$P/alpha-beta" "$P/bravo" > "$CW"
out="$(MERCURY_DOCTOR_PS_CWD_FILE="$CW" doc --project 'Alpha Beta' 2>&1)"
echo "$out" | grep -q '^PASS runtime.duplicate-coordinator' && echo "$out" | grep -q 'other_projects=1' && ok S1-2-duplicate-predicate-scoped-per-collab || no S1-2-dup-scope "$(echo "$out" | grep 'duplicate' | head -1)"
printf '4242\t%s\n4343\t%s\n' "$P/alpha-beta" "$P/alpha-beta" > "$CW"
out="$(MERCURY_DOCTOR_PS_CWD_FILE="$CW" doc --project 'Alpha Beta' 2>&1)"
echo "$out" | grep -q '^FAIL runtime.duplicate-coordinator' && ok S1-2-duplicate-same-collab-fails || no S1-2-dup-same "$(echo "$out" | grep 'duplicate' | head -1)"
out="$(doc --project 'Alpha Beta' 2>&1)"
echo "$out" | grep -q '^WARN runtime.duplicate-coordinator' && ok S1-2-duplicate-unattributable-warns-not-fails || no S1-2-dup-warn "$(echo "$out" | grep 'duplicate' | head -1)"
out="$(doc --project mercury 2>&1)"
echo "$out" | grep -q "live_dir=$SELF/state/live" && ok S1-2-doctor-project-mercury-is-self-collab || no S1-2-self "$(echo "$out" | grep live_dir | head -1)"
rm -rf "$P/alpha-beta/state/live" "$P/bravo/state/live"

# ---- S1-7: forensics capture under the scoped dir ----
mkdir -p "$P/alpha-beta/state/live" "$P/bravo/state/live"; printf 'MARKER-A-%s\n' "$$" > "$P/alpha-beta/state/live/panes.log"; printf 'MARKER-B-%s\n' "$$" > "$P/bravo/state/live/panes.log"
env -u MERCURY_LIVE_DIR HOME="$H" USER=tester TMPDIR="$WORK/tmp" MERCURY_HOME="$P/alpha-beta" MERCURY_COLLAB="$P/alpha-beta" MERCURY_TELEMETRY_DIR="$WORK/spoolA" "$ROOT/bin/mercury-recorder" collect >/dev/null 2>&1
[ -n "$(grep -rl "MARKER-A-$$" "$WORK/spoolA" 2>/dev/null)" ] && ok S1-7-recorder-captures-collab-scoped-panes-log || no S1-7-recorder "$(find "$WORK/spoolA" -type f 2>/dev/null | head -3 | tr '\n' ' ')"
env -u MERCURY_LIVE_DIR HOME="$H" USER=tester TMPDIR="$WORK/tmp" MERCURY_HOME="$P/bravo" MERCURY_COLLAB="$P/bravo" MERCURY_TELEMETRY_DIR="$WORK/spoolB" MERCURY_SHIP_SINK="$WORK/sink" "$ROOT/bin/mercury-forensics" tick >/dev/null 2>&1
[ -n "$(grep -rl "MARKER-B-$$" "$WORK/spoolB" 2>/dev/null)" ] && ok S1-7-forensics-tick-resolves-collab-scoped-dir || no S1-7-tick "$(find "$WORK/spoolB" -type f 2>/dev/null | head -3 | tr '\n' ' ')"

# ---- S1-9: gitignore lockstep ----
grep -q '^state/live/$' "$ROOT/.gitignore" && grep -q '^state/live/$' "$ROOT/templates/workspace/generic/.gitignore" && ok S1-9-gitignore-state-live-lockstep || no S1-9-gitignore "$(grep -n 'state/' "$ROOT/.gitignore" | tr '\n' ' ')"
grep -q "^local-state	prefix	state/" "$ROOT/packaging/manifest.tsv" && ok S1-9-manifest-keeps-state-local || no S1-9-manifest

# ===== S1 revision (codex.s1.validation.md B1-B3): identity uniqueness + ownership before attach, complete
# session/pane context with explicit settings propagation, atomic runtime reservation. Shim v2 answers
# show-environment from $MTEST_SESENV_DIR/<session>, can gate new-session, fail splits, and fake a coordinator.
chmod +x "$H/.local/bin/tmux"
runi() { env -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID -u TMUX \
  HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$H/.local/bin:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
  MERCURY_INIT_BIN="$ROOT/bin/mercury-init" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_PROJECTS_FILE="$REG" \
  MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_ATTACH=1 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=1 \
  MTEST_TMUX_LOG="$TLOG" MTEST_TMUX_ENV="$TENV" MTEST_SK="$TSK" "$TEST_SHELL" "$@"; }
rm -rf "$SELF/state/live" "$P/alpha-beta/state/live" "$P/bravo/state/live"
# --- B1: inherited MERCURY_SESSION never overrides an explicit selection; ownership gates every attach
out="$(MERCURY_SESSION=mercury-alpha-beta runi "$MERC" --select 4 --dry-run 2>/dev/null)"
echo "$out" | grep -q '^session=mercury-bravo$' && echo "$out" | grep -q '^project_id=bravo$' && ok RB1-inherited-session-does-not-override-selection || no RB1-inherited-dry "$(echo "$out" | grep -E 'session=|project_id=')"
reset_logs; unbind_all; bind_session mercury-alpha-beta "$P/alpha-beta" alpha-beta; bind_session mercury-bravo "$P/bravo" bravo
out="$(MERCURY_SESSION=mercury-alpha-beta runi "$MERC" --select 4 2>&1)"; rc=$?
! grep -q 'ATTACH attach -t =mercury-alpha-beta$' "$TLOG" && grep -q 'ATTACH attach -t =mercury-bravo$' "$TLOG" && ok RB1-inherited-session-cannot-attach-another-project || no RB1-inherited-attach "rc=$rc $(grep -E 'ATTACH|new-session' "$TLOG" | head -2) $(echo "$out" | tail -1)"
reset_logs; unbind_all; bind_session mercury-alpha-beta "$P/bravo" bravo   # a session under OUR name bound to another collab
out="$(runi "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ! grep -q 'ATTACH' "$TLOG" && ! grep -q 'new-session' "$TLOG" && echo "$out" | grep -q "$P/bravo" && ok RB1-foreign-bound-session-refused-named || no RB1-foreign "rc=$rc $(grep -E 'ATTACH|new-session' "$TLOG" | head -1) $(echo "$out" | tail -1)"
reset_logs; unbind_all; bind_session mercury-alpha-beta "$P/alpha-beta" alpha-beta
out="$(runi "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -q 'ATTACH attach -t =mercury-alpha-beta' "$TLOG" && ok RB1-own-bound-session-attaches || no RB1-own "rc=$rc $(tail -1 "$TLOG")"
reset_logs; unbind_all; printf 'MERCURY_HOME=%s\n' "$P/alpha-beta" > "$SESENV/mercury-alpha-beta"   # a pre-S1 style session: no ownership binding
out="$(runi "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ! grep -q 'ATTACH' "$TLOG" && ok RB1-unbound-existing-session-refused || no RB1-unbound "rc=$rc $(tail -1 "$TLOG")"
# explicit --session escape hatch, still ownership-validated
out="$(runi "$MERC" --select 3 --session custom --dry-run 2>/dev/null)"
echo "$out" | grep -q '^session=custom$' && ok RB1-explicit-session-flag || no RB1-session-flag "$(echo "$out" | grep session=)"
reset_logs; unbind_all; bind_session custom "$P/alpha-beta" alpha-beta
out="$(runi "$MERC" --select 3 --session custom 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -q 'ATTACH attach -t =custom' "$TLOG" && ok RB1-explicit-session-attaches-own || no RB1-session-own "rc=$rc $(tail -1 "$TLOG")"
reset_logs; unbind_all; bind_session custom "$P/bravo" bravo
out="$(runi "$MERC" --select 3 --session custom 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ! grep -q 'ATTACH' "$TLOG" && ok RB1-explicit-session-foreign-refused || no RB1-session-foreign "rc=$rc $(tail -1 "$TLOG")"
# Historical display names can collide while stable record ids remain distinct (as after migration).
mkdir -p "$WORK/rC" "$WORK/rD"
runi "$MERC" add-project Alpha-Beta-2 "$WORK/rC" >/dev/null 2>&1
runi "$MERC" add-project Bootstrap-2 "$WORK/rD" >/dev/null 2>&1
sed -i 's/^project_name: .*/project_name: Alpha-Beta/; s/^created: .*/created: 2099-01-01T00:00:00Z/' "$P/alpha-beta-2/project.md"
sed -i 's/^project_name: .*/project_name: Bootstrap/; s/^created: .*/created: 2099-01-02T00:00:00Z/' "$P/bootstrap-2/project.md"
out="$(runi "$MERC" --select 5 --dry-run 2>/dev/null)"; out2="$(runi "$MERC" --select 3 --dry-run 2>/dev/null)"; out5="$(runi "$MERC" --select 6 --dry-run 2>/dev/null)"
echo "$out" | grep -q '^project_id=alpha-beta-2$' && echo "$out" | grep -q '^session=mercury-alpha-beta-2$' && echo "$out2" | grep -q '^project_id=alpha-beta$' && echo "$out5" | grep -q '^project_id=bootstrap-2$' && echo "$out5" | grep -q '^session=mercury-bootstrap-2$' && ok RB1-historical-colliding-names-keep-distinct-record-ids || no RB1-ids "$out | $out5"
reset_logs; unbind_all; bind_session mercury-alpha-beta "$P/alpha-beta" alpha-beta
out="$(runi "$MERC" --select 5 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ! grep -q 'ATTACH attach -t =mercury-alpha-beta$' "$TLOG" && ok RB1-colliding-slug-cannot-attach-other-project || no RB1-collide-attach "rc=$rc $(grep ATTACH "$TLOG" | head -1)"
reset_logs; unbind_all; bind_session mercury-foreign-pending "$P/bootstrap-2" bootstrap-2
out="$(MERCURY_PROJECT_LABEL=foreign-pending runi "$MERC" --select 0 2>&1)"; rc=$?
! grep -q 'ATTACH' "$TLOG" && [ "$rc" -ne 0 ] && ok RB1-foreign-session-cannot-alias-provisional || no RB1-provisional-alias "rc=$rc $(grep ATTACH "$TLOG" | head -1)"
reset_logs; unbind_all; bind_session mercury-own-pending "$P/own-pending" own-pending
out="$(MERCURY_PROJECT_LABEL=own-pending runi "$MERC" --select 0 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -q 'ATTACH attach -t =mercury-own-pending' "$TLOG" && ok RB1-own-provisional-session-attaches || no RB1-provisional-own "rc=$rc $(tail -1 "$TLOG")"
unbind_all
# --- B3: atomic runtime reservation from preflight to coordinator ownership
race() { # GATE_SESSION first-args... | second-args... -> first_rc second_rc (first gated at new-session while second launches)
  local gs="$1" first="$2" second="$3" G="$WORK/gate-$RANDOM" R; R="$G.resume"; rm -f "$G" "$R"; reset_logs
  MTEST_GATE="$G" MTEST_RESUME="$R" MTEST_GATE_SESSION="$gs" runi "$MERC" $first > "$WORK/race-first.log" 2>&1 & local fp=$!
  local w=0; while [ ! -e "$G" ] && kill -0 $fp 2>/dev/null && [ "$w" -lt 300 ]; do sleep 0.05; w=$((w+1)); done
  [ -e "$G" ] || { RACE_FIRST=93; RACE_SECOND=93; : > "$R"; wait $fp 2>/dev/null; return; }
  runi "$MERC" $second > "$WORK/race-second.log" 2>&1; RACE_SECOND=$?
  : > "$R"; wait $fp; RACE_FIRST=$?
}
rm -rf "$SELF/state/live"; race mercury-mercury "--select 2" "--select 2 --session mercury-alternate"
[ "$RACE_FIRST" -eq 0 ] && [ "$RACE_SECOND" -ne 0 ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && grep -qi 'in progress\|reserved' "$WORK/race-second.log" && ok RB3-self-then-alternate-loser-refused || no RB3-self-first "first=$RACE_FIRST second=$RACE_SECOND session=$(cat "$SELF/state/live/session" 2>/dev/null) $(tail -1 "$WORK/race-second.log")"
rm -rf "$SELF/state/live"; race mercury-alternate "--select 2 --session mercury-alternate" "--select 2"
[ "$RACE_FIRST" -eq 0 ] && [ "$RACE_SECOND" -ne 0 ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-alternate ] && ok RB3-alternate-then-self-loser-refused || no RB3-alternate-first "first=$RACE_FIRST second=$RACE_SECOND session=$(cat "$SELF/state/live/session" 2>/dev/null)"
rm -rf "$SELF/state/live"; race mercury-mercury "--select 2" "--select 2"
[ "$RACE_FIRST" -eq 0 ] && [ "$RACE_SECOND" -ne 0 ] && ok RB3-same-project-concurrent-launch-refused || no RB3-same "first=$RACE_FIRST second=$RACE_SECOND $(tail -1 "$WORK/race-second.log")"
rm -rf "$P/alpha-beta/state/live" "$P/bravo/state/live"; race mercury-alpha-beta "--select 3" "--select 4"
[ "$RACE_FIRST" -eq 0 ] && [ "$RACE_SECOND" -eq 0 ] && [ "$(cat "$P/alpha-beta/state/live/session")" = mercury-alpha-beta ] && [ "$(cat "$P/bravo/state/live/session")" = mercury-bravo ] && ok RB3-two-collabs-launch-concurrently || no RB3-two-collabs "first=$RACE_FIRST second=$RACE_SECOND"
# the reservation is released once the coordinator owns the runtime; a stale reservation (dead launcher) is reclaimed
rm -rf "$SELF/state/live"; sleep 300 & fake=$!
reset_logs; MTEST_FAKE_COORD_PID=$fake runi "$MERC" --select 2 >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ ! -e "$SELF/state/live/launch.claim" ] && [ "$(cat "$SELF/state/live/mercury-live.pid")" = "$fake" ] && ok RB3-reservation-released-after-coordinator-claims || no RB3-release "rc=$rc $(ls -a "$SELF/state/live" 2>/dev/null | tr '\n' ' ')"
kill $fake 2>/dev/null; wait $fake 2>/dev/null; rm -rf "$SELF/state/live"
mkdir -p "$SELF/state/live/launch.claim"; printf 'session: mercury-alternate\npid: 999999\nlaunch_id: l-dead\n' > "$SELF/state/live/launch.claim/claim"
reset_logs; runi "$MERC" --select 2 >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && ok RB3-stale-reservation-reclaimed || no RB3-stale "rc=$rc $(cat "$SELF/state/live/session" 2>/dev/null)"
rm -rf "$SELF/state/live"
# failed setup: only the launch's own resources are cleaned (its tmux session, its reservation, its session file)
reset_logs; MTEST_SPLIT_FAIL=yes runi "$MERC" --select 2 >/dev/null 2>&1; rc=$?
[ "$rc" -ne 0 ] && grep -q 'KILL kill-session -t =mercury-mercury' "$TLOG" && [ ! -e "$SELF/state/live/launch.claim" ] && [ ! -e "$SELF/state/live/session" ] && ok RB3-failed-setup-cleans-only-own-resources || no RB3-cleanup "rc=$rc $(grep KILL "$TLOG" | head -1) $(ls -a "$SELF/state/live" 2>/dev/null | tr '\n' ' ')"
# RB3a (codex.s1.revalidation.md): the runtime is rechecked AFTER the reservation is acquired. A (alternate)
# is gated right before its acquisition step (after its pid preflight and inspection); B (self) reserves,
# launches, its coordinator claims the pid file, B releases; A resumes: it must refuse, preserve B's
# session/pid, and release only its own claim. A perl shim on the tool's own PATH pauses the `acquire` step.
rm -rf "$SELF/state/live"; sleep 300 & fakeB=$!
GATE="$WORK/mkdir-gate"; RESUME="$WORK/mkdir-resume"; rm -f "$GATE" "$RESUME"
printf '#!/usr/bin/env bash\nif [ "${MTEST_ACQUIRE_GATE:-}" = 1 ] && [ ! -e "%s" ]; then case " $* " in *" acquire "*) : > "%s"; end=$((SECONDS+30)); while [ ! -e "%s" ]; do [ "$SECONDS" -lt "$end" ] || exit 92; sleep 0.05; done;; esac; fi\nexec "%s" "$@"\n' "$GATE" "$GATE" "$RESUME" "$(command -v perl)" > "$H/.local/bin/perl"; chmod +x "$H/.local/bin/perl"
reset_logs; MTEST_ACQUIRE_GATE=1 runi "$MERC" --select 2 --session mercury-alternate > "$WORK/rb3a-first.log" 2>&1 & fa=$!
w=0; while [ ! -e "$GATE" ] && kill -0 $fa 2>/dev/null && [ "$w" -lt 300 ]; do sleep 0.05; w=$((w+1)); done
MTEST_FAKE_COORD_PID=$fakeB runi "$MERC" --select 2 > "$WORK/rb3a-second.log" 2>&1; brc=$?
: > "$RESUME"; wait $fa; arc=$?; rm -f "$H/.local/bin/perl"
[ -e "$GATE" ] && [ "$brc" -eq 0 ] && [ "$arc" -ne 0 ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && [ "$(cat "$SELF/state/live/mercury-live.pid" 2>/dev/null)" = "$fakeB" ] && [ ! -e "$SELF/state/live/launch.claim" ] && [ "$(grep -c 'new-session' "$TLOG")" = 1 ] && grep -q 'mercury-mercury' "$WORK/rb3a-first.log" && ok RB3a-runtime-rechecked-after-reservation || no RB3a-recheck "gate=$( [ -e "$GATE" ] && echo hit || echo MISSED) brc=$brc arc=$arc session=$(cat "$SELF/state/live/session" 2>/dev/null) pid=$(cat "$SELF/state/live/mercury-live.pid" 2>/dev/null) claim=$( [ -e "$SELF/state/live/launch.claim" ] && echo present) $(tail -1 "$WORK/rb3a-first.log")"
kill $fakeB 2>/dev/null; wait $fakeB 2>/dev/null; rm -rf "$SELF/state/live"
# the same recheck governs a stale-claim reclaim: a stale claim exists, A gated in its (second) mkdir, B wins meanwhile
sleep 300 & fakeB=$!; mkdir -p "$SELF/state/live/launch.claim"; printf 'session: mercury-alternate\npid: 999999\nlaunch_id: l-dead\n' > "$SELF/state/live/launch.claim/claim"
rm -f "$GATE" "$RESUME"; printf '#!/usr/bin/env bash\nif [ "${MTEST_ACQUIRE_GATE:-}" = 1 ] && [ ! -e "%s" ]; then case " $* " in *" acquire "*) : > "%s"; end=$((SECONDS+30)); while [ ! -e "%s" ]; do [ "$SECONDS" -lt "$end" ] || exit 92; sleep 0.05; done;; esac; fi\nexec "%s" "$@"\n' "$GATE" "$GATE" "$RESUME" "$(command -v perl)" > "$H/.local/bin/perl"; chmod +x "$H/.local/bin/perl"
reset_logs; MTEST_ACQUIRE_GATE=1 runi "$MERC" --select 2 --session mercury-alternate > "$WORK/rb3a2-first.log" 2>&1 & fa=$!
w=0; while [ ! -e "$GATE" ] && kill -0 $fa 2>/dev/null && [ "$w" -lt 300 ]; do sleep 0.05; w=$((w+1)); done
MTEST_FAKE_COORD_PID=$fakeB runi "$MERC" --select 2 > "$WORK/rb3a2-second.log" 2>&1; brc=$?
: > "$RESUME"; wait $fa; arc=$?; rm -f "$H/.local/bin/perl"
[ "$arc" -ne 0 ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && [ "$(cat "$SELF/state/live/mercury-live.pid" 2>/dev/null)" = "$fakeB" ] && ok RB3a-stale-reclaim-rechecks-live-runtime || no RB3a-stale-recheck "brc=$brc arc=$arc session=$(cat "$SELF/state/live/session" 2>/dev/null) $(tail -1 "$WORK/rb3a2-first.log")"
kill $fakeB 2>/dev/null; wait $fakeB 2>/dev/null; rm -rf "$SELF/state/live"

# RSR (codex.s1.round3-validation.md): concurrent stale-claim reclaimers. A reads a dead claim and is paused
# inside its `rm` of a .../launch.claim path (rm shim on the tool's PATH); B reclaims, acquires its own live
# claim and is paused at new-session; A resumes: it must NOT remove B's live claim and must refuse; B completes.
seed_stale() { rm -rf "$SELF/state/live"; mkdir -p "$SELF/state/live/launch.claim"; printf 'session: stale\npid: 99999999\nlaunch_id: l-dead\n' > "$SELF/state/live/launch.claim/claim"; }
RMG="$WORK/rm-gate"; RMR="$WORK/rm-resume"
printf '#!/usr/bin/env bash\nif [ "${MTEST_RM_GATE:-}" = 1 ] && [ ! -e "%s" ]; then case " $* " in *"/launch.claim "*) : > "%s"; end=$((SECONDS+30)); while [ ! -e "%s" ]; do [ "$SECONDS" -lt "$end" ] || exit 92; sleep 0.05; done;; esac; fi\nexec "%s" "$@"\n' "$RMG" "$RMG" "$RMR" "$(command -v rm)" > "$H/.local/bin/rm"; chmod +x "$H/.local/bin/rm"
kill -0 99999999 2>/dev/null && no RSR-precondition "pid 99999999 exists"
seed_stale; rm -f "$RMG" "$RMR"; reset_logs
MTEST_RM_GATE=1 runi "$MERC" --select 2 --session mercury-alternate > "$WORK/rsr-a.log" 2>&1 & pa=$!
w=0; while [ ! -e "$RMG" ] && kill -0 $pa 2>/dev/null && [ "$w" -lt 300 ]; do sleep 0.05; w=$((w+1)); done
GB="$WORK/gate-b"; RB="$WORK/resume-b"; rm -f "$GB" "$RB"
MTEST_GATE="$GB" MTEST_RESUME="$RB" MTEST_GATE_SESSION=mercury-mercury runi "$MERC" --select 2 > "$WORK/rsr-b.log" 2>&1 & pb=$!
w=0; while [ ! -e "$GB" ] && kill -0 $pb 2>/dev/null && [ "$w" -lt 300 ]; do sleep 0.05; w=$((w+1)); done
cp "$SELF/state/live/launch.claim/claim" "$WORK/b-claim-before" 2>/dev/null
: > "$RMR"; wait $pa; arc=$?
kept=0; cmp -s "$SELF/state/live/launch.claim/claim" "$WORK/b-claim-before" 2>/dev/null && kept=1
: > "$RB"; wait $pb; brc=$?
[ -e "$RMG" ] && [ -e "$GB" ] && [ "$arc" -ne 0 ] && [ "$brc" -eq 0 ] && [ "$kept" -eq 1 ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && grep -qi 'in progress\|reserved' "$WORK/rsr-a.log" && ok RSR-stale-reader-cannot-delete-replacement-live-claim || no RSR-stale-reader "gates=$( [ -e "$RMG" ] && echo a)$( [ -e "$GB" ] && echo b) arc=$arc brc=$brc kept=$kept session=$(cat "$SELF/state/live/session" 2>/dev/null) $(tail -1 "$WORK/rsr-a.log")"
[ -f "$SELF/state/live/launch.lock" ] && ok RSR-guard-inode-persists || no RSR-guard-inode "$(ls -a "$SELF/state/live" 2>/dev/null | tr '\n' ' ')"
! grep -q 'MERCURY_TRANSACTION' "$TSK" && [ ! -s "$TENV" ] && ok RSR-no-guard-fd-or-owner-leaks-into-panes || no RSR-leak "$(grep -o 'MERCURY_TRANSACTION[A-Z_]*=[^ ]*' "$TSK" | head -2 | tr '\n' ' ')"
# two dead-claim reclaimers: A paused in its stale rm, B reclaims and COMPLETES (its coordinator claims); A must refuse
seed_stale; rm -f "$RMG" "$RMR"; reset_logs; sleep 300 & fakeC=$!
MTEST_RM_GATE=1 runi "$MERC" --select 2 --session mercury-alternate > "$WORK/rsr2-a.log" 2>&1 & pa=$!
w=0; while [ ! -e "$RMG" ] && kill -0 $pa 2>/dev/null && [ "$w" -lt 300 ]; do sleep 0.05; w=$((w+1)); done
MTEST_FAKE_COORD_PID=$fakeC runi "$MERC" --select 2 > "$WORK/rsr2-b.log" 2>&1; brc=$?
: > "$RMR"; wait $pa; arc=$?
[ "$brc" -eq 0 ] && [ "$arc" -ne 0 ] && [ "$(cat "$SELF/state/live/mercury-live.pid" 2>/dev/null)" = "$fakeC" ] && [ "$(cat "$SELF/state/live/session" 2>/dev/null)" = mercury-mercury ] && [ ! -e "$SELF/state/live/launch.claim" ] && ok RSR-two-reclaimers-late-one-refuses-after-winner-owns || no RSR-two-reclaimers "arc=$arc brc=$brc claim=$( [ -e "$SELF/state/live/launch.claim" ] && echo present) $(tail -1 "$WORK/rsr2-a.log")"
kill $fakeC 2>/dev/null; wait $fakeC 2>/dev/null
# plain acquisition with no stale claim and a stale reclaim with no competitor both still work; no .stale residue
rm -rf "$SELF/state/live"; reset_logs; runi "$MERC" --select 2 >/dev/null 2>&1; r1=$?; s1="$(cat "$SELF/state/live/session" 2>/dev/null)"
seed_stale; reset_logs; runi "$MERC" --select 2 --session mercury-alternate >/dev/null 2>&1; r2=$?; s2="$(cat "$SELF/state/live/session" 2>/dev/null)"
[ "$r1" -eq 0 ] && [ "$s1" = mercury-mercury ] && [ "$r2" -eq 0 ] && [ "$s2" = mercury-alternate ] && [ -z "$(ls -d "$SELF"/state/live/.stale.* 2>/dev/null)" ] && ok RSR-plain-and-uncontended-stale-reclaim-work || no RSR-plain "r1=$r1 s1=$s1 r2=$r2 s2=$s2 $(ls -a "$SELF/state/live" | tr '\n' ' ')"
rm -f "$H/.local/bin/rm"; rm -rf "$SELF/state/live"

# --- B2: complete session/pane context on a REAL tmux server (private socket), stale globals overridden
if command -v tmux >/dev/null 2>&1; then
  RT="$WORK/rt"; mkdir -p "$RT/home/.local/bin" "$RT/home/.config/mercury" "$RT/tmp" "$RT/cap" "$RT/repo"; RH="$RT/home"; SOCK="$RT/tmux.sock"; REAL_TMUX="$(command -v tmux)"
  printf '#!/bin/sh\nexec %s -S %s -f /dev/null "$@"\n' "$REAL_TMUX" "$SOCK" > "$RH/.local/bin/tmux"; chmod +x "$RH/.local/bin/tmux"
  env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$RH" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
  mkdir -p "$RT/repoB"
  env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$RH" "$ROOT/bin/mercury" add-project Alpha "$RT/repo" >/dev/null 2>&1
  env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$RH" "$ROOT/bin/mercury" add-project Bravo "$RT/repoB" >/dev/null 2>&1
  # captures are published atomically (temp + rename) so a waiter never reads a half-written file
  printf '#!/usr/bin/env bash\ncase " $* " in *" debug prompt-input "*) exit 2;; esac\nn="${MERCURY_AGENT:-live}"; env | grep "^MERCURY_" | LC_ALL=C sort > "%s/.$n.tmp.$$" && mv -f "%s/.$n.tmp.$$" "%s/$n.env"; sleep 60\n' "$RT/cap" "$RT/cap" "$RT/cap" > "$RT/agent"; chmod +x "$RT/agent"
  UNSET_MERCURY="$(compgen -A export 2>/dev/null | grep '^MERCURY_' | sed 's/^/-u /' | tr '\n' ' ')"
  tm() { env $UNSET_MERCURY "$REAL_TMUX" -S "$SOCK" -f /dev/null "$@"; }
  rlaunch() { env $UNSET_MERCURY -u TMUX -u TMUX_PANE LC_ALL=C LANG=C HOME="$RH" USER=tester TMPDIR="$RT/tmp" SHELL=/bin/bash PATH="$RH/.local/bin:$PATH" \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_INIT_BIN="$ROOT/bin/mercury-init" MERCURY_PROJECTS_FILE="$RH/.config/mercury/projects.tsv" \
    MERCURY_CLAUDE_BIN="$RT/agent" MERCURY_CODEX_BIN="$RT/agent" MERCURY_LIVE_BIN="$RT/agent" MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=1 \
    MERCURY_FORENSICS=0 MERCURY_LIVE_POLL_SECONDS=7 "$TEST_SHELL" "$MERC" "$@"; }
  wait_caps() { local w=0; while [ "$w" -lt 200 ]; do [ -f "$RT/cap/claude-code.env" ] && [ -f "$RT/cap/codex.env" ] && [ -f "$RT/cap/live.env" ] && return 0; sleep 0.05; w=$((w+1)); done; return 1; }
  # a pre-existing server holding stale bindings from an older first-contact / import session
  env $UNSET_MERCURY MERCURY_FIRST_CONTACT=1 MERCURY_IMPORT_MODE=1 MERCURY_PROJECT=/stale/repo MERCURY_PROJECT_BRIEF=/stale/brief "$REAL_TMUX" -S "$SOCK" -f /dev/null new-session -d -s unrelated -c "$RT" 'sleep 60'
  rlaunch --select 3 > "$RT/launch-alpha.log" 2>&1; rc=$?
  if [ "$rc" -eq 0 ] && wait_caps; then
    ! grep -q '^MERCURY_FIRST_CONTACT=.' "$RT/cap/claude-code.env" && ! grep -q '^MERCURY_IMPORT_MODE=.' "$RT/cap/claude-code.env" && ! grep -q '^MERCURY_FIRST_CONTACT=.' "$RT/cap/codex.env" && grep -q "^MERCURY_REPO=$RT/repo$" "$RT/cap/claude-code.env" && grep -q "^MERCURY_REPO=$RT/repo$" "$RT/cap/codex.env" && ! grep -Eq "^MERCURY_PROJECT=|^MERCURY_PROJECT_BRIEF=" "$RT/cap/claude-code.env" "$RT/cap/codex.env" && ok RB2-stale-server-modes-do-not-reach-agents || no RB2-agents "$(grep -E 'FIRST_CONTACT|IMPORT_MODE|^MERCURY_PROJECT=' "$RT/cap/claude-code.env" | tr '\n' ' ')"
    grep -q '^MERCURY_FORENSICS=0$' "$RT/cap/live.env" && grep -q '^MERCURY_LIVE_POLL_SECONDS=7$' "$RT/cap/live.env" && grep -q "^MERCURY_LIVE_DIR=$RH/.mercury/projects/alpha/state/live$" "$RT/cap/live.env" && ok RB2-explicit-settings-reach-coordinator || no RB2-settings "$(grep -E 'FORENSICS|POLL|LIVE_DIR' "$RT/cap/live.env" | tr '\n' ' ')"
    tm new-window -d -t '=mercury-alpha' -n ctx "env | grep '^MERCURY_' | LC_ALL=C sort > '$RT/cap/.window.tmp' && mv -f '$RT/cap/.window.tmp' '$RT/cap/window.env'; sleep 5"; w=0; while [ ! -f "$RT/cap/window.env" ] && [ "$w" -lt 100 ]; do sleep 0.05; w=$((w+1)); done
    grep -q "^MERCURY_REPO=$RT/repo$" "$RT/cap/window.env" && ! grep -q '^MERCURY_FIRST_CONTACT=.' "$RT/cap/window.env" && ! grep -q '^MERCURY_IMPORT_MODE=.' "$RT/cap/window.env" && grep -q '^MERCURY_PROJECT_ID=alpha$' "$RT/cap/window.env" && ! grep -Eq "^MERCURY_PROJECT=.|^MERCURY_PROJECT_BRIEF=." "$RT/cap/window.env" && ok RB2-new-window-carries-selected-project-context || no RB2-window "$(grep -E 'PROJECT|FIRST|IMPORT' "$RT/cap/window.env" | tr '\n' ' ')"
    tm show-environment -g | grep -q '^MERCURY_PROJECT=/stale/repo$' && tm show-environment -g | grep -q '^MERCURY_PROJECT_BRIEF=/stale/brief$' && tm show-environment -g | grep -q '^MERCURY_FIRST_CONTACT=1$' && ! tm show-environment -t '=unrelated' 2>/dev/null | grep -q '^MERCURY_' && ok RB2-other-session-and-global-untouched || no RB2-global "$(tm show-environment -g | grep MERCURY_ | tr '\n' ' ')"
    # provisional on the same contaminated server: no stale repo, no stale import flag, first contact intact
    rm -f "$RT/cap"/*.env; rlaunch --select 0 > "$RT/launch-boot.log" 2>&1; rc=$?
    if [ "$rc" -eq 0 ] && wait_caps; then
      ! grep -q '^MERCURY_PROJECT=.' "$RT/cap/claude-code.env" && ! grep -q '^MERCURY_IMPORT_MODE=.' "$RT/cap/claude-code.env" && grep -q '^MERCURY_FIRST_CONTACT=1$' "$RT/cap/claude-code.env" && grep -q '^MERCURY_PROJECT_ID=p-'  "$RT/cap/codex.env" && ok RB2-provisional-on-contaminated-server-clean || no RB2-boot "$(grep -E 'PROJECT|IMPORT|FIRST' "$RT/cap/claude-code.env" | tr '\n' ' ')"
    else no RB2-boot-launch "rc=$rc $(tail -2 "$RT/launch-boot.log")"; fi
  else no RB2-alpha-launch "rc=$rc $(tail -3 "$RT/launch-alpha.log")"; fi
  # RB3b (codex.s1.revalidation.md): A (Alpha, --session shared) gated at its new-session after its has-session
  # check; B (Bravo, --session shared) completes; A resumes into 'duplicate session' and must exit non-zero
  # WITHOUT killing B's session or touching its binding; then an OWNED partial setup is still cleaned up.
  GATE2="$RT/ns-gate"; RESUME2="$RT/ns-resume"; rm -f "$GATE2" "$RESUME2"
  printf '#!/usr/bin/env bash\nif [ "${1:-}" = new-session ] && [ "${MTEST_GATE_FIRST:-}" = 1 ] && [ ! -e "%s" ]; then : > "%s"; end=$((SECONDS+30)); while [ ! -e "%s" ]; do [ "$SECONDS" -lt "$end" ] || exit 92; sleep 0.05; done; fi\nexec %s -S %s -f /dev/null "$@"\n' "$GATE2" "$GATE2" "$RESUME2" "$REAL_TMUX" "$SOCK" > "$RH/.local/bin/tmux"; chmod +x "$RH/.local/bin/tmux"
  rm -rf "$RH/.mercury/projects/alpha/state/live" "$RH/.mercury/projects/bravo/state/live"
  MTEST_GATE_FIRST=1 rlaunch --select 3 --session shared > "$RT/rb3b-loser.log" 2>&1 & la=$!
  w=0; while [ ! -e "$GATE2" ] && kill -0 $la 2>/dev/null && [ "$w" -lt 200 ]; do sleep 0.05; w=$((w+1)); done
  rlaunch --select 4 --session shared > "$RT/rb3b-winner.log" 2>&1; wrc=$?; before=1; tm has-session -t '=shared' 2>/dev/null && before=0
  : > "$RESUME2"; wait $la; lrc=$?; after=1; tm has-session -t '=shared' 2>/dev/null && after=0
  wcollab="$(tm show-environment -t '=shared' MERCURY_COLLAB 2>/dev/null | sed 's/^MERCURY_COLLAB=//')"
  [ -e "$GATE2" ] && [ "$wrc" -eq 0 ] && [ "$before" -eq 0 ] && [ "$lrc" -ne 0 ] && [ "$after" -eq 0 ] && [ "$wcollab" = "$RH/.mercury/projects/bravo" ] && [ ! -e "$RH/.mercury/projects/alpha/state/live/launch.claim" ] && ok RB3b-failed-creation-never-kills-another-owner || no RB3b-cleanup-race "gate=$( [ -e "$GATE2" ] && echo hit || echo MISSED) wrc=$wrc lrc=$lrc before=$before after=$after collab=$wcollab $(tail -1 "$RT/rb3b-loser.log")"
  # an owned partial setup (creation succeeded, a later split failed) is still cleaned up — exact identity only
  printf '#!/usr/bin/env bash\nif [ "${1:-}" = split-window ] && [ "${MTEST_SPLIT_FAIL:-}" = 1 ]; then echo "size missing" >&2; exit 1; fi\nexec %s -S %s -f /dev/null "$@"\n' "$REAL_TMUX" "$SOCK" > "$RH/.local/bin/tmux"; chmod +x "$RH/.local/bin/tmux"
  MTEST_SPLIT_FAIL=1 rlaunch --select 3 --session own-partial > "$RT/rb3b-partial.log" 2>&1; prc=$?; gone=1; tm has-session -t '=own-partial' 2>/dev/null || gone=0
  [ "$prc" -ne 0 ] && [ "$gone" -eq 0 ] && tm has-session -t '=shared' 2>/dev/null && ok RB3b-owned-partial-setup-still-cleaned || no RB3b-owned-partial "prc=$prc gone=$gone $(tail -1 "$RT/rb3b-partial.log")"
  tm kill-server 2>/dev/null; rm -f "$SOCK"
else echo "SKIP RB2 (no tmux on PATH)"; fi

printf '\n== %d passed, %d failed ==\n' "$pass" "$fail"; [ "$fail" -eq 0 ]
