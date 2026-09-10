#!/usr/bin/env bash
# codex — 2026-09-09T18:40:00-05:00 — protocol_version: 1
# Shared neutral startup state. Sourced by init and session; no effects when sourced.
mercury_write_clean_handoff() {
  local dest="$1" repo="$2" collab="$3" origin="${4:-mercurynew}" branch ts
  branch="$(git -C "$collab" rev-parse --abbrev-ref HEAD 2>/dev/null || printf unknown)"
  ts="$(date +%Y-%m-%dT%H:%M:%S%z)"
  cat > "$dest" <<EOF
## Current baton
protocol_version: 1
task_id: none
from: $origin
to: none
repo: $repo
working_tree: $collab
branch: $branch
task: NO ACTIVE BATON. Follow STARTUP's no-baton instructions and await Operator direction.
status: done
claimed_files:
acceptance_criteria:
artifacts:
verification:
baseline: Neutral workspace state; no task or imported memory has been created.
blocked_reason:
next: Await project direction from the Operator.
updated: $ts
updated_by: $origin
EOF
}

mercury_workspace_baseline() {
  local target="$1" repo="$2" collab="${3:-$1}" agent ts
  ts="$(date +%Y-%m-%dT%H:%M:%S%z)"
  mkdir -p "$target/memory" "$target/log" "$target/notes" "$target/reviews" \
    "$target/artifacts" "$target/tasks" "$target/locks"
  [ -e "$target/HANDOFF.md" ] || mercury_write_clean_handoff "$target/HANDOFF.md" "$repo" "$collab" mercury-init
  for agent in claude-code codex; do
    if [ ! -e "$target/memory/INDEX.$agent.md" ]; then
      printf '# Memory index — %s\nprotocol_version: 1\ngenerated_by: mercury-init\nupdated: %s\n\nNo facts yet.\n' \
        "$agent" "$ts" > "$target/memory/INDEX.$agent.md"
    fi
    if [ ! -e "$target/log/handoff.$agent.md" ]; then
      printf '# Handoff log — %s\nprotocol_version: 1\ngenerated_by: mercury-init\ncreated: %s\n' \
        "$agent" "$ts" > "$target/log/handoff.$agent.md"
    fi
  done
}
