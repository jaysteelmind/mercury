<!-- codex — 2026-09-18T20:02:14-05:00 — protocol_version: 1: canonical lock repository -->
# Locks — same-file mutual exclusion (create/delete files only; never shared-edit a blob)
Filename: <task-id>--<area>.lock.md
Schema (YAML frontmatter):
  protocol_version: 1
  task_id: <id>
  owner: claude-code | codex
  created: <ISO-8601>
  expires: <ISO-8601>
  repo: $MERCURY_REPO
  claims: [ <repo-relative paths> ]
  reason: <why same-file protection is needed>
Stale-lock rule: if `expires` has passed, the OTHER agent may NOT delete it. Write a challenge note in
your own log/handoff.<agent>.md and ask the Operator to clear/extend. Owner or Operator deletes it
when released. (Operator-mediated / manual for now — see PROTOCOL.md.)
