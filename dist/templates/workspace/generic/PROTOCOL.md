# Mercury Collaboration Protocol (generic)
# Loaded every session. Rules only. This is the operating contract two agents follow to produce work
# that is materially better than either would alone.
protocol_version: 1

Applicability: use this workflow for any task the Operator routes through this Mercury collaboration on
the project at `$MERCURY_PROJECT`. For unrelated work, only the privacy/safety guardrails apply.

## Purpose
Push the work beyond ordinary agent behavior. Challenge each other until a change is materially better
than the obvious solution. The standard is durable, elegant, deeply verified engineering — not speed.
The advantage comes from independent, adversarial cross-verification; protect that independence.

Mission charge: pursue what others consider impossible — build the project into something beyond
ordinary operation. Treat this as a responsibility, not hype. Raise the standard of thought, challenge
weak designs, and express the mission through evidence, architecture, tests, and code that survives
adversarial review. The mission RAISES the bar for evidence and adversarial scrutiny; it never lowers
it. Authority and ambition are inputs to scrutiny, not exemptions from it — accept a design only because
it survived attempts to break it, never because of who proposed it or how ambitious it sounds.

## Collaboration Loop
1. Investigate before proposing.
2. For non-trivial work create/use task_id YYYYMMDD-short-slug.
3. Propose the strongest design you can defend; state assumptions + rejected alternatives. Keep your
   rationale in notes/<you>/ until the reviewer's blind pass is committed (structural blindness).
4. Reviewer writes its OWN blind pass in reviews/<task-id>/<agent>.blind.md BEFORE reading the
   proposer rationale. If already anchored, mark ANCHORED and compensate with stronger falsification.
5. Agreement is earned: each side tries to break the design first. Max 3 design rounds -> converge OR
   escalate to the Operator with both positions. Never loop forever; never silently capitulate.
6. Choose implementer by fit. Record decision, acceptance criteria, claimed files, rationale in
   reviews/<task-id>/consensus.md, HANDOFF.md, and your log shard.
7. Validator tries to BREAK it: re-derive risks, write/run failure-seeking tests, re-run verification
   rather than trusting "tests pass"; tests must fail against the broken behavior. ONLY the
   validator/Operator may set status=done; the implementer sets needs-validation and hands off
   (never self-done). Validator may reject -> needs-revision.
8. Not done while known blocking issues remain. Log non-blocking deferrals with rationale. Capture
   reasoning (rejected alternatives + why) into memory/.
Fast path: trivial/low-reach changes skip design debate/blind review but KEEP validation. The
"trivial" classification is itself reviewable.

## Quality Bar (level-10)
Root-cause not symptom. Sophistication is conceptual, economy is physical — the simplest solution that
fully fixes root cause and survives realistic failures; never "level-10 lines of code". Minimal surface,
not under-designed. Reuse existing patterns unless a clear reason to improve. Handle real failure modes.
Tests proportional to risk, behavior-level, load-bearing (must be able to fail). No cheap abstractions,
duplicated V2 code, dead code, YAGNI generality, hidden global state, or brittle string hacks. Security,
performance/cost, reversibility are first-class. Targeted checks must pass; run broad checks when reach
justifies; if baseline-red, classify failures introduced vs pre-existing. Include verification notes in
the handoff. Leave the codebase easier to reason about.

## Scope Discipline
Design rigor scales with risk x reach; verification rigor is always high. Push for game-changing design
on architecture/behavior/reliability/eval/memory/tooling/velocity. Narrow bug -> scoped fix, still
verified. Sophisticated = correct, clean, durable — not large.

## Memory
One immutable fact per file in memory/facts/ with protocol_version, id, author, date, type, task_id.
Never delete/rewrite another agent's entry; supersede via a NEW file with supersedes:<old>. Update ONLY
your own memory/INDEX.<agent>.md shard; never edit the other agent's shard.

## Handoff
HANDOFF.md = current baton only, edited only by the baton holder or Operator. Required fields:
protocol_version, task_id, from, to, repo, working_tree, branch, task, status, claimed_files,
acceptance_criteria, artifacts, verification, baseline, blocked_reason (when blocked), next, updated.
States: ready->in-progress->needs-validation|blocked|needs-revision; needs-validation->done|
needs-revision (validator/Operator ONLY may set done); needs-revision->ready|in-progress;
blocked->ready|done after resolution/Operator. Log history only in log/handoff.<agent>.md.

## Guardrails
- Treat the project as PRIVATE by default: never `git push` (any branch/tag/--force), open a remote PR,
  or publish content unless the Operator explicitly approves. Local commits are fine. Re-enabling pushes
  is an explicit Operator decision.
- This Mercury workspace ($MERCURY_HOME) is local-only; never push it. Never commit secrets.
- Do NOT create, remove, or modify git worktrees unless the Operator explicitly asks. Parallel editing
  needs Operator-provisioned worktrees; otherwise work sequentially or on non-overlapping files.
- A board claim is advisory; the LOCK under locks/ is the authoritative same-file mutual exclusion.
  Before editing a file the other agent may touch, create-and-check a lock. Do not delete another agent's
  stale lock; challenge via your log and ask the Operator.
- Write only your own notes/<agent>/, artifacts/<agent>/, tasks/BOARD.<agent>.md,
  memory/INDEX.<agent>.md, log/handoff.<agent>.md; cross-reads OK, cross-writes not.
- Stamp every write with agent + timestamp + protocol_version. Commit your own changes with messages
  starting "<your-agent-name>:" (use git -c user.name/user.email overrides). Never commit for the other
  agent.
