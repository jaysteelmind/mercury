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

# S3c (claude-code - 2026-09-15 - protocol_version: 1): shared by the launcher (registration/import), init and migrate.
# The record body's contract section: what the header means, what may be edited, and where tooling lives.
mercury_record_rules_body() {
  printf '%s\n' '' '## Rules' \
    '- The header (the `key: value` lines above the first blank line) is the machine record. `project_id` is immutable and' \
    '  equals this directory name; `project_name` and `repo_dir` may be edited here and are read at use time (`mercury' \
    '  whoami`); `state` is one of provisional, active, ready, needs-repo, archived (needs-repo until the repository' \
    '  exists); `created`, `created_by` (init, add-project, import, migrate) and `finalized` are written by Mercury.' \
    '- Everything below the first blank line is the editable brief; Mercury never parses it.' \
    '- A record that fails validation (`mercury doctor`: record.<id>) is listed unnumbered in the menu and never launched.' \
    '- This directory holds ONLY this project'"'"'s Mercury coordination state (HANDOFF.md, log/, memory/, notes/, state/,' \
    '  sessions/). Tooling and docs are NOT here: `mercury whoami` names the app tree and the resolved STARTUP/PROTOCOL documents.'
}

# S3c revision 2 (claude-code - 2026-09-15 - protocol_version: 1): the baseline with lstat semantics for trees that may
# carry Operator links. A component that exists in ANY form (regular file, directory, link - dangling or not) is left
# alone and never written through; a file under a linked or non-directory parent is skipped; only absent components
# are created. Prints one line per creation: `d<TAB>rel` or `f<TAB>rel`, so a caller can journal exactly what it made.
mercury_baseline_nofollow() { # DIR REPO COLLAB
  local target="$1" repo="$2" collab="${3:-$1}" agent ts d f parent
  ts="$(date +%Y-%m-%dT%H:%M:%S%z)"
  for d in memory log notes reviews artifacts tasks locks; do
    if [ -L "$target/$d" ] || [ -e "$target/$d" ]; then continue; fi
    mkdir "$target/$d" || return 1; printf 'd\t%s\n' "$d"
  done
  if [ ! -L "$target/HANDOFF.md" ] && [ ! -e "$target/HANDOFF.md" ]; then
    mercury_write_clean_handoff "$target/HANDOFF.md" "$repo" "$collab" mercury-init || return 1; printf 'f\tHANDOFF.md\n'
  fi
  for agent in claude-code codex; do
    for f in "memory/INDEX.$agent.md" "log/handoff.$agent.md"; do
      parent="${f%/*}"
      [ -d "$target/$parent" ] && [ ! -L "$target/$parent" ] || continue
      if [ -L "$target/$f" ] || [ -e "$target/$f" ]; then continue; fi
      case "$f" in
        memory/*) printf '# Memory index — %s\nprotocol_version: 1\ngenerated_by: mercury-init\nupdated: %s\n\nNo facts yet.\n' "$agent" "$ts" > "$target/$f" || return 1 ;;
        log/*) printf '# Handoff log — %s\nprotocol_version: 1\ngenerated_by: mercury-init\ncreated: %s\n' "$agent" "$ts" > "$target/$f" || return 1 ;;
      esac
      printf 'f\t%s\n' "$f"
    done
  done
}

