#!/usr/bin/env bash
# 2026-10-29 — protocol_version: 1: codex -> jaiharness agent identity migration of existing collaborations.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/home"; HR="$H/.mercury"; mkdir -p "$H/.local/bin" "$WORK/tmp" "$WORK/repo"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
printf '#!/bin/sh\nexit 1\n' > "$H/.local/bin/tmux"; chmod +x "$H/.local/bin/tmux"
base() { env -i HOME="$H" USER=tester PATH="$H/.local/bin:$PATH" TMPDIR="$WORK/tmp" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_HOME="$HR" "$@"; }
base bash "$ROOT/bin/mercury-init" "$HR" --layout v2 > "$WORK/init.log" 2>&1 || { cat "$WORK/init.log"; exit 1; }
base bash "$ROOT/bin/mercury" add-project Alpha "$WORK/repo" > "$WORK/add.log" 2>&1 || { cat "$WORK/add.log"; exit 1; }
C="$(ls -d "$HR"/projects/*/ | grep -v '/mercury/$' | head -n 1)"; C="${C%/}"
[ -f "$C/project.md" ] || { echo "no project collab"; exit 1; }

# A collaboration written by a codex-era Mercury.
plant() {
  mkdir -p "$C/state/inbox/codex" "$C/state/live" "$C/notes/codex" "$C/reviews/t1" "$C/memory" "$C/log" "$C/tasks"
  printf '# Memory index — codex\n' > "$C/memory/INDEX.codex.md"
  printf '# Handoff log — codex\nold codex entry\n' > "$C/log/handoff.codex.md"
  printf 'board\n' > "$C/tasks/BOARD.codex.md"
  printf 'note about codex\n' > "$C/notes/codex/n.md"
  printf 'wake\n' > "$C/state/inbox/codex/1.md"
  printf 'blind\n' > "$C/reviews/t1/codex.blind.md"
  printf 'x\n' > "$C/state/live/last-team-codex"; printf 'x\n' > "$C/state/live/queued-codex-l-1.prompts"; printf 'x\n' > "$C/state/live/last-team-claude-code"
  printf '{"lead":"claude-code","reviewer":"codex","history":[{"lead":"codex","reason":"Operator: codex leads — café"}],"scores":{"codex":{"total":4}}}\n' > "$C/state/team.json"
  printf '{"required_agents":["codex","claude-code"],"ready":{"codex":"a"},"standing_lead":"codex","task":{"request":"ask codex"}}\n' > "$C/state/workflow.json"
  printf 'protocol_version: 1\ntask_id: t1\nfrom: claude-code\nto: codex\ntask: hand codex the review\nupdated_by: codex\n' > "$C/HANDOFF.md"
}
plant
snap() { (cd "$C" && find . -type f -print0 | sort -z | xargs -0 sha256sum) > "$1"; }
snap "$WORK/before"

out="$(base bash "$ROOT/bin/mercury" migrate agents --dry-run 2>&1)"; rc=$?
snap "$WORK/after-dry"
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'DRY_RUN PASS writes=0 planned=13' && cmp -s "$WORK/before" "$WORK/after-dry" \
  && ok MA1-dry-run-plans-without-writes || no MA1-dry-run "rc=$rc $(printf '%s' "$out" | tail -n 2)"

out="$(base bash "$ROOT/bin/mercury" migrate agents --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'CONFIRM PASS' && ok MA2-confirm || no MA2-confirm "rc=$rc $out"
[ -f "$C/memory/INDEX.jaiharness.md" ] && [ -f "$C/log/handoff.jaiharness.md" ] && [ -f "$C/tasks/BOARD.jaiharness.md" ] \
  && [ -f "$C/notes/jaiharness/n.md" ] && [ -f "$C/state/inbox/jaiharness/1.md" ] && [ -f "$C/reviews/t1/jaiharness.blind.md" ] \
  && [ -z "$(find "$C" -name '*codex*' | grep -v '/state/live/' )" ] && ok MA3-shards-renamed || no MA3-shards "$(find "$C" -name '*codex*')"
grep -q 'old codex entry' "$C/log/handoff.jaiharness.md" && grep -q 'note about codex' "$C/notes/jaiharness/n.md" \
  && ok MA4-history-text-kept || no MA4-history-text
python3 - "$C" <<'PY' && ok MA5-exact-agent-values-renamed || no MA5-exact-values
import json, sys
c = sys.argv[1]
t = json.load(open(f'{c}/state/team.json')); w = json.load(open(f'{c}/state/workflow.json'))
assert t['reviewer'] == 'jaiharness' and t['history'][0]['lead'] == 'jaiharness', t
assert t['history'][0]['reason'] == 'Operator: codex leads — café', t
assert t['scores'] == {'jaiharness': {'total': 4}}, t
assert w['required_agents'] == ['jaiharness', 'claude-code'] and w['ready'] == {'jaiharness': 'a'}, w
assert w['standing_lead'] == 'jaiharness' and w['task']['request'] == 'ask codex', w
PY
grep -qx 'to: jaiharness' "$C/HANDOFF.md" && grep -qx 'updated_by: jaiharness' "$C/HANDOFF.md" && grep -qx 'task: hand codex the review' "$C/HANDOFF.md" \
  && ok MA6-handoff-routing-renamed || no MA6-handoff "$(cat "$C/HANDOFF.md")"
[ ! -e "$C/state/live/last-team-codex" ] && [ ! -e "$C/state/live/queued-codex-l-1.prompts" ] && [ -e "$C/state/live/last-team-claude-code" ] \
  && ok MA7-old-live-state-removed-only || no MA7-live "$(ls "$C/state/live")"
out="$(base bash "$ROOT/bin/mercury" migrate agents --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'NOTHING to migrate' && ok MA8-idempotent || no MA8-idempotent "rc=$rc $out"

out="$(base bash "$ROOT/bin/mercury" migrate agents --rollback 2>&1)"; rc=$?
snap "$WORK/rolled"
[ "$rc" -eq 0 ] && cmp -s "$WORK/before" "$WORK/rolled" && ok MA9-rollback-restores-bytes || no MA9-rollback "rc=$rc $out $(diff "$WORK/before" "$WORK/rolled" | head -n 5)"

printf 'y\n' > "$C/memory/INDEX.jaiharness.md"
out="$(base bash "$ROOT/bin/mercury" migrate agents --confirm 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -q 'both' && [ -f "$C/memory/INDEX.codex.md" ] && [ -f "$C/log/handoff.codex.md" ] \
  && ok MA10-conflict-refused-before-writes || no MA10-conflict "rc=$rc $out"

printf 'passed %s failed %s\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
