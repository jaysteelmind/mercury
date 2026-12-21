#!/usr/bin/env bash
# 2026-09-21 — protocol_version: 1: capture direct tmux startup payloads.
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-18 — protocol_version: 1
# S6b: canonical launch bindings; stale aliases scrubbed in agents, coordinator and new windows.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TS="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/home"; HR="$H/.mercury"; mkdir -p "$H/.local/bin" "$WORK/tmp" "$WORK/repo"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
cat > "$H/.local/bin/tmux" <<'SHIM'
#!/usr/bin/env bash
# Capture the actual startup payload, excluding PATH setup and the return-to-shell footer.
if [ "${1:-}" = respawn-pane ]; then
  set -- send-keys -t "$4" -l "$(printf '%s\n' "$5" | sed -n '2p')"
fi
case "$1" in
 has-session) exit 1;;
 show-environment) printf '%s\n' 'MERCURY_PROJECT=/stale/server-repo' 'MERCURY_PROJECT_BRIEF=/stale/server-brief';;
 new-session) printf '%s\n' "$@" > "$CAP/session"; printf '%s\n' '%0 $1';;
 split-window) printf '%s\n' '%1';;
 send-keys) [ "${4:-}" != -l ] || printf '%s\n' "$5" >> "$CAP/commands";;
 -V) printf 'tmux 3.4\n';;
esac
exit 0
SHIM
chmod +x "$H/.local/bin/tmux"
base() { env -i HOME="$H" USER=tester PATH="$H/.local/bin:$PATH" TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_LAUNCH_CLAIM_WAIT_SECONDS=0 "$@"; }
base "$TS" "$ROOT/bin/mercury-init" "$HR" --layout v2 > "$WORK/init.log" 2>&1 || { cat "$WORK/init.log"; exit 1; }
base "$TS" "$ROOT/bin/mercury" add-project Alpha "$WORK/repo" > "$WORK/add.log" 2>&1 || { cat "$WORK/add.log"; exit 1; }
argv() { local c="$1"; case "$c" in *'&& exec env '*) c="${c#*&& exec env }";; 'env '*) c="${c#env }";; esac; eval "set -- $c"; printf '%s\n' "$@"; }
value() { awk -v k="$1=" 'index($0,k)==1{v=substr($0,length(k)+1)} END{print v}'; }
for mode in self project new import; do
 case "$mode" in self) sel=2; expected="$HR";; project) sel=3; expected="$WORK/repo";; new) sel=0; expected="";; import) sel=1; expected="";; esac
 cap="$WORK/$mode"; mkdir -p "$cap"; : > "$cap/commands"
 base env CAP="$cap" MERCURY_PROJECT=/stale/shell-repo MERCURY_PROJECT_BRIEF=/stale/shell-brief MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_CLAUDE_FLAGS= MERCURY_CODEX_FLAGS= MERCURY_ATTACH=0 MERCURY_INITIAL_SEND_SETTLE_SECONDS=0 "$TS" "$ROOT/bin/mercury" --select "$sel" > "$cap/out" 2>&1; rc=$?
 [ "$rc" -eq 0 ] && [ "$(wc -l < "$cap/commands" | tr -d ' ')" -eq 4 ] && ok "A1-$mode-launch" || { no "A1-$mode-launch" "rc=$rc $(tail -n 2 "$cap/out")"; continue; }
 i=0
 while IFS= read -r cmd; do
  i=$((i+1)); args="$(argv "$cmd")"
  if ! printf '%s\n' "$args" | grep -Eq '^MERCURY_PROJECT=|^MERCURY_PROJECT_BRIEF=' && printf '%s\n' "$args" | grep -qx MERCURY_PROJECT && printf '%s\n' "$args" | grep -qx MERCURY_PROJECT_BRIEF; then ok "A2-$mode-command-$i-aliases-scrubbed"; else no "A2-$mode-command-$i-aliases-scrubbed"; fi
  if printf '%s\n' "$args" | grep -Fxq "$ROOT/bin/mercury-panel"; then
    # The record binding is the first pair after the executable. Runtime
    # arguments follow it; the last pair is not the project identity.
    panel_args="$(printf '%s\n' "$args" | awk -v p="$ROOT/bin/mercury-panel" '$0==p{hit=1;next} hit{print}')"
    collab="$(printf '%s\n' "$panel_args" | sed -n '1p')"; id="$(printf '%s\n' "$panel_args" | sed -n '2p')"
    [ -n "$id" ] && [ "$collab" = "$HR/projects/$id" ] && ok "A3-$mode-panel-explicit-record-binding" || no "A3-$mode-panel-explicit-record-binding" "$args"
  else
    repo="$(printf '%s\n' "$args" | value MERCURY_REPO)"; id="$(printf '%s\n' "$args" | value MERCURY_PROJECT_ID)"; collab="$(printf '%s\n' "$args" | value MERCURY_COLLAB)"
    [ "$repo" = "$expected" ] && [ -n "$id" ] && [ "$collab" = "$HR/projects/$id" ] && ok "A3-$mode-command-$i-canonical-binding" || no "A3-$mode-command-$i-canonical-binding" "repo=$repo id=$id collab=$collab"
  fi
 done < "$cap/commands"
 # Empty overrides are permitted session tombstones: prevent old server globals entering new windows.
 if ! grep -Eq '^MERCURY_PROJECT=.|^MERCURY_PROJECT_BRIEF=.' "$cap/session" && [ "$(value MERCURY_REPO < "$cap/session")" = "$expected" ]; then ok "A4-$mode-session-no-legacy-values"; else no "A4-$mode-session-no-legacy-values"; fi
 done
# whoami derives brief from the authoritative record without a deprecated environment alias.
out="$(base env MERCURY_AGENT=codex MERCURY_HOME="$HR" MERCURY_COLLAB="$HR/projects/alpha" MERCURY_PROJECT_ID=alpha MERCURY_REPO="$WORK/repo" MERCURY_APP="$ROOT" "$TS" "$ROOT/bin/mercury" whoami 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -Fxq "brief=$HR/projects/alpha/project.md" && printf '%s\n' "$out" | grep -Fxq "repo=$WORK/repo" && ok A5-whoami-record-without-alias || no A5-whoami-record-without-alias "rc=$rc $out"
printf '\nalias-retirement: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
