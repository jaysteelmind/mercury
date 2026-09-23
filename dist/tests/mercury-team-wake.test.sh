#!/usr/bin/env bash
# codex — 2026-09-21 — protocol_version: 1
set -euo pipefail
# claude-code — 2026-09-22 — protocol_version: 1: negated greps never trip set -e; assert absence explicitly.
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
if grep -q PRIVATE "$HOME/sent"; then echo "FAIL unexpected match: grep -q PRIVATE \"\$HOME/sent\""; exit 1; fi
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
# claude-code — 2026-09-22 — protocol_version: 1: role changes tell each agent its own new role.
: > "$HOME/sent"
printf '{"revision":4,"phase":"formed","lead":"claude-code","reviewer":"codex"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
grep '^codex ' "$HOME/sent" | grep -q 'you (codex) are now the REVIEWER'
grep '^claude-code ' "$HOME/sent" | grep -q 'you (claude-code) are now the LEAD'
grep -q 'lead=claude-code reviewer=codex' "$HOME/sent"
# Formation may come from agreeing competition ballots, not the Operator: never claim provenance.
if grep -qi 'operator made' "$HOME/sent"; then echo "FAIL unexpected match: grep -qi 'operator made' \"\$HOME/sent\""; exit 1; fi
if grep -q 'Competition authorizes' "$HOME/sent"; then echo "FAIL unexpected match: grep -q 'Competition authorizes' \"\$HOME/sent\""; exit 1; fi
grep -q 'mercury team status' "$HOME/sent"
grep -q 'handoff$' "$HOME/sent"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
printf '{"revision":5,"phase":"formed","lead":"codex","reviewer":"claude-code"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 4
grep '^codex ' "$HOME/sent" | tail -n 1 | grep -q 'now the LEAD'
printf '{"revision":6,"phase":"unassigned","lead":"unassigned","reviewer":"unassigned"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 6
tail -n 2 "$HOME/sent" | grep -c 'roles are now unassigned' | grep -qx 2
if grep -qi 'operator made' "$HOME/sent"; then echo "FAIL unexpected match: grep -qi 'operator made' \"\$HOME/sent\""; exit 1; fi
: > "$HOME/sent"; rm -f "$LIVE_DIR"/last-team-*
printf '{"revision":0,"phase":"unassigned","lead":"unassigned","reviewer":"unassigned"}\n' > "$HOME/status.json"
poll_team_state
test ! -s "$HOME/sent"
printf '{"revision":7,"phase":"formed","lead":"codex","reviewer":"codex"}\n' > "$HOME/status.json"
poll_team_state
test "$(wc -l < "$HOME/sent")" -eq 2
if grep -q 'are now the' "$HOME/sent"; then echo "FAIL unexpected match: grep -q 'are now the' \"\$HOME/sent\""; exit 1; fi
grep -q 'expected phase=formed revision=7' "$HOME/sent"
echo 'PASS phase changes wake both agents once without blind content; malformed state ignored; disable respected'
echo 'PASS role changes give each agent its own role once; cleared roles wake both; initial state stays silent; invalid roles get the generic prompt'
