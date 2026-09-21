#!/usr/bin/env bash
# codex — 2026-09-21 — protocol_version: 1
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "$0")/.." && pwd -P)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
export HOME="$WORK/home" MERCURY_HOME="$WORK/home/.mercury" MERCURY_COLLAB="$WORK/home/.mercury/projects/test"
mkdir -p "$MERCURY_COLLAB/state/live" "$WORK/bin"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$ROOT/bin/mercury-live" > "$WORK/functions"
source "$WORK/functions"
LIVE_SELF_DIR="$WORK/bin"
printf '#!/usr/bin/env bash\ncat "$HOME/status.json"\n' > "$LIVE_SELF_DIR/mercury-team"
chmod +x "$LIVE_SELF_DIR/mercury-team"
printf 'PRIVATE sealed solution\n' > "$COLLAB/state/team.json"
deliver_or_queue_prompt() { printf '%s\n' "$*" >> "$HOME/sent"; }
printf '{"revision":1,"phase":"submissions"}\n' > "$HOME/status.json"
declare -F poll_team_state >/dev/null || { echo 'FAIL missing team wake polling'; exit 1; }
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
! grep -q PRIVATE "$HOME/sent"
grep -q 'mercury team status' "$HOME/sent"
grep -q 'handoff$' "$HOME/sent"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
printf '{"revision":2,"phase":"scoring"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
grep -q 'expected phase=scoring revision=2' "$HOME/sent"
printf 'invalid\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
AUTO_HANDOFF=0
printf '{"revision":3,"phase":"formed"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
AUTO_HANDOFF=1
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 6
echo 'PASS phase changes wake both agents once without blind content; malformed state ignored; disable respected'
