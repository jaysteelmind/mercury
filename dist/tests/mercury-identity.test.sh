#!/usr/bin/env bash
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-18 — protocol_version: 1: record-based operational fixtures
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-11 — protocol_version: 1 (revision 2 after jaiharness.s2.validation.md B1-B4)
# S2 persistent project identity (20260827-project-home-layout S2, continued under 20260909-easy-updates):
# the launcher gives both agents ONE identity line (Claude every turn through `--append-system-prompt`, composed
# AFTER the Operator's own append text and never replacing it; jaiharness, whose CLI has no instruction flag, at
# the head of a private one-line launch prompt <collab>/state/live/launch-prompt.jaiharness that the coordinator
# types, while its pane gets only the Operator's flags + `--cwd <repo>`); the same line reaches the coordinator (LIVE_CMD), the pane
# environments and the headers of wake files / current-task.md / recall packet FILES; `mercury memory`
# delegates; Claude conversations are minted (`--session-id`) and recorded per collab so a native
# `--resume` of a conversation not recorded for this project is refused, as is a jaiharness `--session`; a
# jaiharness question takeover is never typed into by the coordinator; `mercury whoami` reads the mutable
# project record at use time under immutable-binding validation.
# Hermetic: temp HOME, workspaces scaffolded by the real initializer, a tmux SHIM and agent STUBS on the
# tool's own PATH, the coordinator function region sourced like the FSM suites. Never this host's runtime,
# never a real jaiharness CLI.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_IDENTITY_LINE MERCURY_IDENTITY_FLAGS \
  MERCURY_CLAUDE_FLAGS MERCURY_JAIHARNESS_FLAGS MERCURY_CLAUDE_BIN MERCURY_JAIHARNESS_BIN MERCURY_PROJECT_ID
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
MERC="$ROOT/bin/mercury"; LIVE_SRC="${MERCURY_LIVE_SRC:-$ROOT/bin/mercury-live}"
MEM="${MERCURY_MEMORY_BIN:-$ROOT/bin/mercury-memory}"; SESS="$ROOT/bin/mercury-session"
FIXTURES="$ROOT/tests/fixtures"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
case "$TEST_SHELL" in */*) TEST_SHELL="$(cd "$(dirname "$TEST_SHELL")" && pwd)/$(basename "$TEST_SHELL")" ;; esac   # cases below cd elsewhere
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0 skipped=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
skip() { printf 'SKIP %s (%s)\n' "$1" "$2"; skipped=$((skipped+1)); }
H="$WORK/home"; mkdir -p "$H/.config/mercury" "$H/.local/bin" "$WORK/tmp" "$WORK/rA" "$WORK/rB"
REG="$H/.config/mercury/projects.tsv"
# v2 records are the launch authority; explicit legacy bound-helper fixtures remain where tested.
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" MERCURY_SOURCE_ROOT="$ROOT" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
for pair in 'Alpha rA' 'Bravo rB'; do
  set -- $pair
  env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" MERCURY_DISABLE_LOCAL_PROFILE=1 "$ROOT/bin/mercury" add-project "$1" "$WORK/$2" >/dev/null 2>&1
done
: > "$REG"

SELF="$H/.mercury/projects/mercury"   # 2026-09-18 — protocol_version: 1: unified default
TLOG="$WORK/tmux.log"; TENV="$WORK/tmux.env"; TSK="$WORK/sendkeys.log"; CXLOG="$WORK/jaiharness-calls.log"
# tmux shim: records calls, the exported MERCURY_* names at new-session time, and send-keys payloads
cat > "$H/.local/bin/tmux" <<'SHIM'
#!/usr/bin/env bash
printf 'TMUX %s\n' "$*" >> "${MTEST_TMUX_LOG:-/dev/null}"
# Capture the actual startup payload, excluding PATH setup and the return-to-shell footer.
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
case "${1:-}" in
  has-session) exit 1 ;;
  new-session) env | grep '^MERCURY_' | cut -d= -f1 | LC_ALL=C sort > "${MTEST_TMUX_ENV:-/dev/null}"; echo '%0' ;;
  split-window) echo '%1' ;;
  send-keys) if [ "${4:-}" = -l ]; then printf '%s\n' "$5" >> "${MTEST_SK:-/dev/null}"; printf '%s\0' "$5" >> "${MTEST_SK_NUL:-/dev/null}"; fi ;;
  show-environment) exit 1 ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$H/.local/bin/tmux"
# jaiharness stub: the launcher never runs the CLI itself (the pane does, under the tmux shim, which never
# executes it) - except `host stop` for the project's own jai home; any call is logged with its argv, one element
# per line, and its cwd.
mkdir -p "$WORK/stubs"; JAIHARNESS_STUB="$WORK/stubs/jaiharness"
cat > "$JAIHARNESS_STUB" <<'STUB'
#!/usr/bin/env bash
{ printf 'JAIHARNESS %s\n' "$*"; printf 'CWD:%s\n' "$PWD"; for a in "$@"; do printf 'ARG:%s\n' "$a"; done; } >> "${MTEST_JAIHARNESS_LOG:-/dev/null}"
exit 0
STUB
chmod +x "$JAIHARNESS_STUB"
run() { env -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID -u TMUX \
  HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$H/.local/bin:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" \
  MERCURY_INIT_BIN="$ROOT/bin/mercury-init" MERCURY_LIVE_BIN="$ROOT/bin/mercury-live" MERCURY_PROJECTS_FILE="$REG" \
  MERCURY_CLAUDE_BIN="${MERCURY_CLAUDE_BIN:-/bin/true}" MERCURY_JAIHARNESS_BIN="${MERCURY_JAIHARNESS_BIN:-$JAIHARNESS_STUB}" MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 \
  MTEST_TMUX_LOG="$TLOG" MTEST_TMUX_ENV="$TENV" MTEST_SK="$TSK" MTEST_SK_NUL="$TSK.nul" MTEST_JAIHARNESS_LOG="$CXLOG" "$TEST_SHELL" "$@"; }
reset_logs() { : > "$TLOG"; : > "$TENV"; : > "$TSK"; : > "$TSK.nul"; : > "$CXLOG"; }
# NUL-safe decode of pane command N (1 = claude, 2 = jaiharness): the exact argv the pane shell would execute,
# one element per NUL record (newlines are data)
pane_argv0() { local cmd; cmd="$(python3 -c 'import sys; print(open(sys.argv[1],"rb").read().decode().split("\0")[int(sys.argv[2])-1], end="")' "$TSK.nul" "$1")"; cmd="${cmd#*&& env }"; eval "set -- $cmd"; printf '%s\0' "$@"; }
# The pane command is `cd <dir> && env <words...>`; the words are %q-quoted for the pane shell, so evaluate
# them exactly as that shell would and print one argv word per line.
argv_of() { local cmd="$1"; cmd="${cmd#*&& env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
pane_argv() { argv_of "$(sed -n "${1}p" "$TSK")"; }                 # 1 = claude, 2 = jaiharness
live_argv() { local cmd; cmd="$(sed -n '3p' "$TSK")"; cmd="${cmd#env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
word_after() { awk -v f="$1" 'hit{print; exit} $0==f{hit=1}'; }      # FIRST value after a flag word
last_word_after() { awk -v f="$1" 'hit{v=$0; hit=0} $0==f{hit=1} END{print v}'; }   # LAST value (the effective one)
assignment() { awk -v k="$1=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
# Identity assertions below ignore the independently tested trailing credit policy.
without_credit() { sed '/^MERCURY human-only credit:/d'; }
# The jaiharness launch prompt written for the launch whose pane commands were captured (its pane env names LIVE_DIR).
jh_prompt_file() { printf '%s/launch-prompt.jaiharness' "$(pane_argv 2 | assignment MERCURY_LIVE_DIR)"; }
# jh_check WANT_LINE DIR [FLAG...]: prints `ok` or the first mismatch. The jaiharness pane argv after the launcher is
# exactly FLAGS (default `tui`) + `--cwd DIR` (no prompt positional); the launch prompt file is mode 600, ONE line (no
# CR/LF at all), starts with "WANT_LINE " (or carries no identity line when WANT_LINE is empty), the rest is the
# startup prompt - the Claude pane's startup prompt with the agent name swapped, newlines folded to spaces - and the
# human-only credit marker appears exactly once.
cat > "$WORK/jh_check.py" <<'PY'
import sys, os, stat
want, dirp, pf, c_nul, j_nul = sys.argv[1:6]; flags = sys.argv[6:] or ["tui"]
def fail(m): print(m); sys.exit(0)
rd = lambda f: open(f, "rb").read().decode().split("\0")[:-1]
j = rd(j_nul); c = rd(c_nul)
bins = [i for i, x in enumerate(j) if x.endswith("/jaiharness") and "=" not in x]
if not bins: fail("no jaiharness launcher in pane argv")
tail = j[bins[-1]+1:]
# a project jai home not yet adopted adds `--adopt-home`, always before Mercury's trailing `--cwd DIR`
if tail not in (flags + ["--cwd", dirp], flags + ["--adopt-home", "--cwd", dirp]): fail("pane-argv-tail=%r want=%r" % (tail, flags + ["--cwd", dirp]))
if not os.path.isfile(pf): fail("missing launch prompt %s" % pf)
mode = stat.S_IMODE(os.stat(pf).st_mode)
if mode != 0o600: fail("mode=%o" % mode)
text = open(pf, "rb").read().decode()
if "\n" in text or "\r" in text: fail("not one line")
if want:
    if not text.startswith(want + " "): fail("head=%r" % text[:160])
    rest = text[len(want)+1:]
else:
    if "MERCURY identity:" in text: fail("identity present with kill switch")
    rest = text
if not c: fail("no claude pane argv")
exp = c[-1].replace("You are claude-code in the Mercury collaboration.", "You are jaiharness in the Mercury collaboration.", 1).replace("\n", " ").replace("\r", " ")
if not rest.startswith("You are jaiharness in the Mercury collaboration. Read "): fail("startup head=%r" % rest[:120])
if rest != exp: fail("startup prompt differs: got=%r want=%r" % (rest[-120:], exp[-120:]))
n = text.count("MERCURY human-only credit:")
if n != 1: fail("credit-marker-count=%d" % n)
print("ok")
PY
jh_check() { local want="$1" dir="$2"; shift 2
  pane_argv0 1 > "$WORK/c.nul"; pane_argv0 2 > "$WORK/j.nul"
  python3 "$WORK/jh_check.py" "$want" "$dir" "$(jh_prompt_file)" "$WORK/c.nul" "$WORK/j.nul" "$@" 2>&1; }
dry() { run "$MERC" --select "$1" --dry-run 2>/dev/null; }
field() { printf '%s\n' "$1" | awk -v k="$2=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
# The identity line expected for a selection: built from the launcher's own dry-run report (identity == binding).
# Immutable anchors + the record locator; the launch-time name/repo are labelled as such (the record is the
# source of truth at use time — B4).
expected_line() { # DRYRUN-REPORT LAUNCH_ID
  local rep="$1" lid="$2" mode=project name repo pid collab app session record
  [ "$(field "$rep" mercury_self)" = 1 ] && mode=self
  [ "$(field "$rep" first_contact)" = 1 ] && mode=first-contact
  [ "$(field "$rep" import_mode)" = 1 ] && mode=import
  name="$(field "$rep" project_name)"; [ -n "$name" ] || name='(not yet registered)'
  repo="$(field "$rep" jaiharness_dir)"; case "$mode" in first-contact|import) repo='(none)' ;; esac; [ -n "$repo" ] || repo='(none)'
  pid="$(field "$rep" project_id)"; collab="$(field "$rep" collab)"; app="$(field "$rep" app)"; session="$(field "$rep" session)"
  record='(none)'; [ "$pid" != bootstrap ] && [ -f "$collab/project.md" ] && record="$collab/project.md"
  printf 'MERCURY identity: project_id=%s mode=%s collab=%s app=%s session=%s launch_id=%s record=%s launch_name=%s launch_repo=%s - project name and repo come from the record at use time (mercury whoami); read %s/HANDOFF.md before acting; write only your own shards.' \
    "$pid" "$mode" "$collab" "$app" "$session" "$lid" "$record" "$name" "$repo" "$collab"
}
launch_id_of() { pane_argv 1 | assignment MERCURY_LAUNCH_ID; }
UUID_RE='^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'

# Human credit is independent of project identity and task authorization. Inspect
# the exact native argv, including multiline settings and resumed launch prompts.
credit_check() {
  local label="$1" agent="$2" requirement="$3" expected="${4:-}" got
  got="$(pane_argv0 "$agent" | python3 -c '
import sys,json,pathlib,os,stat
a=sys.stdin.buffer.read().decode().split("\0")[:-1]
kind,expected=sys.argv[1:]
def last(flag):
    values=[a[i+1] for i,x in enumerate(a[:-1]) if x==flag]
    return values[-1] if values else ""
def settings():
    v=last("--settings") or "{}"
    return json.loads(v if v.lstrip().startswith("{") else pathlib.Path(v).read_text())
marker="MERCURY human-only credit:"
if kind=="claude":
    s=settings()
    ok=s.get("attribution",{}).get("commit")=="" and s.get("attribution",{}).get("pr")=="" and s.get("attribution",{}).get("sessionUrl") is False
    ok=ok and s.get("env",{}).get("CLAUDE_CODE_SEND_FEEDBACK")=="0" and s.get("env",{}).get("CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY")=="1"
    ok=ok and "DISABLE_FEEDBACK_COMMAND" not in s.get("env",{})
    ok=ok and marker in last("--append-system-prompt") and marker in a[-1]
elif kind=="jaiharness":
    # expected = the launch prompt file: credit exactly once there, never in the pane argv (no prompt positional)
    p=pathlib.Path(expected); text=p.read_text() if p.is_file() else ""
    ok=text.count(marker)==1 and "Continue authorized work" in text and "\n" not in text and p.stat().st_mode & 0o777 == 0o600
    ok=ok and not any(marker in x for x in a) and len(a)>=2 and a[-2]=="--cwd"
elif kind=="fallback":
    ok=marker in a[-1] and "Continue authorized work" in a[-1]
elif kind=="settings":
    s=settings()
    ok=s.get("env",{}).get("CREDIT_FIXTURE")==expected and s.get("permissions",{}).get("allow")==["Read"] and s.get("attribution",{}).get("commit")=="" and s.get("attribution",{}).get("pr")==""
    ok=ok and s.get("env",{}).get("CLAUDE_CODE_SEND_FEEDBACK")=="0" and s.get("env",{}).get("CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY")=="1"
    p=pathlib.Path(last("--settings"))
    ok=ok and p.is_file() and p.stat().st_mode & 0o777 == 0o600 and expected not in last("--settings")
elif kind=="append":
    ok=last("--append-system-prompt").startswith(expected+"\n") and marker in last("--append-system-prompt")
else: raise SystemExit("unknown credit check")
print(ok)
' "$requirement" "$expected" 2>/dev/null)"
  [ "$got" = True ] && ok "credit-$label" || no "credit-$label" "requirement=$requirement result=$got"
}
for sel in 2 3 0 1; do
  reset_logs; run "$MERC" --select "$sel" >"$WORK/credit-launch.out" 2>&1; rc=$?
  [ "$rc" -eq 0 ] && ok "credit-selection-$sel-continues" || no "credit-selection-$sel-continues" "rc=$rc"
  credit_check "selection-$sel-claude" 1 claude
  credit_check "selection-$sel-jaiharness" 2 jaiharness "$(jh_prompt_file)"
done
reset_logs; MERCURY_IDENTITY_FLAGS=0 run "$MERC" --select 3 >"$WORK/credit-off.out" 2>&1
credit_check identity-off-claude 1 claude
credit_check identity-off-jaiharness 2 jaiharness "$(jh_prompt_file)"
settings=$'{"env":{"CLAUDE_CODE_SEND_FEEDBACK":"1","CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY":"0","CREDIT_FIXTURE":"literal $HOME `command`\\nline café"},"permissions":{"allow":["Read"]},"attribution":{"commit":"AI credit","pr":"AI footer"}}'
printf '%s\n' "$settings" > "$WORK/rA/credit settings.json"
for flags in "--settings '$settings'" '--settings "credit settings.json"' '--settings="credit settings.json"'; do
  reset_logs; MERCURY_CLAUDE_FLAGS="$flags --append-system-prompt KEEP" run "$MERC" --select 3 >"$WORK/credit-settings.out" 2>&1; rc=$?
  [ "$rc" -eq 0 ] && ok credit-settings-continues || no credit-settings-continues "rc=$rc"
  credit_check settings-preserved 1 settings $'literal $HOME `command`\nline café'
  credit_check user-append-preserved 1 append KEEP
done
cmp -s "$WORK/rA/credit settings.json" <(printf '%s\n' "$settings") && ok credit-original-settings-unchanged || no credit-original-settings-unchanged
reset_logs; MERCURY_CLAUDE_FLAGS='--settings missing-fixture.json' run "$MERC" --select 3 >"$WORK/credit-missing.out" 2>&1; rc=$?
{ [ "$rc" -eq 0 ] && grep -q 'preserving existing settings and continuing' "$WORK/credit-missing.out"; } && ok credit-settings-merge-failure-not-a-new-launch-gate || no credit-settings-merge-failure-not-a-new-launch-gate
credit_check settings-merge-failure-policy 1 fallback
reset_logs; MERCURY_CLAUDE_FLAGS='--name "--settings=not-a-setting"' run "$MERC" --select 3 >/dev/null 2>&1
credit_check option-value-is-data 1 claude
mint="$(pane_argv 1 | word_after --session-id)"
reset_logs; MERCURY_CLAUDE_FLAGS="--resume $mint" run "$MERC" --select 3 >"$WORK/credit-resume.out" 2>&1; rc=$?
[ "$rc" -eq 0 ] && ok credit-resume-continues || no credit-resume-continues "rc=$rc"
credit_check resume-claude 1 claude
credit_check resume-current-prompt 1 fallback
# Old collaboration-local docs can still be selected. Current launch instructions
# must explicitly supersede their agent signatures without editing those records.
printf 'Legacy fixture: stamp every write with your agent name.\n' > "$H/.mercury/projects/alpha/STARTUP.md"
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1
credit_check legacy-doc-claude 1 claude
credit_check legacy-doc-jaiharness 2 jaiharness "$(jh_prompt_file)"
rm "$H/.mercury/projects/alpha/STARTUP.md"
docs="$(python3 - "$ROOT" <<'PY'
from pathlib import Path
import sys
r=Path(sys.argv[1]); paths=[r/'templates/workspace/generic'/n for n in ['STARTUP.md','PROTOCOL.md']]
paths += [r/n for n in ['STARTUP.md','PROTOCOL.md'] if (r/n).is_file()]
for p in paths:
 s=p.read_text()
 if 'Human-only credit' not in s or 'Use that name in every file' in s or 'Stamp every write' in s or '"<your-agent-name>:"' in s: print(p)
PY
)"
[ -z "$docs" ] && ok credit-docs-human-only || no credit-docs-human-only "$docs"
signatures="$(python3 - "$ROOT" <<'PY'
from pathlib import Path
import sys,re
r=Path(sys.argv[1]); paths=[]
for d in ['bin','templates','tests','packaging']:
 paths.extend(p for p in (r/d).rglob('*') if p.is_file() and 'older-initializers' not in p.parts)
paths.extend(r/n for n in ['install.sh','STARTUP.md','PROTOCOL.md','README.md'] if (r/n).is_file())
signature=re.compile(r'(?:jaiharness|claude-code)\s*(?:—|-|at)\s*20\d\d-\d\d-\d\d|author:\s*(?:jaiharness|claude-code)',re.I)
for p in paths:
 try: lines=p.read_text().splitlines()
 except UnicodeError: continue
 for i,line in enumerate(lines,1):
  if line.lstrip().startswith(('#','<!--')) and signature.search(line): print(f'{p}:{i}')
  if p.suffix=='.md' and re.match(r'author:\s*(?:jaiharness|claude-code)\s*$',line,re.I): print(f'{p}:{i}')
PY
)"
[ -z "$signatures" ] && ok credit-no-maintained-product-signatures || no credit-no-maintained-product-signatures "$signatures"
if [ "${MERCURY_CREDIT_TEST_ONLY:-0}" = 1 ]; then
  printf '\ncredit: %d passed, %d failed\n' "$pass" "$fail"
  [ "$fail" -eq 0 ]; exit $?
fi

# ---- S2-1: both pane commands carry the identity line; the line equals the binding; LIVE_CMD + panes carry it ----
for sel in 2 3 0 1; do
  case "$sel" in 2) tag=self ;; 3) tag=project ;; 0) tag=first-contact ;; 1) tag=import ;; esac
  export MERCURY_PROJECT_LABEL="identity-$tag"
  rep="$(dry "$sel")"; reset_logs; run "$MERC" --select "$sel" >"$WORK/launch.out" 2>&1; rc=$?
  if [ "$rc" -ne 0 ] || [ "$(wc -l < "$TSK")" -lt 3 ]; then no "S2-1-$tag-launch" "rc=$rc $(tail -n 2 "$WORK/launch.out" | tr '\n' ' ')"; continue; fi
  want="$(expected_line "$rep" "$(launch_id_of)")"
  cl="$(pane_argv 1 | last_word_after --append-system-prompt)"
  [ "$cl" = "$want" ] && ok "S2-1-$tag-claude-append-system-prompt" || no "S2-1-$tag-claude-append-system-prompt" "got=[$cl] want=[$want]"
  jh="$(jh_check "$want" "$(field "$rep" jaiharness_dir)")"
  [ "$jh" = ok ] && ok "S2-1-$tag-jaiharness-cwd-and-launch-prompt" || no "S2-1-$tag-jaiharness-cwd-and-launch-prompt" "$jh"
  [ "$(live_argv | assignment MERCURY_IDENTITY_LINE)" = "$want" ] && ok "S2-1-$tag-live-cmd-carries-line" || no "S2-1-$tag-live-cmd-carries-line" "$(sed -n 3p "$TSK" | cut -c1-200)"
  { [ "$(pane_argv 1 | assignment MERCURY_IDENTITY_LINE)" = "$want" ] && [ "$(pane_argv 2 | assignment MERCURY_IDENTITY_LINE)" = "$want" ]; } \
    && ok "S2-1-$tag-pane-env-carries-line" || no "S2-1-$tag-pane-env-carries-line"
  { [ "$(pane_argv 1 | assignment MERCURY_PROJECT_ID)" = "$(field "$rep" project_id)" ] && [ "$(pane_argv 1 | assignment MERCURY_SESSION)" = "$(field "$rep" session)" ]; } \
    && ok "S2-1-$tag-line-matches-binding" || no "S2-1-$tag-line-matches-binding"
done
unset MERCURY_PROJECT_LABEL
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1
! grep '^JAIHARNESS ' "$CXLOG" | grep -vqx 'JAIHARNESS host stop' && [ -s "$TSK" ] && ok S2-1-launcher-never-runs-jaiharness-itself || no S2-1-launcher-never-runs-jaiharness-itself "$(head -n 3 "$CXLOG")"
reset_logs; MERCURY_IDENTITY_LINE='STALE inherited line' run "$MERC" --select 3 >/dev/null 2>&1
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
{ [ "$(pane_argv 1 | last_word_after --append-system-prompt)" = "$want" ] && ! grep -q 'STALE inherited' "$TSK" && ! grep -q '^MERCURY_IDENTITY_LINE$' "$TENV"; } \
  && ok S2-1-inherited-line-never-leaks || no S2-1-inherited-line-never-leaks "$(grep -c STALE "$TSK") stale; env: $(tr '\n' ' ' < "$TENV")"

# ---- S2-2: kill switch; explicit autonomy-flag overrides keep the identity; the launch phrase is intact ----
reset_logs; MERCURY_IDENTITY_FLAGS=0 run "$MERC" --select 3 >/dev/null 2>&1
jh="$(jh_check "" "$(field "$(dry 3)" jaiharness_dir)")"
{ ! pane_argv 1 | grep -q '^MERCURY identity:'; } && [ "$jh" = ok ] \
  && ok S2-2-kill-switch-removes-identity-only || no S2-2-kill-switch-removes-identity-only "$jh"
[ "$(live_argv | assignment MERCURY_IDENTITY_LINE)" = "" ] && ok S2-2-kill-switch-empty-live-line || no S2-2-kill-switch-empty-live-line
reset_logs; MERCURY_CLAUDE_FLAGS='--model fixture-model' MERCURY_JAIHARNESS_FLAGS='tui --model fixture-model' run "$MERC" --select 3 >/dev/null 2>&1
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
{ pane_argv 1 | grep -q '^--model$' && [ "$(pane_argv 1 | last_word_after --append-system-prompt)" = "$want" ] && ! pane_argv 1 | grep -q 'dangerously-skip-permissions'; } \
  && ok S2-2-claude-override-keeps-identity || no S2-2-claude-override-keeps-identity "$(sed -n 1p "$TSK" | cut -c1-220)"
jh="$(jh_check "$want" "$(field "$rep" jaiharness_dir)" tui --model fixture-model)"
[ "$jh" = ok ] && ok S2-2-jaiharness-override-keeps-identity || no S2-2-jaiharness-override-keeps-identity "$jh"
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
lastc="$(pane_argv 1 | tail -n 1)"; lastx="$(cat "$(jh_prompt_file)" 2>/dev/null)"; lastx="${lastx#"$want "}"
case "$lastc" in "You are claude-code in the Mercury collaboration. Read "*" in full and follow it before doing anything else."*) c_ok=1 ;; *) c_ok=0 ;; esac
case "$lastx" in "You are jaiharness in the Mercury collaboration. Read "*" in full and follow it before doing anything else."*) x_ok=1 ;; *) x_ok=0 ;; esac
[ "$(pane_argv 2 | tail -n 1)" = "$(field "$rep" jaiharness_dir)" ] || x_ok=0   # no prompt positional in the pane argv
[ "$c_ok" = 1 ] && [ "$x_ok" = 1 ] && ok S2-2-launch-phrase-intact-and-last || no S2-2-launch-phrase-intact-and-last "claude=[$lastc] jaiharness=[$(printf '%s' "$lastx" | cut -c1-160)]"

# ---- S2-3: the Operator's own Claude instructions are preserved and Mercury's line is appended ONCE ----
# (B1) the Operator's own --append-system-prompt for Claude is preserved the same way
reset_logs; MERCURY_CLAUDE_FLAGS='--append-system-prompt USER-APPEND' run "$MERC" --select 3 >/dev/null 2>&1
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
# the composed value spans two lines, so decode the LAST %q-quoted flag word of the pane command itself
lastword="$(sed -n 1p "$TSK" | grep -o -- "--append-system-prompt \$'[^']*'" | tail -n 1 | sed 's/^--append-system-prompt //')"
val=""; eval "val=$lastword" 2>/dev/null
[ "$(printf '%s\n' "$val" | without_credit)" = "USER-APPEND"$'\n'"$want" ] && ok S2-3-claude-user-append-preserved || no S2-3-claude-user-append-preserved "last=[$(printf '%s' "$lastword" | cut -c1-100)]"

# ---- S2-4: headers in wake files / current-task.md / the recall packet FILE (coordinator region sourced) ----
LINE='MERCURY identity: project_id=p-fixture mode=project collab=X app=Z session=mercury-alpha launch_id=l-1 record=(none) launch_name=Alpha launch_repo=Y - project name and repo come from the record at use time (mercury whoami); read X/HANDOFF.md before acting; write only your own shards.'
FUNCS="$WORK/live-functions.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" | sed 's/^set -euo pipefail/# neutralized for hermetic sourcing/' > "$FUNCS"
hdr_out="$( cd "$WORK" && env -i HOME="$H" PATH="$PATH" MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live" \
  MERCURY_MEMORY_BIN="$MEM" MERCURY_MEMORY_RECALL_ON_TASK=1 MERCURY_IDENTITY_LINE="$LINE" bash -c '
    set -u; source "$1" >/dev/null 2>&1; mkdir -p "$LIVE_DIR" "$COLLAB/state/inbox/jaiharness"
    m_emit() { :; }
    f="$(write_inbox_prompt_file jaiharness fixture-label "wake body" handoff -)"; printf "INBOX %s\n" "$f"
    printf "task_id: fx\nfrom: claude-code\nto: jaiharness\nstatus: ready\nupdated: 2026-01-01T00:00:00Z\n" > "$COLLAB/HANDOFF.md"
    c="$(write_task_brief claude-code jaiharness "fixture summary" presence 0 1:2)"; printf "TASK %s\n" "$c"
  ' _ "$FUNCS" 2>&1)"
inbox="$(printf '%s\n' "$hdr_out" | sed -n 's/^INBOX //p')"; task="$(printf '%s\n' "$hdr_out" | sed -n 's/^TASK //p')"
{ [ -f "$inbox" ] && grep -Fxq "identity: $LINE" "$inbox" && grep -q '^## Instruction$' "$inbox"; } && ok S2-4-wake-file-carries-identity-header || no S2-4-wake-file-carries-identity-header "$hdr_out"
{ [ -f "$task" ] && grep -Fxq "identity: $LINE" "$task" && grep -q '^## Shared Objective$' "$task"; } && ok S2-4-current-task-carries-identity-header || no S2-4-current-task-carries-identity-header "$(head -n 20 "$task" 2>/dev/null)"
pkt="$(sed -n 's/^recall_packet: //p' "$task" 2>/dev/null)"
{ [ -n "$pkt" ] && [ -f "$pkt" ] && grep -Fxq "identity: $LINE" "$pkt"; } && ok S2-4-recall-packet-file-carries-identity || no S2-4-recall-packet-file-carries-identity "packet=[$pkt]"
mout="$(MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_IDENTITY_LINE="$LINE" "$MEM" recall --packet --limit 2 'fixture' 2>/dev/null)"
last="$(printf '%s\n' "$mout" | tail -n 1)"
{ [ -f "$last" ] && grep -Fxq "identity: $LINE" "$last" && ! printf '%s\n' "$mout" | grep -q '^identity:'; } && ok S2-4-memory-stdout-last-line-is-path || no S2-4-memory-stdout-last-line-is-path "$(printf '%s' "$mout" | tail -n 3)"
hdr2="$( cd "$WORK" && env -i HOME="$H" PATH="$PATH" MERCURY_HOME="$H/.mercury/projects/bravo" MERCURY_COLLAB="$H/.mercury/projects/bravo" MERCURY_LIVE_DIR="$WORK/live2" MERCURY_MEMORY_RECALL_ON_TASK=0 bash -c '
    set -u; source "$1" >/dev/null 2>&1; mkdir -p "$LIVE_DIR"; m_emit() { :; }
    f="$(write_inbox_prompt_file jaiharness l "b" handoff -)"; grep -c "^identity:" "$f"' _ "$FUNCS" 2>&1)"
[ "$hdr2" = 0 ] && ok S2-4-no-env-no-header || no S2-4-no-env-no-header "$hdr2"

# ---- S2-7: `mercury memory <verb>` delegates to the app tree's mercury-memory (T30e route pin) ----
FAKEAPP="$WORK/fakeapp"; mkdir -p "$FAKEAPP/bin"
printf '#!/usr/bin/env bash\nprintf "ARM_ROUTED mercury-memory %%s\\n" "$*"\n' > "$FAKEAPP/bin/mercury-memory"; chmod +x "$FAKEAPP/bin/mercury-memory"
mem_ok=1; mem_out=""
for spec in "memory recall fixture|recall fixture" "memory verify|verify" "memory index|index"; do
  cmd="${spec%%|*}"; want="${spec#*|}"
  # shellcheck disable=SC2086
  aout="$(env -u MERCURY_PROJECT -u MERCURY_REPO HOME="$H" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$FAKEAPP" MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" "$TEST_SHELL" "$MERC" $cmd 2>&1)"
  printf '%s\n' "$aout" | grep -q "^ARM_ROUTED mercury-memory $want$" || { mem_ok=0; mem_out="$mem_out [$cmd -> $(printf '%s' "$aout" | head -1)]"; }
done
[ "$mem_ok" = 1 ] && ok S2-7-memory-arm-routes-to-app-tree || no S2-7-memory-arm-routes-to-app-tree "$mem_out"

# ---- S2-9a: Mercury archive restore (Tier A) refuses another project id / collab unless --rebind ----
SENV=(HOME="$H" MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live9" MERCURY_DOCTOR_BIN=/bin/true MERCURY_MEMORY_BIN="$MEM")
mkdir -p "$WORK/live9"; printf 'task_id: fx9\nfrom: claude-code\nto: jaiharness\nstatus: ready\nupdated: 2026-01-01T00:00:00Z\n' > "$H/.mercury/projects/alpha/HANDOFF.md"
aout="$(env "${SENV[@]}" MERCURY_PROJECT_ID=p-alpha "$TEST_SHELL" "$SESS" archive --name guard 2>&1)"; rc=$?
sid="$(ls -1 "$H/.mercury/projects/alpha/sessions" 2>/dev/null | grep -- '-guard$' | head -n 1)"; man="$H/.mercury/projects/alpha/sessions/$sid/manifest.md"
{ [ "$rc" -eq 0 ] && [ -f "$man" ] && grep -q '^project_id: p-alpha$' "$man" && grep -q "^collab: $H/.mercury/projects/alpha$" "$man"; } \
  && ok S2-9a-archive-records-project-id-and-collab || no S2-9a-archive-records-project-id-and-collab "rc=$rc sid=[$sid]"
if [ -n "$sid" ]; then
  printf 'task_id: fx9b\nfrom: claude-code\nto: jaiharness\nstatus: ready\nupdated: 2026-01-01T00:00:00Z\n' > "$H/.mercury/projects/alpha/HANDOFF.md"
  env "${SENV[@]}" MERCURY_PROJECT_ID=p-alpha "$TEST_SHELL" "$SESS" --dry-run restore "$sid" >/dev/null 2>&1; rc_same=$?
  out_other="$(env "${SENV[@]}" MERCURY_PROJECT_ID=p-other "$TEST_SHELL" "$SESS" --dry-run restore "$sid" 2>&1)"; rc_other=$?
  env "${SENV[@]}" MERCURY_PROJECT_ID=p-other "$TEST_SHELL" "$SESS" --dry-run restore "$sid" --rebind >/dev/null 2>&1; rc_rebind=$?
  [ "$rc_same" -eq 0 ] && ok S2-9a-restore-same-project-proceeds || no S2-9a-restore-same-project-proceeds "rc=$rc_same"
  { [ "$rc_other" -eq 2 ] && printf '%s' "$out_other" | grep -q 'p-alpha' && printf '%s' "$out_other" | grep -q 'p-other'; } \
    && ok S2-9a-restore-other-project-refused || no S2-9a-restore-other-project-refused "rc=$rc_other"
  [ "$rc_rebind" -eq 0 ] && ok S2-9a-restore-explicit-rebind-proceeds || no S2-9a-restore-explicit-rebind-proceeds "rc=$rc_rebind"
  before="$(cat "$H/.mercury/projects/alpha/HANDOFF.md")"
  out_arm="$(env -u MERCURY_PROJECT -u MERCURY_REPO HOME="$H" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" \
    MERCURY_LIVE_DIR="$WORK/live9" MERCURY_DOCTOR_BIN=/bin/true MERCURY_PROJECT_ID=p-other "$TEST_SHELL" "$MERC" resume "$sid" 2>&1)"; rc_arm=$?
  { [ "$rc_arm" -eq 2 ] && printf '%s' "$out_arm" | grep -q 'p-alpha' && printf '%s' "$out_arm" | grep -q 'p-other' && [ "$(cat "$H/.mercury/projects/alpha/HANDOFF.md")" = "$before" ]; } \
    && ok S2-9a-launcher-resume-arm-passes-project-id || no S2-9a-launcher-resume-arm-passes-project-id "rc=$rc_arm"
  sed -i.bak '/^project_id:/d' "$man" && rm -f "$man.bak"
  env "${SENV[@]}" MERCURY_PROJECT_ID=p-other "$TEST_SHELL" "$SESS" --dry-run restore "$sid" >/dev/null 2>&1; rc_legacy=$?
  [ "$rc_legacy" -eq 0 ] && ok S2-9a-legacy-archive-without-id-restores || no S2-9a-legacy-archive-without-id-restores "rc=$rc_legacy"
fi

# ---- S2-9b (B2): NATIVE Claude conversations are minted and recorded; a native --resume is guarded at the launcher ----
CONV="$H/.mercury/projects/alpha/state/conversations.tsv"
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1; rep="$(dry 3)"; pid="$(field "$rep" project_id)"
mint="$(pane_argv 1 | word_after --session-id)"; lid="$(launch_id_of)"
{ printf '%s' "$mint" | grep -Eq "$UUID_RE" && [ -f "$CONV" ] && awk -F'\t' -v i="$mint" -v p="$pid" -v c="$H/.mercury/projects/alpha" -v l="$lid" '$1==i && $2=="claude-code" && $3==p && $4==c && $5==l {f=1} END{exit f?0:1}' "$CONV"; } \
  && ok S2-9b-claude-conversation-minted-and-recorded || no S2-9b-claude-conversation-minted-and-recorded "mint=[$mint] $(cat "$CONV" 2>/dev/null | tail -n 2)"
{ ! pane_argv 2 | grep -q '^--session-id$'; } && ok S2-9b-jaiharness-pane-not-given-claude-flag || no S2-9b-jaiharness-pane-not-given-claude-flag
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1; mint2="$(pane_argv 1 | word_after --session-id)"
[ -n "$mint2" ] && [ "$mint2" != "$mint" ] && ok S2-9b-every-launch-mints-a-new-conversation || no S2-9b-every-launch-mints-a-new-conversation "$mint / $mint2"
# same project: a recorded conversation resumes (no second mint; the resume flag is forwarded)
reset_logs; MERCURY_CLAUDE_FLAGS="--resume $mint" run "$MERC" --select 3 >"$WORK/rs1.out" 2>&1; rc=$?
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | word_after --resume)" = "$mint" ] && ! pane_argv 1 | grep -q '^--session-id$'; } \
  && ok S2-9b-resume-recorded-same-project-proceeds || no S2-9b-resume-recorded-same-project-proceeds "rc=$rc $(tail -n 2 "$WORK/rs1.out" | tr '\n' ' ')"
# different project: a conversation minted for Bravo (cB) is not recorded for Alpha -> refused before any tmux work
reset_logs; run "$MERC" --select 4 >/dev/null 2>&1; mintB="$(pane_argv 1 | word_after --session-id)"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $mintB" run "$MERC" --select 3 2>&1)"; rc=$?
{ [ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -q "$mintB" && printf '%s' "$out" | grep -qi 'not recorded'; } \
  && ok S2-9b-resume-other-project-refused-before-tmux || no S2-9b-resume-other-project-refused-before-tmux "rc=$rc tmux=$(wc -l < "$TLOG") $(printf '%s' "$out" | tail -n 2 | tr '\n' ' ')"
# unknown id, interactive picker, --continue/-c, and a jaiharness --session: refused; legacy collab without records: refused
for spec in "unknown|--resume 11111111-2222-4333-8444-555555555555" "picker|--resume" "picker-short|-r" "continue|--continue" "continue-short|-c"; do
  reset_logs; out="$(MERCURY_CLAUDE_FLAGS="${spec#*|}" run "$MERC" --select 3 2>&1)"; rc=$?
  [ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && ok "S2-9b-native-resume-${spec%%|*}-refused" || no "S2-9b-native-resume-${spec%%|*}-refused" "rc=$rc tmux=$(wc -l < "$TLOG") $(printf '%s' "$out" | tail -n 1)"
done
reset_logs; out="$(MERCURY_JAIHARNESS_FLAGS='--session abc' run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -qi 'jaiharness' && printf '%s' "$out" | grep -q -- "'--session'" && ok S2-9b-jaiharness-native-session-refused || no S2-9b-jaiharness-native-session-refused "rc=$rc $(printf '%s' "$out" | tail -n 1)"
mv "$CONV" "$CONV.parked"; reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $mint" run "$MERC" --select 3 2>&1)"; rc=$?; mv "$CONV.parked" "$CONV"
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -qi 'not recorded' && ok S2-9b-legacy-collab-without-records-refused || no S2-9b-legacy-collab-without-records-refused "rc=$rc"
# an Operator-supplied --session-id is honoured and recorded (no second mint); the kill switch does not disable provenance
U="0f0f0f0f-1111-4222-8333-444444444444"; reset_logs; run_out="$(MERCURY_CLAUDE_FLAGS="--session-id $U" run "$MERC" --select 3 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | grep -c '^--session-id$')" = 1 ] && [ "$(pane_argv 1 | word_after --session-id)" = "$U" ] && grep -q "^$U	claude-code	$pid	" "$CONV"; } \
  && ok S2-9b-operator-session-id-honoured-and-recorded || no S2-9b-operator-session-id-honoured-and-recorded "rc=$rc ids=$(pane_argv 1 | grep -A1 '^--session-id$' | tr '\n' ' ')"
reset_logs; MERCURY_IDENTITY_FLAGS=0 run "$MERC" --select 3 >/dev/null 2>&1
pane_argv 1 | word_after --session-id | grep -Eq "$UUID_RE" && ok S2-9b-kill-switch-keeps-provenance-mint || no S2-9b-kill-switch-keeps-provenance-mint
reset_logs; out="$(MERCURY_IDENTITY_FLAGS=0 MERCURY_CLAUDE_FLAGS="--resume $mintB" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && ok S2-9b-kill-switch-keeps-resume-guard || no S2-9b-kill-switch-keeps-resume-guard "rc=$rc"

# ---- S2-11 (B3): the coordinator never types into a jaiharness question takeover; a ready CLI is dispatched ----
DIALOG="$FIXTURES/jaiharness-tui-answer-needed-90.ansi"; READY_SCREEN="$FIXTURES/jaiharness-tui-idle-90.ansi"
if [ -f "$DIALOG" ]; then
  gate_out="$( cd "$WORK" && env -i HOME="$H" PATH="$PATH" MERCURY_HOME="$H/.mercury/projects/bravo" MERCURY_COLLAB="$H/.mercury/projects/bravo" MERCURY_LIVE_DIR="$WORK/live11" \
    MTEST_DIALOG="$DIALOG" MTEST_READY="$READY_SCREEN" bash -c '
      set -u; source "$1" >/dev/null 2>&1; mkdir -p "$LIVE_DIR" "$COLLAB/state"
      CAPTURE="$MTEST_DIALOG"; SENDLOG="$COLLAB/state/sends"
      # 2026-09-23 — protocol_version: 1: fixture exposes a normal-input pane.
      tmux() { case "$1" in display-message) printf "0\n";; capture-pane) cat "$CAPTURE";; send-keys) printf "%s\n" "$*" >> "$SENDLOG";; *) :;; esac; }
      resolve_agent_pane() { printf "fixture-pane\n"; }
      reserve_auto_send() { return 0; }
      submit_text_to_agent() { printf "SUBMIT %s\n" "$*" >> "$SENDLOG"; }
      ensure_jaiharness_generated_prompt_submitted() { return 0; }
      m_emit() { :; }
      HANDOFF_AUTO_INPUT=1; PRESENCE_AUTO_INPUT=1; PEER_AUTO_INPUT=1; PRESENCE_TRIGGER_AUTO_INPUT=1; AUTO_INPUT=1; JAIHARNESS_SUBMIT_VERIFY_SECONDS=0
      pane_ready_for_auto_input fixture-pane jaiharness; printf "ready=%s\n" "$?"
      pane_looks_busy fixture-pane jaiharness; printf "busy=%s\n" "$?"
      for transport in handoff presence presence-trigger peer default; do
        : > "$SENDLOG"; send_prompt_to_agent jaiharness "fixture payload" gate-review test-cap - "$transport" >/dev/null 2>&1; rc=$?
        printf "dialog transport=%s rc=%s sends=%s\n" "$transport" "$rc" "$(wc -l < "$SENDLOG" | tr -d " ")"
      done
      CAPTURE="$MTEST_READY"; : > "$SENDLOG"
      send_prompt_to_agent jaiharness "fixture payload" gate-review test-cap - handoff >/dev/null 2>&1; rc=$?
      printf "ready-control rc=%s sends=%s\n" "$rc" "$(wc -l < "$SENDLOG" | tr -d " ")"
    ' _ "$FUNCS" 2>&1)"
  printf '%s\n' "$gate_out" | grep -q '^ready=1$' && printf '%s\n' "$gate_out" | grep -q '^busy=0$' && ok S2-11-question-takeover-not-ready-and-busy || no S2-11-question-takeover-not-ready-and-busy "$(printf '%s' "$gate_out" | head -n 2 | tr '\n' ' ')"
  { printf '%s\n' "$gate_out" | grep -q '^dialog transport=handoff rc=2 sends=0$' &&
    [ "$(printf '%s\n' "$gate_out" | grep -Ec '^dialog transport=(presence|presence-trigger|peer|default) rc=5 sends=0$')" = 4 ]; } && ok S2-11-no-transport-types-into-question-takeover || no S2-11-no-transport-types-into-question-takeover "$(printf '%s' "$gate_out" | grep '^dialog' | tr '\n' ' ')"
  printf '%s\n' "$gate_out" | grep -q '^ready-control rc=0 sends=2$' && ok S2-11-ready-prompt-control-dispatches || no S2-11-ready-prompt-control-dispatches "$(printf '%s' "$gate_out" | grep 'ready-control')"
else
  no S2-11-fixture-present "missing $DIALOG"
fi

# Legacy bound-session diagnostics remain readable even though new launches require migration.
LEG="$WORK/legacy-bound"; mkdir -p "$LEG"
printf 'protocol_version: 1\nproject_name: Historical\nrepo_dir: %s\ncollab_dir: %s\n\n# Historical record\n' "$WORK/rA" "$LEG" > "$LEG/project.md"
out="$(env -u MERCURY_FIRST_CONTACT -u MERCURY_IMPORT_MODE -u MERCURY_SELF HOME="$H" MERCURY_AGENT=jaiharness MERCURY_HOME="$LEG" MERCURY_COLLAB="$LEG" MERCURY_PROJECT_ID=historical MERCURY_PROJECT_NAME=LaunchName MERCURY_REPO="$WORK/rA" "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q '^record_source=record-legacy$' && printf '%s' "$out" | grep -q '^project_name=Historical$' && ok S2-12-legacy-bound-record-remains-readable || no S2-12-legacy-bound-record-remains-readable "rc=$rc $out"

# ---- S2-12 (B4): `mercury whoami` reads the mutable project record at use time under immutable-binding validation ----
mkdir -p "$WORK/rFresh1" "$WORK/rFresh2"
run "$MERC" add-project Original "$WORK/rFresh1" >"$WORK/reg.out" 2>&1; rc=$?
REC="$H/.mercury/projects/original/project.md"
if [ "$rc" -eq 0 ] && [ -f "$REC" ]; then
  wenv=(MERCURY_AGENT=jaiharness MERCURY_HOME="$H/.mercury" MERCURY_COLLAB="$H/.mercury/projects/original" MERCURY_PROJECT="$WORK/rFresh1" MERCURY_REPO="$WORK/rFresh1" MERCURY_PROJECT_NAME=Original MERCURY_PROJECT_ID=original MERCURY_IDENTITY_LINE=LINE)
  wrun() { env -u MERCURY_SESSION HOME="$H" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_SOURCE_ROOT="$ROOT" "${wenv[@]}" "$TEST_SHELL" "$MERC" whoami; }
  out="$(wrun 2>&1)"; rc=$?
  { [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q '^project_name=Original$' && printf '%s\n' "$out" | grep -q "^repo=$WORK/rFresh1$" && printf '%s\n' "$out" | grep -q "^record=$REC$" && printf '%s\n' "$out" | grep -q '^record_source=record$'; } \
    && ok S2-12-whoami-reads-fresh-record || no S2-12-whoami-reads-fresh-record "rc=$rc $(printf '%s' "$out" | grep -E '^(project_name|repo|record|record_source)=' | tr '\n' ' ')"
  sed -i.bak "s/^project_name:.*/project_name: Renamed/; s|^repo_dir:.*|repo_dir: $WORK/rFresh2|" "$REC" && rm -f "$REC.bak"
  out="$(wrun 2>&1)"; rc=$?
  { [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q '^project_name=Renamed$' && printf '%s\n' "$out" | grep -q "^repo=$WORK/rFresh2$" && printf '%s\n' "$out" | grep -q '^record_source=record$' && printf '%s\n' "$out" | grep -q '^identity=LINE$'; } \
    && ok S2-12-whoami-reflects-mutable-record-fields || no S2-12-whoami-reflects-mutable-record-fields "rc=$rc $(printf '%s' "$out" | grep -E '^(project_name|repo|record_source)=' | tr '\n' ' ')"
  mkdir -p "$H/rel/repo"
  # a $HOME-portable locator is expanded
  sed -i.bak 's|^repo_dir:.*|repo_dir: $HOME/rel/repo|' "$REC" && rm -f "$REC.bak"
  out="$(wrun 2>&1)"
  printf '%s\n' "$out" | grep -q "^repo=$H/rel/repo$" && ok S2-12-whoami-expands-home-locator || no S2-12-whoami-expands-home-locator "$(printf '%s' "$out" | grep '^repo=')"
  # immutable binding validation: a record for ANOTHER project id in this collab is a conflict (fail closed)
  sed -i.bak 's/^project_id:.*/project_id: someone-else/' "$REC" && rm -f "$REC.bak"
  out="$(wrun 2>&1)"; rc=$?
  { [ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'someone-else' && printf '%s' "$out" | grep -q 'original'; } && ok S2-12-whoami-record-id-conflict-fails-closed || no S2-12-whoami-record-id-conflict-fails-closed "rc=$rc $(printf '%s' "$out" | tail -n 1)"
  # An incomplete or missing v2 record never falls back to inherited launch values.
  cp "$REC" "$REC.saved"
  sed -i.bak '/^project_id:/d' "$REC" && rm -f "$REC.bak"
  out="$(wrun 2>&1)"; rc=$?
  [ "$rc" -eq 2 ] && ok S2-12-whoami-incomplete-record-refused || no S2-12-whoami-incomplete-record-refused "$out"
  mv "$REC" "$REC.parked"; out="$(wrun 2>&1)"; rc=$?; mv "$REC.parked" "$REC"
  [ "$rc" -eq 2 ] && ok S2-12-whoami-missing-record-refused || no S2-12-whoami-missing-record-refused "$out"
  mv "$REC.saved" "$REC"; sed -i.bak 's/^project_id:.*/project_id: original/' "$REC"; rm -f "$REC.bak"
  # Ready records only are numbered; provisional identity records remain unnumbered.
  reset_logs; run "$MERC" --select 5 >/dev/null 2>&1
  pane_argv 1 | last_word_after --append-system-prompt | grep -q " record=$REC " && ok S2-12-identity-line-carries-record-locator || no S2-12-identity-line-carries-record-locator "$(pane_argv 1 | last_word_after --append-system-prompt | cut -c1-200)"
else
  no S2-12-registration "rc=$rc $(tail -n 2 "$WORK/reg.out" | tr '\n' ' ')"
fi

# ---- S2-13 (R1): ONE argument interpretation for the pane and the guard ----
# a quoted flag value containing a NEWLINE is one argument everywhere: the pane receives it intact, and the
# composed LAST append flag starts with the whole two-line Operator value
reset_logs; MERCURY_CLAUDE_FLAGS=$'--append-system-prompt "FIRST-LINE\nSECOND-LINE"' run "$MERC" --select 3 >"$WORK/ml.out" 2>&1; rc=$?
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
ml="$(pane_argv0 1 | python3 -c '
import sys; a=sys.stdin.buffer.read().decode().split("\0")[:-1]
vals=[a[i+1] for i,x in enumerate(a[:-1]) if x=="--append-system-prompt"]
print("n=%d first_ok=%s last_ok=%s" % (len(vals), vals[0]=="FIRST-LINE\nSECOND-LINE" if vals else False, vals[-1].startswith("FIRST-LINE\nSECOND-LINE\nMERCURY identity: ") if vals else False))')"
{ [ "$rc" -eq 0 ] && [ "$ml" = "n=2 first_ok=True last_ok=True" ]; } && ok S2-13-multiline-flag-value-is-one-argument-everywhere || no S2-13-multiline-flag-value-is-one-argument-everywhere "rc=$rc $ml"
# the Operator's jaiharness flags reach the pane argv verbatim (a quoted value with a space or a NEWLINE is ONE
# argument), in order, before Mercury's own trailing `--cwd <repo>`
reset_logs; MERCURY_JAIHARNESS_FLAGS=$'tui --profile "fixture profile" --title "LINE-A\nLINE-B" --search' run "$MERC" --select 3 >/dev/null 2>&1; rc=$?
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
jh="$(jh_check "$want" "$(field "$rep" jaiharness_dir)" tui --profile 'fixture profile' --title $'LINE-A\nLINE-B' --search)"
[ "$rc" -eq 0 ] && [ "$jh" = ok ] && ok S2-13-jaiharness-pane-argv-carries-flags-verbatim || no S2-13-jaiharness-pane-argv-carries-flags-verbatim "rc=$rc $jh"
# shell expansion syntax cannot be interpreted identically by the launcher and the pane shell without evaluating
# the Operator s text twice: such flags are REFUSED before any side effect with guidance (never silently changed)
for spec in 'dollar|tui --title "$HOME"' 'backtick|tui --title "`id`"' 'tilde|tui --add-dir ~/repo' 'unbalanced|tui --title "open'; do
  reset_logs; out="$(MERCURY_JAIHARNESS_FLAGS="${spec#*|}" run "$MERC" --select 3 2>&1)"; rc=$?
  { [ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && [ ! -s "$CXLOG" ] && printf '%s' "$out" | grep -q 'MERCURY_JAIHARNESS_FLAGS'; } && ok "S2-13-${spec%%|*}-in-flags-refused-before-side-effects" || no "S2-13-${spec%%|*}-in-flags-refused-before-side-effects" "rc=$rc tmux=$(wc -l < "$TLOG") jaiharness=$(wc -l < "$CXLOG") $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
done
reset_logs; out="$(MERCURY_CLAUDE_FLAGS='--append-system-prompt "$HOME"' run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -q 'MERCURY_CLAUDE_FLAGS' && ok S2-13-dollar-in-claude-flags-refused || no S2-13-dollar-in-claude-flags-refused "rc=$rc"
# a literal dollar sign the Operator escaped for the pane shell is fine: it is one argument with the literal character
reset_logs; MERCURY_JAIHARNESS_FLAGS="tui --title 'costs \\\$5'" run "$MERC" --select 3 >/dev/null 2>&1; rc=$?
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
jh="$(jh_check "$want" "$(field "$rep" jaiharness_dir)" tui --title 'costs \$5')"
[ "$rc" -eq 0 ] && [ "$jh" = ok ] && ok S2-13-escaped-literal-dollar-accepted || no S2-13-escaped-literal-dollar-accepted "rc=$rc $jh"

# ---- S2-14 (R2): every supported native history entry is checked at the launcher; the ledger validates the whole binding ----
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1; rec_id="$(pane_argv 1 | word_after --session-id)"
for spec in "attached-short-unknown-fork|-r11111111-1111-4111-8111-111111111111 --fork-session" "attached-short-unknown|-r11111111-1111-4111-8111-111111111111" "from-pr|--from-pr 123" "from-pr-bare|--from-pr" "teleport|--teleport foreign-session" "teleport-bare|--teleport" "resume-eq-unknown|--resume=11111111-1111-4111-8111-111111111111" "continue-attached|-cr"; do
  reset_logs; out="$(MERCURY_CLAUDE_FLAGS="${spec#*|}" run "$MERC" --select 3 2>&1)"; rc=$?
  [ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && ok "S2-14-claude-${spec%%|*}-refused-before-tmux" || no "S2-14-claude-${spec%%|*}-refused-before-tmux" "rc=$rc tmux=$(wc -l < "$TLOG") $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
done
for spec in "session-equals|--session=abc" "session-after-flags|tui --session abc" "session-after-option-value|tui --model fixture --session=abc"; do
  reset_logs; out="$(MERCURY_JAIHARNESS_FLAGS="${spec#*|}" run "$MERC" --select 3 2>&1)"; rc=$?
  [ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -q -- "'--session'" && ok "S2-14-jaiharness-${spec%%|*}-refused-before-tmux" || no "S2-14-jaiharness-${spec%%|*}-refused-before-tmux" "rc=$rc tmux=$(wc -l < "$TLOG") $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
done
# ordinary jaiharness flags launch (positive control for the --session guard)
reset_logs; out="$(MERCURY_JAIHARNESS_FLAGS='tui' run "$MERC" --select 3 2>&1)"; rc=$?
rep="$(dry 3)"; jh="$(jh_check "$(expected_line "$rep" "$(launch_id_of)")" "$(field "$rep" jaiharness_dir)" tui)"
[ "$rc" -eq 0 ] && [ "$jh" = ok ] && ok S2-14-jaiharness-ordinary-flags-launch || no S2-14-jaiharness-ordinary-flags-launch "rc=$rc $jh $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
# option VALUES that merely spell a native verb are not entries (positional context, not word scanning)
reset_logs; MERCURY_JAIHARNESS_FLAGS='tui --model resume --title fork' MERCURY_CLAUDE_FLAGS='--append-system-prompt resume --name fork' run "$MERC" --select 3 >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ "$(wc -l < "$TSK")" -ge 3 ] && ok S2-14-verbs-as-option-values-are-not-entries || no S2-14-verbs-as-option-values-are-not-entries "rc=$rc"
# recorded id, attached short form and --resume=<id> forms; a recorded resume with --fork-session is a same-project fork
for spec in "attached-short-recorded|-r$rec_id" "resume-eq-recorded|--resume=$rec_id"; do
  reset_logs; out="$(MERCURY_CLAUDE_FLAGS="${spec#*|}" run "$MERC" --select 3 2>&1)"; rc=$?
  { [ "$rc" -eq 0 ] && [ "$(wc -l < "$TSK")" -ge 3 ] && ! pane_argv 1 | grep -q '^--session-id$'; } && ok "S2-14-claude-${spec%%|*}-proceeds-without-mint" || no "S2-14-claude-${spec%%|*}-proceeds-without-mint" "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
done
# the ledger check validates id + agent + project + COLLAB: a genuine alpha row bound to a foreign collab is refused;
# conflicting rows for one id are ambiguous and refused; a single matching row is the positive control
CONV="$H/.mercury/projects/alpha/state/conversations.tsv"; cp "$CONV" "$CONV.keep"
fid=22222222-2222-4222-8222-222222222222
printf '%s\tclaude-code\talpha\t%s\told-launch\t2026-09-11\n' "$fid" "$H/foreign" > "$CONV"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $fid" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -q "$H/foreign" && ok S2-14-foreign-collab-ledger-row-refused || no S2-14-foreign-collab-ledger-row-refused "rc=$rc tmux=$(wc -l < "$TLOG") $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
printf '%s\tclaude-code\talpha\t%s\tl-1\t2026-09-11\n%s\tclaude-code\tbravo\t%s\tl-2\t2026-09-11\n' "$fid" "$H/.mercury/projects/alpha" "$fid" "$H/.mercury/projects/alpha" > "$CONV"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $fid" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && ok S2-14-conflicting-ledger-rows-refused || no S2-14-conflicting-ledger-rows-refused "rc=$rc"
printf '%s\tclaude-code\talpha\t%s\tl-1\t2026-09-11\n' "$fid" "$H/.mercury/projects/alpha" > "$CONV"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $fid" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(pane_argv 1 | word_after --resume)" = "$fid" ] && ok S2-14-same-binding-row-positive-control || no S2-14-same-binding-row-positive-control "rc=$rc"
mv "$CONV.keep" "$CONV"

# ---- S2-15: every launch rewrites the jaiharness launch prompt and clears a stale delivery marker ----
LP="$H/.mercury/projects/alpha/state/live/launch-prompt.jaiharness"; mkdir -p "${LP%/*}"
printf 'STALE prompt\n' > "$LP"; printf 'stale\n' > "$LP.delivered"
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1; rc=$?
{ [ "$rc" -eq 0 ] && [ "$(jh_prompt_file)" = "$LP" ] && [ ! -e "$LP.delivered" ] && ! grep -q STALE "$LP" && [ -z "$(ls -A "${LP%/*}" | grep '^\.launch-prompt\.')" ]; } \
  && ok S2-15-launch-prompt-rewritten-and-delivery-marker-cleared || no S2-15-launch-prompt-rewritten-and-delivery-marker-cleared "rc=$rc file=$(jh_prompt_file) $(ls -A "${LP%/*}" | tr '\n' ' ')"

# ---- S2-16 (R1 round 3): option shapes resolve the SAME entry as the native CLI; a finite supported contract ----
CONV="$H/.mercury/projects/alpha/state/conversations.tsv"; cp "$CONV" "$CONV.keep"
rid=22222222-2222-4222-8222-222222222222; unk=11111111-1111-4111-8111-111111111111
printf '%s\tclaude-code\talpha\t%s\told\t2026-09-11\n' "$rid" "$H/.mercury/projects/alpha" > "$CONV"
# a short cluster is read like commander does: -p (boolean) then -r<id>; native Claude selects the UNKNOWN id here
for spec in "cluster-pr-unknown|--resume $rid -pr$unk" "cluster-pc|--resume $rid -pc" "cluster-unknown-letter|-px" "cloud-session|--cloud foreign-session" "cloud-bare|--cloud"; do
  reset_logs; out="$(MERCURY_CLAUDE_FLAGS="${spec#*|}" run "$MERC" --select 3 2>&1)"; rc=$?
  [ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && ok "S2-16-claude-${spec%%|*}-refused-before-tmux" || no "S2-16-claude-${spec%%|*}-refused-before-tmux" "rc=$rc tmux=$(wc -l < "$TLOG") $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
done
# the cluster resolving to the RECORDED id is the positive control (-p then -r<recorded>)
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="-pr$rid" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(wc -l < "$TSK")" -ge 3 ] && ok S2-16-claude-cluster-pr-recorded-proceeds || no S2-16-claude-cluster-pr-recorded-proceeds "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
# a MANDATORY option value is data even when it looks like a flag (native: --append-system-prompt consumes --continue)
reset_logs; out="$(MERCURY_CLAUDE_FLAGS='--append-system-prompt "--continue" --name --resume' run "$MERC" --select 3 2>&1)"; rc=$?
rep="$(dry 3)"; want="$(expected_line "$rep" "$(launch_id_of)")"
mv="$(pane_argv0 1 | python3 -c '
import sys; a=sys.stdin.buffer.read().decode().split("\0")[:-1]
vals=[a[i+1] for i,x in enumerate(a[:-1]) if x=="--append-system-prompt"]; names=[a[i+1] for i,x in enumerate(a[:-1]) if x=="--name"]
print("first=%s name=%s last_ok=%s" % (vals[0] if vals else None, names[0] if names else None, vals[-1].startswith("--continue\nMERCURY identity: ") if vals else False))')"
[ "$rc" -eq 0 ] && [ "$mv" = "first=--continue name=--resume last_ok=True" ] && ok S2-16-mandatory-values-consumed-as-data || no S2-16-mandatory-values-consumed-as-data "rc=$rc $mv $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
mv "$CONV.keep" "$CONV"

# ---- S2-17 (R2 round 3): a verified same-binding fork gets a NEW recorded id that can be resumed later ----
reset_logs; run "$MERC" --select 3 >/dev/null 2>&1; parent="$(pane_argv 1 | word_after --session-id)"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $parent --fork-session" run "$MERC" --select 3 2>&1)"; rc=$?
child="$(pane_argv 1 | word_after --session-id)"; pid="$(field "$(dry 3)" project_id)"
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | grep -c '^--session-id$')" = 1 ] && printf '%s' "$child" | grep -Eq "$UUID_RE" && [ "$child" != "$parent" ] \
  && [ "$(pane_argv 1 | word_after --resume)" = "$parent" ] && pane_argv 1 | grep -q '^--fork-session$' && grep -q "^$child	claude-code	$pid	$H/.mercury/projects/alpha	" "$CONV"; } \
  && ok S2-17-fork-mints-and-records-new-id || no S2-17-fork-mints-and-records-new-id "rc=$rc child=[$child] parent=[$parent] $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $child" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(pane_argv 1 | word_after --resume)" = "$child" ] && ! pane_argv 1 | grep -q '^--session-id$' && ok S2-17-forked-conversation-resumes-later || no S2-17-forked-conversation-resumes-later "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
U2="0e0e0e0e-2222-4333-8444-555555555555"; reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $parent --fork-session --session-id $U2" run "$MERC" --select 3 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ "$(pane_argv 1 | grep -c '^--session-id$')" = 1 ] && [ "$(pane_argv 1 | word_after --session-id)" = "$U2" ] && grep -q "^$U2	claude-code	$pid	" "$CONV"; } \
  && ok S2-17-fork-with-operator-session-id-honoured || no S2-17-fork-with-operator-session-id-honoured "rc=$rc $(pane_argv 1 | grep -A1 '^--session-id$' | tr '\n' ' ')"
reset_logs; out="$(MERCURY_CLAUDE_FLAGS="--resume $parent --session-id $U2" run "$MERC" --select 3 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$TLOG" ] && printf '%s' "$out" | grep -q 'fork-session' && ok S2-17-session-id-with-resume-needs-fork-refused || no S2-17-session-id-with-resume-needs-fork-refused "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"

# ---- S2-18 (N1 round 3): the tokenizer agrees with bash on the supported backslash boundaries (fixed literals only) ----
awk '/^mercury_flag_argv\(\)/{p=1} p{print} p&&/^}/{exit}' "$MERC" > "$WORK/parser.sh"
tok_ok=1; tok_out=""
for flag in $'--append-system-prompt "FIRST\\\nSECOND"' $'--append-system-prompt a\\\nb' '--append-system-prompt trailing\' "--append-system-prompt 'literal\'" '--append-system-prompt ""' $'--x "a\\"b"'; do
  want="$(bash -c 'eval "set -- $1" || exit $?; printf "%s\0" "$@"' _ "$flag" | od -An -c | tr -d ' \n')"
  got="$(bash -c 'source "$1"; mercury_flag_argv "$2"' _ "$WORK/parser.sh" "$flag" | od -An -c | tr -d ' \n')"
  [ "$want" = "$got" ] || { tok_ok=0; tok_out="$tok_out [$flag: want=$want got=$got]"; }
done
[ "$tok_ok" = 1 ] && ok S2-18-tokenizer-backslash-boundaries-match-bash || no S2-18-tokenizer-backslash-boundaries-match-bash "$tok_out"

# 2026-09-11T17:12:00-05:00 — protocol_version: 1
# S2-19: composition uses semantic option values, never strings belonging to another option.
check_append_data() {
  local flags="$1" expected="$2" label="$3" out rc want got
  reset_logs; out="$(MERCURY_CLAUDE_FLAGS="$flags" run "$MERC" --select 3 2>&1)"; rc=$?
  want="$(expected_line "$(dry 3)" "$(launch_id_of)")"
  got="$(pane_argv0 1 | python3 -c '
import sys
a=sys.stdin.buffer.read().decode().split("\0")[:-1]
# Mercury appends its own flag/value immediately before the startup prompt.
print(bool(len(a)>=3 and a[-3]=="--append-system-prompt" and a[-2].split("\nMERCURY human-only credit:",1)[0]==sys.argv[1]+"\n"+sys.argv[2]))
' "$expected" "$want")"
  [ "$rc" -eq 0 ] && [ "$got" = True ] && ok "S2-19-$label" || no "S2-19-$label" "rc=$rc composed_matches=$got"
}
check_append_data '--append-system-prompt KEEP --name "--append-system-prompt=LABEL"' KEEP name-equals-is-data
check_append_data '--append-system-prompt "--append-system-prompt=LITERAL"' '--append-system-prompt=LITERAL' append-equals-is-data
check_append_data '--append-system-prompt KEEP --name "--append-system-prompt" --model sonnet' KEEP name-option-word-is-data
check_append_data '--append-system-prompt FIRST --append-system-prompt SECOND' SECOND actual-last-option-wins
check_append_data '--append-system-prompt=EQUALS --name harmless' EQUALS actual-equals-option

printf '\nidentity: %d passed, %d failed, %d skipped\n' "$pass" "$fail" "$skipped"
[ "$fail" -eq 0 ]
