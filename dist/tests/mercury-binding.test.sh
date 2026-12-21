#!/usr/bin/env bash
# 2026-09-22 — protocol_version: 1: multiple projects may share a repository.
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-18T21:15:00-05:00 — protocol_version: 1: legacy operation refusal with retention
# 2026-09-18T20:26:51-05:00 — protocol_version: 1: new-project admission and retained recovery coverage
# 2026-09-18T18:20:56-05:00 — protocol_version: 1: F2 remaining default fixtures.
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-18 — protocol_version: 1
# S4 (20260827-project-home-layout decision 3; task 20260909-easy-updates; reviews/.../codex.s4.blind.md): permanent
# project binding BEFORE agent launch. In a v2 home, menu 0 / 1 / `mercury new [label]` allocate the project's
# permanent id, record (`state: provisional`) and state-only collab under the home lock before the first tmux
# side effect; both agents, the tmux session, the runtime, the coordinator and the identity line bind there;
# `mercury add-project` / `mercury import` inside that session finalize the SAME record in place (name, repo,
# state) - nothing is moved or re-pointed; ids are immutable (a named creation reserves slug(label); a bare 0 keeps
# its generated `p-<stamp>` id). Unbound registration still creates a new project; legacy homes keep the bootstrap
# binding. Hermetic: temp HOME with a REAL `mercury init --layout v2` home, a tmux shim that records every call
# together with the record tree it saw, stub agents/coordinator; nothing under the real home is touched.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_SOURCE_ROOT MERCURY_LIVE_DIR MERCURY_SESSION MERCURY_LAUNCH_ID MERCURY_IDENTITY_LINE MERCURY_PROJECTS_FILE MERCURY_PROJECT_ID MERCURY_FIRST_CONTACT MERCURY_IMPORT_MODE MERCURY_AGENT MERCURY_APP MERCURY_NEW_PROJECT MERCURY_PROJECT_LABEL MERCURY_SELF
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
case "$TEST_SHELL" in */*) TEST_SHELL="$(cd "$(dirname "$TEST_SHELL")" && pwd)/$(basename "$TEST_SHELL")" ;; esac
WORK="$(mktemp -d)"; trap 'kill $(jobs -p) 2>/dev/null; wait 2>/dev/null; rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
MERC="$ROOT/bin/mercury"; INIT="$ROOT/bin/mercury-init"; LIB="$ROOT/bin/mercury-resolve.sh"; NEWBIN="$ROOT/bin/mercurynew"
H="$WORK/home"; mkdir -p "$H" "$WORK/tmp"
for r in rA rNew r6a r6b rDup rImp rPlain rAlpha rStale r11 r12 rRes rNamed r7; do mkdir -p "$WORK/$r"; done
# the launcher's default home for the tree under test (never an inherited path)
HR="$H/.mercury"   # 2026-09-18 — protocol_version: 1: unified default
P="$HR/projects"
SHIM="$WORK/shim"; mkdir -p "$SHIM"
# tmux shim: every call is logged with the ids that carry a record in the tree at that instant (ordering proof);
# new-session records its argv (the -e bindings) and can be made to fail; send-keys payloads are kept verbatim.
cat > "$SHIM/tmux" <<'SHIM'
#!/usr/bin/env bash
ids=""; for d in "${MTEST_PROJECTS:-/nonexistent}"/*/; do d="${d%/}"; [ -f "$d/project.md" ] && ids="$ids ${d##*/}"; done
printf '%s\t%s\n' "${1:-}" "${ids# }" >> "${MTEST_TMUX_CALLS:-/dev/null}"
# Capture the actual startup payload, excluding PATH setup and the return-to-shell footer.
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
case "${1:-}" in
  has-session) exit 1 ;;
  new-session) if [ "${MTEST_NS_FAIL:-0}" = 1 ]; then echo 'new-session refused (test)' >&2; exit 1; fi
    env | grep '^MERCURY_' | LC_ALL=C sort > "${MTEST_TMUX_ENV:-/dev/null}"; printf '%s\n' "$@" > "${MTEST_TMUX_NS:-/dev/null}"; echo '%0' ;;
  split-window) echo '%1' ;;
  send-keys) if [ "${4:-}" = -l ]; then printf '%s\n' "$5" >> "${MTEST_SK:-/dev/null}"; fi ;;
  show-environment) exit 1 ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
SHIM
chmod +x "$SHIM/tmux"
base() { # cmd... under the hermetic HOME (the launcher resolves its own tree; bindings never inherited)
  env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_SOURCE_ROOT -u MERCURY_PROJECTS_FILE -u TMUX -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID \
    HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$SHIM:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
    MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 \
    MERCURY_PROJECTS_FILE="$WORK/no-registry.tsv" MTEST_PROJECTS="$P" "$@"; }
LENV=()
launch() { # TAG launcher-args... (extra env in LENV) -> rc; evidence in $WORK/TAG.{calls,sk,env,ns,out}
  local tag="$1"; shift
  : > "$WORK/$tag.calls"; : > "$WORK/$tag.sk"; : > "$WORK/$tag.env"; : > "$WORK/$tag.ns"
  base env MTEST_TMUX_CALLS="$WORK/$tag.calls" MTEST_SK="$WORK/$tag.sk" MTEST_TMUX_ENV="$WORK/$tag.env" MTEST_TMUX_NS="$WORK/$tag.ns" ${LENV[@]+"${LENV[@]}"} "$TEST_SHELL" "$MERC" "$@" > "$WORK/$tag.out" 2>&1
}
dry() { base "$TEST_SHELL" "$MERC" --select "$1" --dry-run 2>"$WORK/dry.err"; }
field() { printf '%s\n' "$1" | awk -v k="$2=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
argv_of() { local cmd="$1"; cmd="${cmd#*&& exec env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
pane_argv() { argv_of "$(sed -n "${2}p" "$WORK/$1.sk")"; }                       # TAG N (1 = claude, 2 = codex)
live_argv() { local cmd; cmd="$(sed -n '3p' "$WORK/$1.sk")"; cmd="${cmd#env }"; eval "set -- $cmd"; printf '%s\n' "$@"; }
assignment() { awk -v k="$1=" 'index($0,k)==1{print substr($0,length(k)+1); exit}'; }
pane_env() { pane_argv "$1" "$2" | assignment "$3"; }
last_word_after() { awk -v f="$1" 'hit{v=$0; hit=0} $0==f{hit=1} END{print v}'; }
# run a command with exactly the MERCURY_* bindings the launcher gave pane N of launch TAG ("inside the pane")
in_pane() { local tag="$1" n="$2" l; shift 2; local e=(); while IFS= read -r l; do e+=("$l"); done < <(pane_argv "$tag" "$n" | grep '^MERCURY_[A-Za-z0-9_]*='); base env ${e[@]+"${e[@]}"} "$@"; }
snapshot() { # every path + file contents/modes, or 'absent'
  [ -d "$1" ] || { printf 'absent\n'; return 0; }
  (cd "$1" && find . -print0 2>/dev/null | LC_ALL=C sort -z | tr '\0' '\n'; find . -type f -print0 2>/dev/null | LC_ALL=C sort -z | xargs -0 cksum 2>/dev/null | awk '{print $1":"$2":"$3}'); }
snap_x() { snapshot "$1" | grep -v 'project\.md$' | grep -v '/imports' | grep -v 'state/team\.json\|state/workflow\.json\|state/roster\.provisional\.json\|state/[a-z]*\.lock$'; }   # the collab's retained state: everything but the record, imports/ and (agentchange S2d-3) the bootstrap adoption's team/workflow state and locks
# agentchange S2d-3 (B1/B2) / S2d-4: bound registration needs the provisional bootstrap roster, which the activated
# launcher now creates for each launch (and exports each pane's seat and incarnation). boot TAG only verifies it exists
# for launch TAG; in_bound runs a command in pane N with the launcher-given seat and incarnation (asserted, not added).
boot() { local c l; c="$(pane_env "$1" 1 MERCURY_COLLAB)"; l="$(pane_env "$1" 1 MERCURY_LAUNCH_ID)"; grep -q "\"launch_id\" : \"$l\"" "$c/state/roster.provisional.json" 2>/dev/null || no "boot-$1-launcher-created-the-bootstrap-roster" "$(cat "$c/state/roster.provisional.json" 2>/dev/null | head -c 300)"; }
in_bound() { local tag="$1" n="$2" seat=left; shift 2; [ "$n" = 2 ] && seat=right; [ "$(pane_env "$tag" "$n" MERCURY_SEAT)" = "$seat" ] && [ -n "$(pane_env "$tag" "$n" MERCURY_INCARNATION)" ] || no "in_bound-$tag-$n-launcher-seat" "$(pane_env "$tag" "$n" MERCURY_SEAT)"; in_pane "$tag" "$n" "$@"; }
ids_of() { local d s=""; for d in "$P"/*/; do d="${d%/}"; [ -f "$d/project.md" ] && s="$s ${d##*/}"; done; printf '%s\n' "${s# }"; }
vt() { (cd "$WORK" && env -i HOME="$H" PATH="$PATH" "$TEST_SHELL" -c 'source "$1"; mercury_project_validate "$2"' _ "$LIB" "$1" >"$WORK/v.out" 2>&1); printf '%s' "$?"; }
rf() { sed -n "s/^$2: //p" "$1/project.md" | head -n 1; }   # DIR KEY -> raw header value
is_pid() { case "$1" in p-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]|p-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]-[2-9]) return 0 ;; esac; return 1; }
first_call_sees() { local first; first="$(head -n 1 "$WORK/$1.calls")"; [ -n "$first" ] && printf '%s' "${first#*	}" | tr ' ' '\n' | grep -qx "$2"; }
mkrecord() { # DIR ID NAME REPO CREATED [STATE]
  mkdir -p "$1"; printf 'protocol_version: 1\nrecord: project\nproject_id: %s\nproject_name: %s\nstate: %s\nrepo_dir: %s\ncreated: %s\ncreated_by: add-project\nfinalized: %s\n\n# Project Brief: %s\n' "$2" "$3" "${6:-ready}" "$4" "$5" "$5" "$3" > "$1/project.md"; }
mkdos() { cat > "$1" <<EOF
mercury_transfer_version: 1
project_name: $2
repo_dir: $3
collab_dir: $WORK/ignored
created: 2026-09-18T00:00:00Z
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

# ---- fixture: a REAL v2 home (init --layout v2) with one ready project and one needs-repo record ----
base "$TEST_SHELL" "$INIT" "$HR" --layout v2 > "$WORK/init.out" 2>&1 || { echo "FATAL: cannot create the v2 fixture: $(tail -n 2 "$WORK/init.out")"; exit 1; }
mkrecord "$P/alpha" alpha Alpha "$WORK/rA" 2026-09-01T00:00:00Z
mkrecord "$P/needsrepo" needsrepo NeedsRepo "$WORK/rMissing" 2026-09-02T00:00:00Z needs-repo

# ---- B1: menu 0 allocates the permanent provisional record BEFORE the first tmux call and binds everything to it ----
launch b1 --select 0; rc=$?
id="$(pane_env b1 1 MERCURY_PROJECT_ID)"; C="$P/$id"
if [ "$rc" -eq 0 ] && [ -n "$id" ] && is_pid "$id" && [ -f "$C/project.md" ]; then ok B1-launch-binds-permanent-provisional-id; else no B1-launch-binds-permanent-provisional-id "rc=$rc id=[$id] $(tail -n 2 "$WORK/b1.out" | tr '\n' ' ' | cut -c1-200)"; fi
[ "$(vt "$C")" = 0 ] && [ "$(rf "$C" state)" = provisional ] && [ "$(rf "$C" created_by)" = add-project ] && [ -z "$(rf "$C" repo_dir)" ] && [ -z "$(rf "$C" finalized)" ] && [ "$(rf "$C" project_id)" = "$id" ] \
  && ok B1-record-is-a-valid-provisional-record || no B1-record-is-a-valid-provisional-record "$(cat "$WORK/v.out" 2>/dev/null | head -n 1) state=$(rf "$C" state 2>/dev/null)"
[ -f "$C/HANDOFF.md" ] && [ -f "$C/memory/INDEX.codex.md" ] && [ -f "$C/memory/INDEX.claude-code.md" ] && [ -f "$C/log/handoff.codex.md" ] && [ -f "$C/log/handoff.claude-code.md" ] && [ ! -e "$C/bin" ] && [ ! -e "$C/STARTUP.md" ] && [ ! -e "$C/templates" ] \
  && ok B1-state-only-baseline-no-app-clone || no B1-state-only-baseline-no-app-clone "$(ls -A "$C" 2>/dev/null | tr '\n' ' ')"
[ -s "$WORK/b1.calls" ] && first_call_sees b1 "$id" && ok B1-record-exists-before-the-first-tmux-call || no B1-record-exists-before-the-first-tmux-call "first=$(head -n 1 "$WORK/b1.calls" | cut -c1-120)"
[ "$(pane_env b1 1 MERCURY_COLLAB)" = "$C" ] && [ "$(pane_env b1 2 MERCURY_COLLAB)" = "$C" ] && [ "$(pane_env b1 2 MERCURY_PROJECT_ID)" = "$id" ] \
  && [ "$(pane_env b1 1 MERCURY_HOME)" = "$HR" ] && [ "$(pane_env b1 1 MERCURY_LIVE_DIR)" = "$C/state/live" ] && [ "$(pane_env b1 1 MERCURY_SESSION)" = "mercury-$id" ] \
  && [ "$(pane_env b1 1 MERCURY_FIRST_CONTACT)" = 1 ] && [ "$(pane_env b1 2 MERCURY_FIRST_CONTACT)" = 1 ] && [ -z "$(pane_env b1 1 MERCURY_PROJECT)" ] && [ -z "$(pane_env b1 1 MERCURY_IMPORT_MODE)" ] \
  && ok B1-both-agents-bound-to-the-permanent-collab || no B1-both-agents-bound-to-the-permanent-collab "collab1=$(pane_env b1 1 MERCURY_COLLAB) collab2=$(pane_env b1 2 MERCURY_COLLAB) fc=$(pane_env b1 1 MERCURY_FIRST_CONTACT)"
[ "$(live_argv b1 | assignment MERCURY_COLLAB)" = "$C" ] && [ "$(live_argv b1 | assignment MERCURY_LIVE_DIR)" = "$C/state/live" ] && [ "$(live_argv b1 | assignment MERCURY_SESSION)" = "mercury-$id" ] \
  && ok B1-coordinator-bound-to-the-permanent-collab || no B1-coordinator-bound-to-the-permanent-collab "$(live_argv b1 | grep '^MERCURY_COLLAB=\|^MERCURY_LIVE_DIR=' | tr '\n' ' ')"
grep -qx "MERCURY_COLLAB=$C" "$WORK/b1.ns" && grep -qx "MERCURY_PROJECT_ID=$id" "$WORK/b1.ns" && grep -qx 'MERCURY_FIRST_CONTACT=1' "$WORK/b1.ns" && grep -qx "MERCURY_HOME=$HR" "$WORK/b1.ns" \
  && ok B1-tmux-session-env-carries-the-binding || no B1-tmux-session-env-carries-the-binding "$(grep 'MERCURY_COLLAB\|MERCURY_PROJECT_ID' "$WORK/b1.ns" | tr '\n' ' ')"
[ "$(cat "$C/state/live/session" 2>/dev/null)" = "mercury-$id" ] && ok B1-runtime-lives-under-the-permanent-collab || no B1-runtime-lives-under-the-permanent-collab "$(cat "$C/state/live/session" 2>/dev/null)"
case "$(sed -n 1p "$WORK/b1.sk")" in "cd $C && "*) ok B1-pane-cwd-is-the-permanent-collab ;; *) no B1-pane-cwd-is-the-permanent-collab "$(sed -n 1p "$WORK/b1.sk" | cut -c1-80)" ;; esac
il="$(pane_argv b1 1 | last_word_after --append-system-prompt)"
case "$il" in *"project_id=$id mode=first-contact collab=$C "*"session=mercury-$id "*"record=$C/project.md "*) ok B1-identity-line-names-id-and-record ;; *) no B1-identity-line-names-id-and-record "$(printf '%s' "$il" | cut -c1-200)" ;; esac
p1="$(pane_argv b1 1 | tail -n 1)"   # the pane's opening prompt is its last argv word
case "$p1" in *"$C/project.md"*) pr=1 ;; *) pr=0 ;; esac
[ "$pr" = 1 ] && printf '%s' "$p1" | grep -qi 'in place' && printf '%s' "$p1" | grep -q 'FIRST CONTACT' && printf '%s' "$p1" | grep -q 'add-project "<name>" "<repo_dir>"' \
  && ok B1-prompt-says-configure-this-record-in-place || no B1-prompt-says-configure-this-record-in-place "$(printf '%s' "$p1" | grep -o 'This is FIRST CONTACT.\{0,200\}' | head -n 1)"
menu="$(base "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"
printf '%s' "$menu" | grep -q -- "-  $id (provisional" && printf '%s' "$menu" | grep -q -- "--finalize $id" && ! printf '%s' "$menu" | grep -q "^  [0-9]*\. $id" \
  && ok B1-menu-lists-provisional-record-unnumbered-with-finalize-route || no B1-menu-lists-provisional-record-unnumbered-with-finalize-route "$(printf '%s' "$menu" | grep -- "$id" | head -n 1 | cut -c1-160)"
out="$(in_pane b1 1 "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(field "$out" mode)" = first-contact ] && [ "$(field "$out" record)" = "$C/project.md" ] && [ "$(field "$out" record_source)" = record ] && [ "$(field "$out" record_project_id)" = "$id" ] && [ "$(field "$out" record_state)" = provisional ] && [ "$(field "$out" collab)" = "$C" ] && [ -z "$(field "$out" repo)" ] \
  && ok B1-whoami-reports-the-record-being-configured || no B1-whoami-reports-the-record-being-configured "rc=$rc $(printf '%s' "$out" | grep '^mode=\|^record' | tr '\n' ' ')"

# ---- B2: menu 1 (import) binds the same way, in import mode ----
launch b2 --select 1; rc=$?
id2="$(pane_env b2 1 MERCURY_PROJECT_ID)"; C2="$P/$id2"
[ "$rc" -eq 0 ] && is_pid "$id2" && [ "$id2" != "$id" ] && [ "$(rf "$C2" state)" = provisional ] && [ "$(pane_env b2 1 MERCURY_IMPORT_MODE)" = 1 ] && [ -z "$(pane_env b2 1 MERCURY_FIRST_CONTACT)" ] && [ "$(pane_env b2 2 MERCURY_COLLAB)" = "$C2" ] && [ -n "$(pane_env b2 1 MERCURY_TRANSFER_SHEET)" ] \
  && ok B2-import-mode-binds-its-own-provisional-record || no B2-import-mode-binds-its-own-provisional-record "rc=$rc id2=[$id2] $(tail -n 1 "$WORK/b2.out" | cut -c1-160)"
first_call_sees b2 "$id2" && ok B2-import-record-before-first-tmux-call || no B2-import-record-before-first-tmux-call "$(head -n 1 "$WORK/b2.calls" | cut -c1-120)"
il="$(pane_argv b2 1 | last_word_after --append-system-prompt)"; p2="$(pane_argv b2 1 | tail -n 1)"
case "$il" in *"project_id=$id2 mode=import collab=$C2 "*"record=$C2/project.md "*) ok B2-import-identity-line ;; *) no B2-import-identity-line "$(printf '%s' "$il" | cut -c1-160)" ;; esac
case "$p2" in *"$C2/project.md"*) printf '%s' "$p2" | grep -q 'PROJECT IMPORT' && printf '%s' "$p2" | grep -qi 'in place' && ok B2-import-prompt-names-the-record || no B2-import-prompt-names-the-record "$(printf '%s' "$p2" | cut -c1-160)" ;; *) no B2-import-prompt-names-the-record "record path absent from the prompt" ;; esac

# ---- B3: named creation (mercury new <label>) reserves slug(label) as the immutable id before launch ----
LENV=(MERCURY_NEW_PROJECT=1 "MERCURY_PROJECT_LABEL=Gamma Delta"); launch b3 --select 0; rc=$?; LENV=()
C3="$P/gamma-delta"
[ "$rc" -eq 0 ] && [ "$(pane_env b3 1 MERCURY_PROJECT_ID)" = gamma-delta ] && [ "$(pane_env b3 2 MERCURY_COLLAB)" = "$C3" ] && [ "$(rf "$C3" state)" = provisional ] && [ "$(rf "$C3" project_name)" = "Gamma Delta" ] && [ "$(vt "$C3")" = 0 ] && [ "$(pane_env b3 1 MERCURY_SESSION)" = mercury-gamma-delta ] \
  && ok B3-named-creation-reserves-slug-before-launch || no B3-named-creation-reserves-slug-before-launch "rc=$rc id=$(pane_env b3 1 MERCURY_PROJECT_ID) $(tail -n 1 "$WORK/b3.out" | cut -c1-160)"
first_call_sees b3 gamma-delta && pane_argv b3 1 | tail -n 1 | grep -q 'Gamma Delta' && ok B3-named-record-before-first-tmux-call-label-in-prompt || no B3-named-record-before-first-tmux-call-label-in-prompt "$(head -n 1 "$WORK/b3.calls" | cut -c1-120)"
before="$(snapshot "$P")"; LENV=(MERCURY_NEW_PROJECT=1 "MERCURY_PROJECT_LABEL=Alpha"); launch b3b --select 0; rc=$?; LENV=()
[ "$rc" -ne 0 ] && grep -qi "alpha" "$WORK/b3b.out" && grep -qi 'already\|registered\|menu' "$WORK/b3b.out" && [ ! -s "$WORK/b3b.calls" ] && [ "$(snapshot "$P")" = "$before" ] \
  && ok B3-existing-id-refused-before-tmux-zero-writes || no B3-existing-id-refused-before-tmux-zero-writes "rc=$rc calls=$(wc -l < "$WORK/b3b.calls" | tr -d ' ') $(tail -n 1 "$WORK/b3b.out" | cut -c1-160)"
LENV=(MERCURY_NEW_PROJECT=1 "MERCURY_PROJECT_LABEL=Mercury"); launch b3c --select 0; rc=$?; LENV=()
[ "$rc" -ne 0 ] && grep -qi 'reserved' "$WORK/b3c.out" && [ ! -s "$WORK/b3c.calls" ] && [ "$(snapshot "$P")" = "$before" ] && ok B3-reserved-label-refused-before-tmux || no B3-reserved-label-refused-before-tmux "rc=$rc $(tail -n 1 "$WORK/b3c.out" | cut -c1-160)"
LENV=(MERCURY_NEW_PROJECT=1 "MERCURY_PROJECT_LABEL=P 20260918 123456"); launch b3d --select 0; rc=$?; LENV=()
[ "$rc" -ne 0 ] && grep -qi 'reserved' "$WORK/b3d.out" && [ ! -s "$WORK/b3d.calls" ] && ok B3-provisional-id-form-is-reserved-for-labels || no B3-provisional-id-form-is-reserved-for-labels "rc=$rc $(tail -n 1 "$WORK/b3d.out" | cut -c1-160)"

# ---- B4: two simultaneous new-project launches get independent ids, collabs, sessions and runtimes ----
launch b4a --select 0 & pa=$!; launch b4b --select 0 & pb=$!; wait $pa; ra=$?; wait $pb; rb=$?
ia="$(pane_env b4a 1 MERCURY_PROJECT_ID)"; ib="$(pane_env b4b 1 MERCURY_PROJECT_ID)"
[ "$ra" -eq 0 ] && [ "$rb" -eq 0 ] && is_pid "$ia" && is_pid "$ib" && [ "$ia" != "$ib" ] && [ "$(pane_env b4a 1 MERCURY_COLLAB)" = "$P/$ia" ] && [ "$(pane_env b4b 1 MERCURY_COLLAB)" = "$P/$ib" ] \
  && [ "$(cat "$P/$ia/state/live/session" 2>/dev/null)" = "mercury-$ia" ] && [ "$(cat "$P/$ib/state/live/session" 2>/dev/null)" = "mercury-$ib" ] && [ "$(vt "$P/$ia")" = 0 ] && [ "$(vt "$P/$ib")" = 0 ] \
  && ok B4-simultaneous-launches-are-independent || no B4-simultaneous-launches-are-independent "ra=$ra rb=$rb ia=[$ia] ib=[$ib] $(tail -n 1 "$WORK/b4a.out" | cut -c1-100) | $(tail -n 1 "$WORK/b4b.out" | cut -c1-100)"

# ---- B5L (agentchange S2d-3, B1; S2d-4): a legacy session (a pane without a seat and incarnation, as an older launcher
# started it) cannot register bound; the Operator can ----
launch b5l --select 0; id5l="$(pane_env b5l 1 MERCURY_PROJECT_ID)"; C5l="$P/$id5l"; rec_before="$(cat "$C5l/project.md" 2>/dev/null)"
out="$(in_pane b5l 2 env -u MERCURY_SEAT -u MERCURY_INCARNATION "$TEST_SHELL" "$MERC" add-project "Legacy Five" "$WORK/rNew" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'restart-required' && [ "$(cat "$C5l/project.md")" = "$rec_before" ] && ok B5L-legacy-session-bound-registration-restart-required || no B5L-legacy-session-bound-registration-restart-required "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-200)"
out="$(base "$TEST_SHELL" "$MERC" add-project --finalize "$id5l" "Legacy Five" "$WORK/rNew" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(rf "$C5l" state)" = ready ] && [ "$(rf "$C5l" project_name)" = "Legacy Five" ] && ok B5L-operator-finalizes-legacy-session || no B5L-operator-finalizes-legacy-session "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-200)"

# ---- B5: registration inside the bound session finalizes the SAME record in place, retaining every other file ----
boot b1
created_before="$(rf "$C" created)"; state_before="$(snap_x "$C")"; ids_before="$(ids_of)"; printf 'note\n' > "$C/notes/keep.md" 2>/dev/null || { mkdir -p "$C/notes"; printf 'note\n' > "$C/notes/keep.md"; }
mkdir -p "$C/state/live"; printf 'x\n' > "$C/state/live/baton-ledger"; state_before="$(snap_x "$C")"
out="$(in_bound b1 1 "$TEST_SHELL" "$MERC" add-project "Gamma Project" "$WORK/rNew" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -qi 'finalized' && printf '%s' "$out" | grep -qi 'in place' && printf '%s' "$out" | grep -q "$C/project.md" && ! printf '%s' "$out" | grep -qi 'future mercury launches' \
  && ok B5-bound-add-project-finalizes-in-place || no B5-bound-add-project-finalizes-in-place "rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' ' ' | cut -c1-220)"
[ "$(vt "$C")" = 0 ] && [ "$(rf "$C" project_id)" = "$id" ] && [ "$(rf "$C" created)" = "$created_before" ] && [ "$(rf "$C" state)" = ready ] && [ "$(rf "$C" project_name)" = "Gamma Project" ] && [ "$(rf "$C" repo_dir)" = "$WORK/rNew" ] && [ -n "$(rf "$C" finalized)" ] && [ "$(rf "$C" created_by)" = add-project ] \
  && ok B5-same-id-created-and-directory-name-repo-state-written || no B5-same-id-created-and-directory-name-repo-state-written "$(head -n 9 "$C/project.md" | tr '\n' '|')"
[ "$(snap_x "$C")" = "$state_before" ] && [ "$(ids_of)" = "$ids_before" ] && ok B5-logs-memory-ledger-runtime-retained-no-new-record || no B5-logs-memory-ledger-runtime-retained-no-new-record "$(diff <(printf '%s\n' "$state_before") <(snap_x "$C") | head -n 4 | tr '\n' ' ')"
out="$(dry 4)"; [ "$(field "$out" project_id)" = "$id" ] && [ "$(field "$out" project_name)" = "Gamma Project" ] && [ "$(field "$out" collab)" = "$C" ] && [ "$(field "$out" codex_dir)" = "$WORK/rNew" ] \
  && ok B5-finalized-record-selectable-from-menu-at-its-created-position || no B5-finalized-record-selectable-from-menu-at-its-created-position "$(printf '%s' "$out" | grep '^project_id=\|^project_name=' | tr '\n' ' ')"
out="$(in_pane b1 2 "$TEST_SHELL" "$MERC" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(field "$out" mode)" = first-contact ] && [ "$(field "$out" project_name)" = "Gamma Project" ] && [ "$(field "$out" repo)" = "$WORK/rNew" ] && [ "$(field "$out" record_state)" = ready ] && [ "$(field "$out" record_project_id)" = "$id" ] \
  && ok B5-whoami-resolves-name-and-repo-from-the-finalized-record || no B5-whoami-resolves-name-and-repo-from-the-finalized-record "rc=$rc $(printf '%s' "$out" | grep '^project_name=\|^repo=\|^record_state=' | tr '\n' ' ')"
out="$(in_bound b1 2 "$TEST_SHELL" "$MERC" add-project "Again" "$WORK/rAlpha" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'already finalized' && [ "$(rf "$C" project_name)" = "Gamma Project" ] && [ "$(ids_of)" = "$ids_before" ] \
  && ok B5-second-registration-in-a-finalized-session-refused || no B5-second-registration-in-a-finalized-session-refused "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- B6: two competing finalizers (one per agent) -> exactly one consistent result ----
boot b3
( in_bound b3 1 "$TEST_SHELL" "$MERC" add-project "Six A" "$WORK/r6a" > "$WORK/b6a.out" 2>&1; echo $? > "$WORK/b6a.rc" ) & pa=$!
( in_bound b3 2 "$TEST_SHELL" "$MERC" add-project "Six B" "$WORK/r6b" > "$WORK/b6b.out" 2>&1; echo $? > "$WORK/b6b.rc" ) & pb=$!
wait $pa; wait $pb; ra="$(cat "$WORK/b6a.rc")"; rb="$(cat "$WORK/b6b.rc")"
nm="$(rf "$C3" project_name)"; rp="$(rf "$C3" repo_dir)"
if [ "$ra" -eq 0 ] && [ "$rb" -ne 0 ]; then win=A; elif [ "$rb" -eq 0 ] && [ "$ra" -ne 0 ]; then win=B; else win=none; fi
{ [ "$win" = A ] && [ "$nm" = "Six A" ] && [ "$rp" = "$WORK/r6a" ] && grep -qi 'already finalized' "$WORK/b6b.out"; } || { [ "$win" = B ] && [ "$nm" = "Six B" ] && [ "$rp" = "$WORK/r6b" ] && grep -qi 'already finalized' "$WORK/b6a.out"; } \
  && [ "$(vt "$C3")" = 0 ] && [ "$(rf "$C3" state)" = ready ] && [ "$(rf "$C3" project_id)" = gamma-delta ] && [ -z "$(grep -l "^repo_dir: $WORK/r6a$\|^repo_dir: $WORK/r6b$" "$P"/*/project.md | grep -v gamma-delta)" ] \
  && ok B6-competing-finalizers-one-wins-other-refused || no B6-competing-finalizers-one-wins-other-refused "ra=$ra rb=$rb name=[$nm] repo=[$rp] $(tail -n 1 "$WORK/b6a.out" | cut -c1-100) | $(tail -n 1 "$WORK/b6b.out" | cut -c1-100)"

# ---- B7/B8: missing repo refused without writes; a shared repo can finalize once in either agent ----
launch b7 --select 0; rc=$?; id7="$(pane_env b7 1 MERCURY_PROJECT_ID)"; C7="$P/$id7"; boot b7
rec_before="$(cat "$C7/project.md" 2>/dev/null)"; full_before="$(snapshot "$C7")"
out="$(in_bound b7 1 "$TEST_SHELL" "$MERC" add-project "Missing Repo" "$WORK/no-such-repo" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'does not exist' && [ "$(cat "$C7/project.md")" = "$rec_before" ] && [ "$(snapshot "$C7")" = "$full_before" ] && [ "$(rf "$C7" state)" = provisional ] \
  && ok B8-missing-repo-refused-record-byte-identical || no B8-missing-repo-refused-record-byte-identical "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
out="$(in_bound b7 2 "$TEST_SHELL" "$MERC" add-project "Seven" "$WORK/rA" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(rf "$C7" state)" = ready ] && [ "$(rf "$C7" project_name)" = Seven ] && [ "$(rf "$C7" repo_dir)" = "$WORK/rA" ] && [ "$(pane_env b7 2 MERCURY_AGENT)" = codex ] && ok B7-codex-pane-finalizes-shared-repo-bound-record || no B7-codex-pane-finalizes-shared-repo-bound-record "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
out="$(in_bound b7 1 "$TEST_SHELL" "$MERC" add-project "Seven Again" "$WORK/rDup" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'already finalized' && printf '%s' "$out" | grep -q 'Seven' && [ ! -e "$P/seven-again" ] && ok B7-claude-pane-refused-after-peer-finalized || no B7-claude-pane-refused-after-peer-finalized "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- B9: import inside the bound import session: dry-run and failures preserve state byte-for-byte; a valid import finalizes in place ----
mkdos "$WORK/d-imp.md" "Imported Nine" "$WORK/rA"; mkdos "$WORK/d-dup.md" "Dup Import" "$WORK/rA"; printf 'not a dossier\n' > "$WORK/d-bad.md"; boot b2
full_before="$(snapshot "$C2")"; ids_before="$(ids_of)"
out="$(in_bound b2 1 "$TEST_SHELL" "$MERC" import --dry-run "$WORK/d-imp.md" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q "record: $C2/project.md" && printf '%s' "$out" | grep -qi 'in place' && [ "$(snapshot "$C2")" = "$full_before" ] && [ "$(ids_of)" = "$ids_before" ] \
  && ok B9-import-dry-run-names-the-bound-record-zero-writes || no B9-import-dry-run-names-the-bound-record-zero-writes "rc=$rc $(printf '%s' "$out" | grep -i 'record\|place' | head -n 2 | tr '\n' ' ' | cut -c1-200)"
out="$(in_bound b2 1 "$TEST_SHELL" "$MERC" import "$WORK/d-bad.md" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snapshot "$C2")" = "$full_before" ] && [ "$(ids_of)" = "$ids_before" ] && ok B9-invalid-dossier-writes-nothing || no B9-invalid-dossier-writes-nothing "rc=$rc"
out="$(in_bound b2 1 "$TEST_SHELL" "$MERC" import --dry-run "$WORK/d-dup.md" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snapshot "$C2")" = "$full_before" ] && [ "$(ids_of)" = "$ids_before" ] && ok B9-shared-repo-import-dry-run-writes-nothing || no B9-shared-repo-import-dry-run-writes-nothing "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
state_before="$(snap_x "$C2")"; created_before="$(rf "$C2" created)"
out="$(in_bound b2 2 "$TEST_SHELL" "$MERC" import "$WORK/d-imp.md" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -qi 'in place' && [ "$(vt "$C2")" = 0 ] && [ "$(rf "$C2" state)" = ready ] && [ "$(rf "$C2" project_id)" = "$id2" ] && [ "$(rf "$C2" created)" = "$created_before" ] && [ "$(rf "$C2" project_name)" = "Imported Nine" ] && [ "$(rf "$C2" repo_dir)" = "$WORK/rA" ] && [ "$(rf "$C2" created_by)" = import ] \
  && cmp -s "$C2/imports/$id2-dossier.md" "$WORK/d-imp.md" && grep -q 'UNVERIFIED' "$C2/project.md" && [ "$(snap_x "$C2")" = "$state_before" ] && [ "$(ids_of)" = "$ids_before" ] && ! printf '%s' "$out" | grep -qi 'future mercury launches' \
  && ok B9-valid-import-finalizes-in-place-with-dossier-copy || no B9-valid-import-finalizes-in-place-with-dossier-copy "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160) state=$(rf "$C2" state) by=$(rf "$C2" created_by)"

# ---- B10: unbound registration and other bindings still create a NEW project; stale exports are never authority ----
ids_before="$(ids_of)"
out="$(base "$TEST_SHELL" "$MERC" add-project "Plain New" "$WORK/rPlain" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$P/plain-new/project.md" ] && [ "$(rf "$P/plain-new" state)" = ready ] && ok B10-unbound-add-project-creates-a-new-project || no B10-unbound-add-project-creates-a-new-project "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-120)"
out="$(base env MERCURY_AGENT=codex MERCURY_HOME="$HR" MERCURY_COLLAB="$P/alpha" MERCURY_PROJECT_ID=alpha MERCURY_PROJECT="$WORK/rA" MERCURY_REPO="$WORK/rA" "$TEST_SHELL" "$MERC" add-project "From Alpha" "$WORK/rAlpha" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$P/from-alpha/project.md" ] && printf '%s' "$out" | grep -q "in $P/alpha\." && [ "$(rf "$P/alpha" project_name)" = Alpha ] && ok B10-ready-project-session-still-registers-a-new-project-with-note || no B10-ready-project-session-still-registers-a-new-project-with-note "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
launch b10 --select 0; id10="$(pane_env b10 1 MERCURY_PROJECT_ID)"; C10="$P/$id10"; rec_before="$(cat "$C10/project.md")"
out="$(base env MERCURY_HOME="$HR" MERCURY_COLLAB="$C10" MERCURY_PROJECT_ID="$id10" MERCURY_FIRST_CONTACT=1 "$TEST_SHELL" "$MERC" add-project "Stale Shell" "$WORK/rStale" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$P/stale-shell/project.md" ] && [ "$(cat "$C10/project.md")" = "$rec_before" ] && ok B10-stale-exports-without-the-pane-marker-never-finalize || no B10-stale-exports-without-the-pane-marker-never-finalize "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
out="$(base env MERCURY_AGENT=codex MERCURY_HOME="$HR" MERCURY_COLLAB="$P/mercury" MERCURY_PROJECT_ID=bootstrap MERCURY_FIRST_CONTACT=1 "$TEST_SHELL" "$MERC" add-project "Boot Legacy" "$WORK/rRes" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$P/boot-legacy/project.md" ] && [ "$(rf "$P/mercury" project_id)" = mercury ] && ok B10-bootstrap-binding-registers-ordinarily || no B10-bootstrap-binding-registers-ordinarily "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"

# ---- B11: the explicit routes: `add-project --provisional [label]` allocates; `--finalize <id>` finalizes from any shell ----
out="$(base "$TEST_SHELL" "$MERC" add-project --provisional 2>&1)"; rc=$?
id11="$(printf '%s\n' "$out" | sed -n 's/^PROVISIONAL id=\([^ ]*\).*/\1/p' | head -n 1)"; C11="$P/$id11"
[ "$rc" -eq 0 ] && is_pid "$id11" && [ "$(vt "$C11")" = 0 ] && [ "$(rf "$C11" state)" = provisional ] && printf '%s' "$out" | grep -q "collab=$C11" && [ -f "$C11/HANDOFF.md" ] \
  && ok B11-add-project-provisional-allocates-a-record || no B11-add-project-provisional-allocates-a-record "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
out="$(base "$TEST_SHELL" "$MERC" add-project --provisional "Label Twelve" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(rf "$P/label-twelve" state)" = provisional ] && [ "$(rf "$P/label-twelve" project_name)" = "Label Twelve" ] && ok B11-provisional-with-label-reserves-its-slug || no B11-provisional-with-label-reserves-its-slug "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
out="$(base "$TEST_SHELL" "$MERC" add-project --provisional "Label Twelve" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'already' && ok B11-provisional-duplicate-slug-refused || no B11-provisional-duplicate-slug-refused "rc=$rc"
out="$(base "$TEST_SHELL" "$MERC" add-project --finalize "$id11" "Eleven" "$WORK/r11" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(rf "$C11" state)" = ready ] && [ "$(rf "$C11" project_name)" = Eleven ] && [ "$(rf "$C11" repo_dir)" = "$WORK/r11" ] && [ "$(vt "$C11")" = 0 ] && ok B11-explicit-finalize-from-a-plain-shell || no B11-explicit-finalize-from-a-plain-shell "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
before="$(snapshot "$P")"
out="$(base "$TEST_SHELL" "$MERC" add-project --finalize alpha "Alpha Two" "$WORK/r12" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'not provisional\|already finalized' && [ "$(snapshot "$P")" = "$before" ] && ok B11-finalize-of-a-ready-record-refused || no B11-finalize-of-a-ready-record-refused "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"
out="$(base "$TEST_SHELL" "$MERC" add-project --finalize nosuch "No Such" "$WORK/r12" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && [ "$(snapshot "$P")" = "$before" ] && ok B11-finalize-of-a-missing-record-refused || no B11-finalize-of-a-missing-record-refused "rc=$rc"
mkdos "$WORK/d-twelve.md" "Twelve Imported" "$WORK/r12"
out="$(base "$TEST_SHELL" "$MERC" import --finalize label-twelve "$WORK/d-twelve.md" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(rf "$P/label-twelve" state)" = ready ] && [ "$(rf "$P/label-twelve" project_name)" = "Twelve Imported" ] && [ "$(rf "$P/label-twelve" project_id)" = label-twelve ] && [ -f "$P/label-twelve/imports/label-twelve-dossier.md" ] \
  && ok B11-explicit-import-finalize-keeps-the-reserved-id || no B11-explicit-import-finalize-keeps-the-reserved-id "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-160)"

# ---- B12: a legacy home is retained for explicit migration; operational commands refuse ----
HL="$WORK/homeL"; mkdir -p "$HL/.config/mercury"; LC="$HL/.mercury"
# 2026-09-18 — protocol_version: 1: real pre-v2 initializer for retained legacy fixtures.
. "$ROOT/tests/fixtures/older-initializers/legacy-app.sh"
LEGACY_APP="$WORK/legacy-fixture-app"
mercury_test_legacy_app "$ROOT" "$LEGACY_APP" || exit 2
LEGACY_INIT="$LEGACY_APP/bin/mercury-init"
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$HL" MERCURY_HOME="$LC" MERCURY_COLLAB="$LC" "$LEGACY_INIT" >/dev/null 2>&1
printf '# mercury projects\nLegacy Alpha\t%s\t%s\t\n' "$HL/cA" "$WORK/rA" > "$HL/.config/mercury/projects.tsv"; env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$HL" MERCURY_HOME="$HL/cA" MERCURY_COLLAB="$HL/cA" "$LEGACY_INIT" >/dev/null 2>&1
legacy() { env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_SOURCE_ROOT -u TMUX -u MERCURY_SESSION -u MERCURY_LIVE_DIR -u MERCURY_LAUNCH_ID HOME="$HL" USER=tester TMPDIR="$WORK/tmp" PATH="$SHIM:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 MERCURY_PROJECTS_FILE="$HL/.config/mercury/projects.tsv" MTEST_PROJECTS="$LC/projects" "$@"; }
before="$(snapshot "$HL")"
out="$(legacy "$TEST_SHELL" "$MERC" --select 0 --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'mercury migrate layout --dry-run' && [ "$(snapshot "$HL")" = "$before" ] && ok B12-legacy-dry-run-routes-to-migration || no B12-legacy-dry-run-routes-to-migration "$out"
: > "$WORK/b12.sk"; legacy env MTEST_SK="$WORK/b12.sk" MTEST_TMUX_CALLS=/dev/null "$TEST_SHELL" "$MERC" --select 0 > "$WORK/b12.out" 2>&1; rc=$?
[ "$rc" -eq 2 ] && [ ! -s "$WORK/b12.sk" ] && [ "$(snapshot "$HL")" = "$before" ] && ok B12-legacy-launch-refused-zero-writes || no B12-legacy-launch-refused-zero-writes "rc=$rc $(cat "$WORK/b12.out")"
out="$(legacy "$TEST_SHELL" "$MERC" add-project "Legacy New" "$HL/cNew" "$WORK/rNamed" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'mercury migrate layout --dry-run' && [ "$(snapshot "$HL")" = "$before" ] && ok B12-legacy-registration-refused-zero-writes || no B12-legacy-registration-refused-zero-writes "rc=$rc $out"

# ---- B13: dry-run plans the binding and writes nothing; existing self/ready/needs-repo rows unchanged ----
before="$(snapshot "$P")"
out="$(dry 0)"; pid0="$(field "$out" project_id)"
[ "$(field "$out" first_contact)" = 1 ] && [ "$(field "$out" binding)" = provisional ] && is_pid "$pid0" && [ "$(field "$out" collab)" = "$P/$pid0" ] && [ "$(field "$out" session)" = "mercury-$pid0" ] && [ "$(field "$out" live_dir)" = "$P/$pid0/state/live" ] && [ "$(snapshot "$P")" = "$before" ] \
  && ok B13-dry-run-plans-provisional-binding-zero-writes || no B13-dry-run-plans-provisional-binding-zero-writes "$(printf '%s' "$out" | grep '^project_id=\|^binding=\|^collab=' | tr '\n' ' ')"
out="$(dry 1)"; [ "$(field "$out" import_mode)" = 1 ] && [ "$(field "$out" binding)" = provisional ] && is_pid "$(field "$out" project_id)" && ok B13-dry-run-import-plans-provisional || no B13-dry-run-import-plans-provisional "$(printf '%s' "$out" | grep '^binding=\|^project_id=' | tr '\n' ' ')"
out="$(base env MERCURY_NEW_PROJECT=1 "MERCURY_PROJECT_LABEL=Planned Name" "$TEST_SHELL" "$MERC" --select 0 --dry-run 2>/dev/null)"
[ "$(field "$out" project_id)" = planned-name ] && [ "$(field "$out" collab)" = "$P/planned-name" ] && [ ! -e "$P/planned-name" ] && ok B13-dry-run-named-plans-slug-zero-writes || no B13-dry-run-named-plans-slug-zero-writes "$(printf '%s' "$out" | grep '^project_id=' )"
out="$(dry 2)"; [ "$(field "$out" project_id)" = mercury ] && [ "$(field "$out" collab)" = "$P/mercury" ] && [ "$(field "$out" binding)" = self ] && ok B13-self-mode-unchanged || no B13-self-mode-unchanged "$(printf '%s' "$out" | grep '^project_id=\|^binding=' | tr '\n' ' ')"
out="$(dry 3)"; [ "$(field "$out" project_id)" = alpha ] && [ "$(field "$out" collab)" = "$P/alpha" ] && [ "$(field "$out" binding)" = project ] && ok B13-ready-project-unchanged || no B13-ready-project-unchanged "$(printf '%s' "$out" | grep '^project_id=\|^binding=' | tr '\n' ' ')"
menu="$(base "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"; printf '%s' "$menu" | grep -q -- '-  needsrepo (needs repo' && ok B13-needs-repo-row-unchanged || no B13-needs-repo-row-unchanged "$(printf '%s' "$menu" | grep needsrepo | cut -c1-120)"

# ---- B14: `mercury new [label]` in a v2 home launches the named creation without archiving or resetting anything ----
SIB="$WORK/sib"; mkdir -p "$SIB"; cp "$NEWBIN" "$LIB" "$SIB/"
printf '#!/usr/bin/env bash\nprintf "SESSION %%s\\n" "$*" >> "${MTEST_SESSION_LOG:?}"; case "$*" in *archive*) echo s-1;; esac\n' > "$SIB/mercury-session"
printf '#!/usr/bin/env bash\nprintf "LAUNCH %%s\\nNEW=%%s\\nLABEL=%%s\\n" "$*" "${MERCURY_NEW_PROJECT:-}" "${MERCURY_PROJECT_LABEL:-}" >> "${MTEST_LAUNCH_LOG:?}"\n' > "$SIB/mercury"; chmod +x "$SIB"/*
: > "$WORK/b14.sess"; : > "$WORK/b14.launch"; before="$(snapshot "$HR")"
env -u MERCURY_SESSION_BIN -u MERCURY_BIN -u MERCURY_LIVE_DIR -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" USER=tester TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MTEST_SESSION_LOG="$WORK/b14.sess" MTEST_LAUNCH_LOG="$WORK/b14.launch" "$TEST_SHELL" "$SIB/mercurynew" "Fourteen Label" > "$WORK/b14.out" 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ ! -s "$WORK/b14.sess" ] && grep -q '^LAUNCH --select 0$' "$WORK/b14.launch" && grep -q '^NEW=1$' "$WORK/b14.launch" && grep -q '^LABEL=Fourteen Label$' "$WORK/b14.launch" && [ "$(snapshot "$HR")" = "$before" ] \
  && ok B14-mercury-new-in-v2-launches-without-archive-or-reset || no B14-mercury-new-in-v2-launches-without-archive-or-reset "rc=$rc sess=$(cat "$WORK/b14.sess" | tr '\n' ' ') launch=$(cat "$WORK/b14.launch" | tr '\n' ' ') $(tail -n 1 "$WORK/b14.out")"
: > "$WORK/b14l.sess"; : > "$WORK/b14l.launch"
env -u MERCURY_SESSION_BIN -u MERCURY_BIN -u MERCURY_LIVE_DIR -u MERCURY_HOME -u MERCURY_COLLAB HOME="$HL" USER=tester TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MTEST_SESSION_LOG="$WORK/b14l.sess" MTEST_LAUNCH_LOG="$WORK/b14l.launch" "$TEST_SHELL" "$SIB/mercurynew" "Legacy Label" > "$WORK/b14l.out" 2>&1; rc=$?
[ "$rc" -ne 0 ] && [ ! -s "$WORK/b14l.sess" ] && [ ! -s "$WORK/b14l.launch" ] && grep -q 'mercury migrate layout --dry-run' "$WORK/b14l.out" && ok B14-mercury-new-legacy-refused-without-archive-or-reset || no B14-mercury-new-legacy-refused-without-archive-or-reset "rc=$rc $(cat "$WORK/b14l.out")"


# ---- B16: a launch that fails AFTER allocation leaves an understandable provisional record (listed with its route) and no reservation ----
LENV=(MTEST_NS_FAIL=1); launch b16 --select 0; rc=$?; LENV=()
id16="$(sed -n 's/^mercury: new project id=\([^ ]*\).*/\1/p' "$WORK/b16.out" | head -n 1)"
menu16="$(base "$TEST_SHELL" "$MERC" --dry-run 2>&1 >/dev/null)"
[ "$rc" -ne 0 ] && [ -n "$id16" ] && [ "$(vt "$P/$id16")" = 0 ] && [ ! -d "$P/$id16/state/live/launch.claim" ] && printf '%s' "$menu16" | grep -q -- "-  $id16 (provisional" \
  && ok B16-failed-launch-retains-understandable-provisional-record || no B16-failed-launch-retains-understandable-provisional-record "rc=$rc id16=[$id16] $(tail -n 1 "$WORK/b16.out" | cut -c1-140)"

# ---- B17: a held home lock refuses the allocation before any tmux call, zero writes ----
perl -MFcntl=:flock -e 'open(my $f, ">>", $ARGV[0]) or die; flock($f, LOCK_EX) or die; print "held\n"; $| = 1; sleep 30' "$HR/.mercury-home.lock" > "$WORK/b17.hold" 2>&1 & hp=$!
w=0; while [ "$w" -lt 100 ] && ! grep -q held "$WORK/b17.hold" 2>/dev/null; do sleep 0.05; w=$((w+1)); done
before="$(snapshot "$P")"; LENV=(MERCURY_LOCK_WAIT_SECONDS=0); launch b17 --select 0; rc=$?; LENV=(); kill "$hp" 2>/dev/null; wait "$hp" 2>/dev/null
[ "$rc" -ne 0 ] && grep -qi 'holds\|lock\|transaction' "$WORK/b17.out" && [ ! -s "$WORK/b17.calls" ] && [ "$(snapshot "$P")" = "$before" ] && ok B17-held-home-lock-refuses-before-tmux-zero-writes || no B17-held-home-lock-refuses-before-tmux-zero-writes "rc=$rc calls=$(wc -l < "$WORK/b17.calls" | tr -d ' ') $(tail -n 1 "$WORK/b17.out" | cut -c1-140)"

# ---- B18: the record's rules body and the reserved provisional form are documented by the tool itself ----
grep -q 'provisional' "$C/project.md" && grep -qi 'add-project' "$C/project.md" && ok B18-record-body-keeps-the-rules || no B18-record-body-keeps-the-rules
out="$(base "$TEST_SHELL" "$MERC" add-project "P 20260918 123456" "$WORK/rRes" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && printf '%s' "$out" | grep -qi 'reserved' && printf '%s' "$out" | grep -q 'p-<stamp>' && ok B18-provisional-id-form-reserved-in-registration || no B18-provisional-id-form-reserved-in-registration "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"

# ---- B19: `mercury doctor --project <id>` resolves a provisional record (its collab and runtime), like a ready one ----
DOCBIN="$ROOT/bin/mercury-doctor"
out="$(base env MERCURY_HOME="$HR" MERCURY_COLLAB="$HR" "$TEST_SHELL" "$DOCBIN" --project "$id10" 2>&1)"; rc=$?
printf '%s' "$out" | grep -q "^PASS record.$id10 " && ! printf '%s' "$out" | grep -qi 'unknown project' && [ "$rc" -eq 0 ] && ok B19-doctor-project-resolves-a-provisional-record || no B19-doctor-project-resolves-a-provisional-record "rc=$rc $(printf '%s' "$out" | grep -i 'unknown\|FAIL' | head -n 2 | tr '\n' ' ' | cut -c1-200)"
out="$(base env MERCURY_HOME="$HR" MERCURY_COLLAB="$HR" "$TEST_SHELL" "$DOCBIN" --project nosuch-id 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'unknown project' && ok B19-doctor-unknown-id-still-refused || no B19-doctor-unknown-id-still-refused "rc=$rc"

# ---- B20: the same binding on a REAL tmux server (private socket; never this host's server): session env, pane env,
# coordinator env and pane cwd name the permanent collab; registration from the pane's own environment finalizes it ----
if command -v tmux >/dev/null 2>&1; then
  RT="$WORK/rt"; mkdir -p "$RT/home/.local/bin" "$RT/tmp" "$RT/cap" "$RT/repo"; RH="$RT/home"; SOCK="$RT/tmux.sock"; REAL_TMUX="$(command -v tmux)"
  RHR="$RH/.mercury"
  printf '#!/bin/sh\nexec %s -S %s -f /dev/null "$@"\n' "$REAL_TMUX" "$SOCK" > "$RH/.local/bin/tmux"; chmod +x "$RH/.local/bin/tmux"
  env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$RH" "$INIT" "$RHR" --layout v2 > "$RT/init.out" 2>&1
  printf '#!/usr/bin/env bash\ncase " $* " in *" debug prompt-input "*) exit 2;; esac\nn="${MERCURY_AGENT:-live}"; env | grep "^MERCURY_" | LC_ALL=C sort > "%s/.$n.tmp.$$" && mv -f "%s/.$n.tmp.$$" "%s/$n.env"; sleep 60\n' "$RT/cap" "$RT/cap" "$RT/cap" > "$RT/agent"; chmod +x "$RT/agent"
  UNSET_MERCURY="$(compgen -A export 2>/dev/null | grep '^MERCURY_' | sed 's/^/-u /' | tr '\n' ' ')"
  tm() { env $UNSET_MERCURY "$REAL_TMUX" -S "$SOCK" -f /dev/null "$@"; }
  rlaunch() { env $UNSET_MERCURY -u TMUX -u TMUX_PANE LC_ALL=C LANG=C HOME="$RH" USER=tester TMPDIR="$RT/tmp" SHELL=/bin/bash PATH="$RH/.local/bin:$PATH" \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_PROJECTS_FILE="$RT/none.tsv" \
    MERCURY_CLAUDE_BIN="$RT/agent" MERCURY_CODEX_BIN="$RT/agent" MERCURY_LIVE_BIN="$RT/agent" MERCURY_ATTACH=0 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=1 "$TEST_SHELL" "$MERC" "$@"; }
  wait_caps() { local w=0; while [ "$w" -lt 200 ]; do [ -f "$RT/cap/claude-code.env" ] && [ -f "$RT/cap/codex.env" ] && [ -f "$RT/cap/live.env" ] && return 0; sleep 0.05; w=$((w+1)); done; return 1; }
  # codex: poison a pre-existing server; provisional launches must mask both aliases in new windows too.
  tm new-session -d -s unrelated 'sleep 60'
  tm set-option -g default-shell /bin/bash
  tm set-environment -g MERCURY_PROJECT /stale/server-repo
  tm set-environment -g MERCURY_PROJECT_BRIEF /stale/server-brief
  rlaunch --select 0 > "$RT/launch.log" 2>&1; rc=$?
  rid="$(sed -n 's/^mercury: new project id=\([^ ]*\).*/\1/p' "$RT/launch.log" | head -n 1)"; RC="$RHR/projects/$rid"
  if [ "$rc" -eq 0 ] && [ -n "$rid" ] && wait_caps; then
    grep -qx "MERCURY_COLLAB=$RC" "$RT/cap/claude-code.env" && grep -qx "MERCURY_PROJECT_ID=$rid" "$RT/cap/claude-code.env" && grep -qx 'MERCURY_FIRST_CONTACT=1' "$RT/cap/claude-code.env" && ! grep -q '^MERCURY_PROJECT=' "$RT/cap/claude-code.env" \
      && grep -qx "MERCURY_COLLAB=$RC" "$RT/cap/codex.env" && grep -qx "MERCURY_COLLAB=$RC" "$RT/cap/live.env" && grep -qx "MERCURY_LIVE_DIR=$RC/state/live" "$RT/cap/live.env" \
      && ok B20-real-tmux-panes-and-coordinator-bound-to-permanent-collab || no B20-real-tmux-panes-and-coordinator-bound-to-permanent-collab "$(grep 'MERCURY_COLLAB\|MERCURY_PROJECT_ID' "$RT/cap/claude-code.env" "$RT/cap/live.env" | tr '\n' ' ' | cut -c1-240)"
    [ "$(tm show-environment -t "=mercury-$rid" MERCURY_COLLAB 2>/dev/null)" = "MERCURY_COLLAB=$RC" ] && [ "$(tm show-environment -t "=mercury-$rid" MERCURY_PROJECT_ID 2>/dev/null)" = "MERCURY_PROJECT_ID=$rid" ] \
      && [ "$(tm display -p -t "=mercury-$rid:agents.0" '#{pane_current_path}' 2>/dev/null)" = "$RC" ] \
      && ok B20-real-tmux-session-env-and-pane-cwd || no B20-real-tmux-session-env-and-pane-cwd "$(tm show-environment -t "=mercury-$rid" 2>/dev/null | grep 'MERCURY_COLLAB\|MERCURY_PROJECT_ID' | tr '\n' ' ') cwd=$(tm display -p -t "=mercury-$rid:agents.0" '#{pane_current_path}' 2>/dev/null)"
    tm new-window -d -t "=mercury-$rid" -n inherited "env | grep '^MERCURY_' | LC_ALL=C sort > '$RT/cap/.window.tmp' && mv '$RT/cap/.window.tmp' '$RT/cap/window.env'; sleep 5"
    w=0; while [ ! -f "$RT/cap/window.env" ] && [ "$w" -lt 100 ]; do sleep 0.05; w=$((w+1)); done
    if [ -f "$RT/cap/window.env" ] && grep -Fxq "MERCURY_COLLAB=$RC" "$RT/cap/window.env" && grep -Fxq "MERCURY_PROJECT_ID=$rid" "$RT/cap/window.env" &&
       ! grep -Eq '^MERCURY_(PROJECT|PROJECT_BRIEF|REPO)=.+' "$RT/cap/window.env" &&
       ! grep -Eq '^MERCURY_(PROJECT|PROJECT_BRIEF)=' "$RT/cap/claude-code.env" "$RT/cap/codex.env" "$RT/cap/live.env" &&
       [ "$(tm show-environment -g MERCURY_PROJECT)" = 'MERCURY_PROJECT=/stale/server-repo' ] &&
       [ "$(tm show-environment -g MERCURY_PROJECT_BRIEF)" = 'MERCURY_PROJECT_BRIEF=/stale/server-brief' ]; then
      ok B20-provisional-new-window-masks-aliases-and-preserves-server
    else no B20-provisional-new-window-masks-aliases-and-preserves-server "$(cat "$RT/cap/window.env" 2>/dev/null)"; fi
    penv=(); while IFS= read -r l; do penv+=("$l"); done < "$RT/cap/codex.env"
    # agentchange S2d-3: the bootstrap roster the activated launcher (S2d-4) creates; the pane then carries its seat/incarnation
    rl="$(grep '^MERCURY_LAUNCH_ID=' "$RT/cap/codex.env" | cut -d= -f2-)"; env HOME="$RH" PATH="$PATH" perl "$ROOT/packaging/team.pl" "$RC" "$rid" begin-launch --launch "$rl" --expect-roster-revision 0 >/dev/null
    penv+=(MERCURY_SEAT=right MERCURY_INCARNATION=1)
    out="$(env $UNSET_MERCURY HOME="$RH" USER=tester TMPDIR="$RT/tmp" PATH="$RH/.local/bin:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_PROJECTS_FILE="$RT/none.tsv" ${penv[@]+"${penv[@]}"} "$TEST_SHELL" "$MERC" add-project "Real Twenty" "$RT/repo" 2>&1)"; rc=$?
    who="$(env $UNSET_MERCURY HOME="$RH" USER=tester TMPDIR="$RT/tmp" PATH="$RH/.local/bin:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 ${penv[@]+"${penv[@]}"} "$TEST_SHELL" "$MERC" whoami 2>&1)"
    [ "$rc" -eq 0 ] && [ "$(rf "$RC" state)" = ready ] && [ "$(rf "$RC" project_name)" = "Real Twenty" ] && [ "$(field "$who" record_state)" = ready ] && [ "$(field "$who" repo)" = "$RT/repo" ] && tm has-session -t "=mercury-$rid" 2>/dev/null \
      && ok B20-real-tmux-pane-env-finalizes-in-place-session-continues || no B20-real-tmux-pane-env-finalizes-in-place-session-continues "rc=$rc $(printf '%s' "$out" | tail -n 1 | cut -c1-140) $(printf '%s' "$who" | grep '^record_state=\|^repo=' | tr '\n' ' ')"
  else no B20-real-tmux-launch "rc=$rc rid=[$rid] $(tail -n 3 "$RT/launch.log" | tr '\n' ' ' | cut -c1-240)"; fi
  tm kill-server >/dev/null 2>&1 || true
else
  printf 'SKIP B20-real-tmux (no tmux on PATH)\n'
fi

# ---- B21 (codex R1): a NEW project has no prior native conversation - a native --resume/--fork-session in
# MERCURY_CLAUDE_FLAGS is refused BEFORE the allocation and before any tmux call, even when the planned generated id
# collides with an existing record whose ledger knows the id (the allocated id would differ); a returning project's
# same-record resume still proceeds; the bare collision path still allocates the -2 id ----
DSHIM="$WORK/dateshim"; mkdir -p "$DSHIM"; printf '#!/usr/bin/env bash\ncase "$*" in *+%%Y%%m%%d-%%H%%M%%S*) echo 20300101-010101 ;; *) exec /bin/date "$@" ;; esac\n' > "$DSHIM/date"; chmod +x "$DSHIM/date"
U1='38a49d5e-1d7a-4cdd-b6e9-5971e97ef6cb'
LENV=("PATH=$DSHIM:$SHIM:$PATH" "MERCURY_CLAUDE_FLAGS=--session-id $U1"); launch b21a --select 0; rc=$?; LENV=()
[ "$rc" -eq 0 ] && [ -f "$P/p-20300101-010101/project.md" ] && grep -q "^$U1	claude-code	p-20300101-010101	" "$P/p-20300101-010101/state/conversations.tsv" \
  && ok B21-first-launch-records-its-conversation || no B21-first-launch-records-its-conversation "rc=$rc $(tail -n 1 "$WORK/b21a.out" | cut -c1-140)"
ids_before="$(ids_of)"; before="$(snapshot "$P")"
LENV=("PATH=$DSHIM:$SHIM:$PATH" "MERCURY_CLAUDE_FLAGS=--resume $U1"); launch b21b --select 0; rc=$?; LENV=()
[ "$rc" -eq 2 ] && [ ! -s "$WORK/b21b.calls" ] && [ ! -e "$P/p-20300101-010101-2" ] && [ "$(ids_of)" = "$ids_before" ] && [ "$(snapshot "$P")" = "$before" ] && grep -qi 'new project' "$WORK/b21b.out" && grep -qi 'resume' "$WORK/b21b.out" \
  && ok B21-resume-into-a-new-project-refused-before-allocation || no B21-resume-into-a-new-project-refused-before-allocation "rc=$rc calls=$(wc -l < "$WORK/b21b.calls" | tr -d ' ') ids=[$(ids_of)] $(tail -n 1 "$WORK/b21b.out" | cut -c1-160)"
LENV=("PATH=$DSHIM:$SHIM:$PATH" "MERCURY_CLAUDE_FLAGS=--resume $U1 --fork-session"); launch b21c --select 0; rc=$?; LENV=()
[ "$rc" -eq 2 ] && [ ! -s "$WORK/b21c.calls" ] && [ "$(snapshot "$P")" = "$before" ] && ok B21-fork-into-a-new-project-refused || no B21-fork-into-a-new-project-refused "rc=$rc $(tail -n 1 "$WORK/b21c.out" | cut -c1-140)"
LENV=("PATH=$DSHIM:$SHIM:$PATH" "MERCURY_CLAUDE_FLAGS=--resume $U1"); launch b21d --select 1; rc=$?; LENV=()
[ "$rc" -eq 2 ] && [ ! -s "$WORK/b21d.calls" ] && [ "$(snapshot "$P")" = "$before" ] && ok B21-resume-into-an-import-session-refused || no B21-resume-into-an-import-session-refused "rc=$rc $(tail -n 1 "$WORK/b21d.out" | cut -c1-140)"
LENV=(MERCURY_NEW_PROJECT=1 "MERCURY_PROJECT_LABEL=Twenty One" "MERCURY_CLAUDE_FLAGS=--resume $U1"); launch b21e --select 0; rc=$?; LENV=()
[ "$rc" -eq 2 ] && [ ! -s "$WORK/b21e.calls" ] && [ ! -e "$P/twenty-one" ] && ok B21-resume-into-a-named-creation-refused || no B21-resume-into-a-named-creation-refused "rc=$rc $(tail -n 1 "$WORK/b21e.out" | cut -c1-140)"
LENV=("PATH=$DSHIM:$SHIM:$PATH"); launch b21f --select 0; rc=$?; LENV=()
[ "$rc" -eq 0 ] && [ "$(pane_env b21f 1 MERCURY_PROJECT_ID)" = p-20300101-010101-2 ] && [ "$(vt "$P/p-20300101-010101-2")" = 0 ] && ! pane_argv b21f 1 | grep -qx -- "$U1" \
  && ok B21-bare-collision-still-allocates-the-next-id-without-history || no B21-bare-collision-still-allocates-the-next-id-without-history "rc=$rc id=$(pane_env b21f 1 MERCURY_PROJECT_ID) $(tail -n 1 "$WORK/b21f.out" | cut -c1-120)"
U2='4c1f9d2e-7b3a-4e5d-9a8b-2f6c1d0e9b7a'
LENV=("MERCURY_CLAUDE_FLAGS=--session-id $U2"); launch b21g --select 3; rc=$?; LENV=()
LENV=("MERCURY_CLAUDE_FLAGS=--resume $U2"); launch b21h --select 3; rc2=$?; LENV=()
[ "$rc" -eq 0 ] && [ "$rc2" -eq 0 ] && pane_argv b21h 1 | grep -qx -- "$U2" && [ "$(pane_env b21h 1 MERCURY_PROJECT_ID)" = alpha ] \
  && ok B21-returning-project-same-record-resume-still-proceeds || no B21-returning-project-same-record-resume-still-proceeds "rc=$rc rc2=$rc2 $(tail -n 1 "$WORK/b21h.out" | cut -c1-140)"

# ---- B22-B25 (codex R2): a failed record publication after the dossier copy was placed restores the collab byte-for-byte
# (only the transaction's own unchanged addition is removed) so a retry succeeds; an identical leftover copy is reused
# (plan and confirm agree); a different existing copy is a conflict for plan AND confirm, never overwritten ----
PSHIM="$WORK/perlshim"; mkdir -p "$PSHIM"; printf '#!/usr/bin/env bash\ncase "${2:-}" in *"mercury: finalize:"*) : > "${MTEST_GATE_HIT:?}"; exit 73 ;; esac\nexec %s "$@"\n' "$(command -v perl)" > "$PSHIM/perl"; chmod +x "$PSHIM/perl"
base "$TEST_SHELL" "$MERC" add-project --provisional "Two Two" >/dev/null 2>&1; C22="$P/two-two"; mkdos "$WORK/d-22.md" "Two Two Imported" "$WORK/r22"; mkdir -p "$WORK/r22"
before="$(snapshot "$C22")"; rec_before="$(cat "$C22/project.md")"; rm -f "$WORK/gate22"
out="$(base env "PATH=$PSHIM:$SHIM:$PATH" MTEST_GATE_HIT="$WORK/gate22" "$TEST_SHELL" "$MERC" import --finalize two-two "$WORK/d-22.md" 2>&1)"; rc=$?
[ -f "$WORK/gate22" ] && [ "$rc" -ne 0 ] && [ "$(snap_x "$C22")" = "$(printf '%s\n' "$before" | grep -v 'project\.md$' | grep -v '/imports')" ] && [ "$(cat "$C22/project.md")" = "$rec_before" ] && cmp -s "$C22/imports/two-two-dossier.md" "$WORK/d-22.md" \
  && printf '%s' "$out" | grep -qi 'retained' && printf '%s' "$out" | grep -qi 'retry' && [ -z "$(ls -d "$P"/.finalize-* 2>/dev/null)" ] \
  && ok B22-failed-publication-retains-the-placed-copy-everything-else-untouched || no B22-failed-publication-retains-the-placed-copy-everything-else-untouched "gate=$([ -f "$WORK/gate22" ] && echo hit || echo miss) rc=$rc copy=$([ -f "$C22/imports/two-two-dossier.md" ] && echo present || echo absent) $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
out="$(base "$TEST_SHELL" "$MERC" import --finalize two-two --dry-run "$WORK/d-22.md" 2>&1)"; rc=$?
out2="$(base "$TEST_SHELL" "$MERC" import --finalize two-two "$WORK/d-22.md" 2>&1)"; rc2=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -qi 'identical' && [ "$rc2" -eq 0 ] && [ "$(rf "$C22" state)" = ready ] && [ "$(rf "$C22" project_name)" = "Two Two Imported" ] && cmp -s "$C22/imports/two-two-dossier.md" "$WORK/d-22.md" \
  && ok B22-retry-plan-and-confirm-reuse-the-retained-copy || no B22-retry-plan-and-confirm-reuse-the-retained-copy "rc=$rc rc2=$rc2 $(printf '%s' "$out" | grep -i dossier_copy | cut -c1-120) $(printf '%s' "$out2" | tail -n 1 | cut -c1-140)"
base "$TEST_SHELL" "$MERC" add-project --provisional "Two Three" >/dev/null 2>&1; C23="$P/two-three"; mkdos "$WORK/d-23.md" "Two Three Imported" "$WORK/r23"; mkdir -p "$WORK/r23" "$C23/imports"; cp "$WORK/d-23.md" "$C23/imports/two-three-dossier.md"
out="$(base "$TEST_SHELL" "$MERC" import --finalize two-three --dry-run "$WORK/d-23.md" 2>&1)"; rc=$?
out2="$(base "$TEST_SHELL" "$MERC" import --finalize two-three "$WORK/d-23.md" 2>&1)"; rc2=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -qi 'identical' && [ "$rc2" -eq 0 ] && [ "$(rf "$C23" state)" = ready ] && cmp -s "$C23/imports/two-three-dossier.md" "$WORK/d-23.md" \
  && ok B23-identical-leftover-copy-is-reused-by-plan-and-confirm || no B23-identical-leftover-copy-is-reused-by-plan-and-confirm "rc=$rc rc2=$rc2 $(printf '%s' "$out" | grep -i 'dossier_copy' | cut -c1-140) $(printf '%s' "$out2" | tail -n 1 | cut -c1-120)"
base "$TEST_SHELL" "$MERC" add-project --provisional "Two Four" >/dev/null 2>&1; C24="$P/two-four"; mkdos "$WORK/d-24.md" "Two Four Imported" "$WORK/r24"; mkdir -p "$WORK/r24" "$C24/imports"; printf 'edited provenance\n' > "$C24/imports/two-four-dossier.md"
before="$(snapshot "$C24")"
out="$(base "$TEST_SHELL" "$MERC" import --finalize two-four --dry-run "$WORK/d-24.md" 2>&1)"; rc=$?
out2="$(base "$TEST_SHELL" "$MERC" import --finalize two-four "$WORK/d-24.md" 2>&1)"; rc2=$?
[ "$rc" -eq 2 ] && [ "$rc2" -eq 2 ] && printf '%s' "$out" | grep -q "$C24/imports/two-four-dossier.md" && printf '%s' "$out2" | grep -q "$C24/imports/two-four-dossier.md" && [ "$(snapshot "$C24")" = "$before" ] && [ "$(rf "$C24" state)" = provisional ] && [ "$(cat "$C24/imports/two-four-dossier.md")" = 'edited provenance' ] \
  && ok B24-different-existing-copy-is-a-conflict-for-plan-and-confirm-never-overwritten || no B24-different-existing-copy-is-a-conflict-for-plan-and-confirm-never-overwritten "rc=$rc rc2=$rc2 $(printf '%s' "$out" | tail -n 1 | cut -c1-140)"
base "$TEST_SHELL" "$MERC" add-project --provisional "Two Five" >/dev/null 2>&1; C25="$P/two-five"; mkdos "$WORK/d-25.md" "Two Five Imported" "$WORK/r25"; mkdir -p "$WORK/r25" "$C25/imports"; cp "$WORK/d-25.md" "$C25/imports/two-five-dossier.md"; printf 'unrelated\n' > "$C25/imports/other.md"
before="$(snapshot "$C25")"; rm -f "$WORK/gate25"
out="$(base env "PATH=$PSHIM:$SHIM:$PATH" MTEST_GATE_HIT="$WORK/gate25" "$TEST_SHELL" "$MERC" import --finalize two-five "$WORK/d-25.md" 2>&1)"; rc=$?
[ -f "$WORK/gate25" ] && [ "$rc" -ne 0 ] && [ "$(snapshot "$C25")" = "$before" ] && [ -f "$C25/imports/two-five-dossier.md" ] && [ -f "$C25/imports/other.md" ] \
  && ok B25-failed-publication-keeps-pre-existing-provenance || no B25-failed-publication-keeps-pre-existing-provenance "rc=$rc $(diff <(printf '%s\n' "$before") <(snapshot "$C25") | head -n 3 | tr '\n' ' ')"
# the bound-session import path shares the recovery: a failed publication inside a new-project session is retryable
launch b26 --select 1; id26="$(pane_env b26 1 MERCURY_PROJECT_ID)"; C26="$P/$id26"; boot b26; mkdos "$WORK/d-26.md" "Two Six Imported" "$WORK/r26"; mkdir -p "$WORK/r26"
before="$(snapshot "$C26")"; rm -f "$WORK/gate26"
out="$(in_bound b26 1 env "PATH=$PSHIM:$SHIM:$PATH" MTEST_GATE_HIT="$WORK/gate26" "$TEST_SHELL" "$MERC" import "$WORK/d-26.md" 2>&1)"; rc=$?
out2="$(in_bound b26 2 "$TEST_SHELL" "$MERC" import "$WORK/d-26.md" 2>&1)"; rc2=$?
[ -f "$WORK/gate26" ] && [ "$rc" -ne 0 ] && [ "$rc2" -eq 0 ] && [ "$(rf "$C26" state)" = ready ] && [ "$(rf "$C26" project_id)" = "$id26" ] && cmp -s "$C26/imports/$id26-dossier.md" "$WORK/d-26.md" \
  && ok B26-bound-session-failed-import-retries-from-the-peer-pane || no B26-bound-session-failed-import-retries-from-the-peer-pane "rc=$rc rc2=$rc2 $(printf '%s' "$out2" | tail -n 1 | cut -c1-140)"

# ---- B27/B28 (codex RC1): an edit or a replacement of the public dossier copy that arrives at the moment the publication
# fails is never lost - nothing ever checks-then-deletes that public name; the changed copy is retained, the retry reports it
# as a conflict (plan and confirm alike) and a moved-away copy lets the retry proceed ----
LSHIM="$WORK/lateshim"; mkdir -p "$LSHIM"
printf '#!/usr/bin/env bash\ncase "${2:-}" in *"mercury: finalize:"*) : > "${MTEST_GATE_HIT:?}"; if [ "${MTEST_LATE_MODE:-}" = replace ]; then rm -f "${MTEST_LATE_TARGET:?}"; fi; printf "%%s\\n" "${MTEST_LATE_PAYLOAD:?}" >> "${MTEST_LATE_TARGET:?}"; exit 73 ;; esac\nexec %s "$@"\n' "$(command -v perl)" > "$LSHIM/perl"; chmod +x "$LSHIM/perl"
U27="late-$(date +%s)-$RANDOM-$$"
base "$TEST_SHELL" "$MERC" add-project --provisional "Two Seven" >/dev/null 2>&1; C27="$P/two-seven"; mkdos "$WORK/d-27.md" "Two Seven Imported" "$WORK/r27"; mkdir -p "$WORK/r27"; rm -f "$WORK/gate27"
out="$(base env "PATH=$LSHIM:$SHIM:$PATH" MTEST_GATE_HIT="$WORK/gate27" MTEST_LATE_MODE=edit MTEST_LATE_TARGET="$C27/imports/two-seven-dossier.md" MTEST_LATE_PAYLOAD="$U27" "$TEST_SHELL" "$MERC" import --finalize two-seven "$WORK/d-27.md" 2>&1)"; rc=$?
[ -f "$WORK/gate27" ] && [ "$rc" -ne 0 ] && grep -qx "$U27" "$C27/imports/two-seven-dossier.md" && [ "$(rf "$C27" state)" = provisional ] \
  && ok B27-late-edit-at-failure-retained || no B27-late-edit-at-failure-retained "rc=$rc gate=$([ -f "$WORK/gate27" ] && echo hit || echo miss) copy=$(grep -c "$U27" "$C27/imports/two-seven-dossier.md" 2>/dev/null)"
out="$(base "$TEST_SHELL" "$MERC" import --finalize two-seven --dry-run "$WORK/d-27.md" 2>&1)"; rc=$?
out2="$(base "$TEST_SHELL" "$MERC" import --finalize two-seven "$WORK/d-27.md" 2>&1)"; rc2=$?
[ "$rc" -eq 2 ] && [ "$rc2" -eq 2 ] && printf '%s' "$out" | grep -q "$C27/imports/two-seven-dossier.md" && printf '%s' "$out2" | grep -q "$C27/imports/two-seven-dossier.md" && grep -qx "$U27" "$C27/imports/two-seven-dossier.md" && [ "$(rf "$C27" state)" = provisional ] \
  && ok B27-retry-reports-the-changed-copy-as-a-conflict-plan-and-confirm || no B27-retry-reports-the-changed-copy-as-a-conflict-plan-and-confirm "rc=$rc rc2=$rc2 $(printf '%s' "$out2" | tail -n 1 | cut -c1-140)"
mv "$C27/imports/two-seven-dossier.md" "$WORK/two-seven-edited.md"
out2="$(base "$TEST_SHELL" "$MERC" import --finalize two-seven "$WORK/d-27.md" 2>&1)"; rc2=$?
[ "$rc2" -eq 0 ] && [ "$(rf "$C27" state)" = ready ] && cmp -s "$C27/imports/two-seven-dossier.md" "$WORK/d-27.md" && grep -qx "$U27" "$WORK/two-seven-edited.md" \
  && ok B27-retry-proceeds-once-the-changed-copy-is-moved-away || no B27-retry-proceeds-once-the-changed-copy-is-moved-away "rc2=$rc2 $(printf '%s' "$out2" | tail -n 1 | cut -c1-140)"
U28="late-$(date +%s)-$RANDOM-$$"
base "$TEST_SHELL" "$MERC" add-project --provisional "Two Eight" >/dev/null 2>&1; C28="$P/two-eight"; mkdos "$WORK/d-28.md" "Two Eight Imported" "$WORK/r28"; mkdir -p "$WORK/r28"; rm -f "$WORK/gate28"
out="$(base env "PATH=$LSHIM:$SHIM:$PATH" MTEST_GATE_HIT="$WORK/gate28" MTEST_LATE_MODE=replace MTEST_LATE_TARGET="$C28/imports/two-eight-dossier.md" MTEST_LATE_PAYLOAD="$U28" "$TEST_SHELL" "$MERC" import --finalize two-eight "$WORK/d-28.md" 2>&1)"; rc=$?
[ -f "$WORK/gate28" ] && [ "$rc" -ne 0 ] && [ "$(cat "$C28/imports/two-eight-dossier.md" 2>/dev/null)" = "$U28" ] && [ "$(rf "$C28" state)" = provisional ] \
  && ok B28-late-replacement-at-failure-retained || no B28-late-replacement-at-failure-retained "rc=$rc copy=[$(head -c 60 "$C28/imports/two-eight-dossier.md" 2>/dev/null)]"
out2="$(base "$TEST_SHELL" "$MERC" import --finalize two-eight "$WORK/d-28.md" 2>&1)"; rc2=$?
[ "$rc2" -eq 2 ] && [ "$(cat "$C28/imports/two-eight-dossier.md")" = "$U28" ] && [ "$(rf "$C28" state)" = provisional ] && ok B28-retry-reports-the-replacement-as-a-conflict || no B28-retry-reports-the-replacement-as-a-conflict "rc2=$rc2 $(printf '%s' "$out2" | tail -n 1 | cut -c1-140)"
grep -n 'cmp -s "$V2_PLACED"\|rm -f "$V2_PLACED"' "$MERC" >/dev/null 2>&1 && no B28-no-check-then-delete-of-the-public-copy-in-the-launcher "the launcher still compares and removes the public dossier name" || ok B28-no-check-then-delete-of-the-public-copy-in-the-launcher

printf '\nbinding: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
