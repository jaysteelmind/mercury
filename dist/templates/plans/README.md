# Mercury plan templates (shipped)

Plan templates live here and SHIP with the generic installer. Live plan INSTANCES live in `plans/`
(local-state, never shipped) and coordinator-owned state in `state/plans/` (local-state). A fresh
install has an empty `plans/` and starts no autonomous plan until an Operator creates one.

A plan is generic data the two agents fill in — ordered phases, each with an implementer, a validator,
an acceptance contract, and a state (pending -> in-progress -> needs-validation -> done, with a bounded
needs-revision loop). See the converged plan design for the phase-walker contract.

Finished plans remain inspectable until explicitly archived. Preview with
`mercury plan archive --finished --dry-run`, then use `mercury plan archive --finished`
or `mercury plan archive PLAN_ID`. The preview is an observation without locks;
the real run checks each plan again. Only valid complete or aborted plans can be
archived. Unfinished, busy, malformed or conflicting work is reported and retained.
Bulk output names each result and returns nonzero if any plan is blocked; earlier
successes remain archived.

The archive preserves exact state and spec copies, the original state file and a
durable receipt under `state/plan-archive/`. Specs and existing event logs remain in
place. `mercury plan history PLAN_ID` lists committed archives and prepared attempts,
their age and locations; use the displayed `--after` command for another page.
Nothing is automatically deleted. An interrupted preparation can leave a retained
attempt alongside current state. Inspect it and explicitly retry archive; damaged
history needs inspection before a rerun. A partial/uncertain outcome means the
pointer or state may have moved and names the bundle to inspect.

List, show, status, doctor and the dashboard distinguish archived history from
current state. Archived plans never cause walking or restore old participants.
To start a plan with committed history, explicitly use
`mercury plan start PLAN_ID --rerun-archived`. Current participants and authorization
still apply. Backups must retain the archive indexes and bundles together; content
hashes preserve committed-history meaning after a copy or restore.

Agent-change admission permits at most 16 retained current plan state records and
has one three-second validation budget. Exceeding the record limit names the
archive command; unfinished plans must be resolved and cannot be archived.
If a smaller set exceeds the budget during plan inspection, archive eligible
finished records and inspect `mercury plan validate PLAN_ID` for the named plan.
Retrying alone does not clear accumulated history. The archive itself has no
16-record retention limit and is not scanned by admission.

A busy plan lock reports its exact path. Let a live operation finish. If the lock
persists after Mercury has stopped, inspect it and remove only a confirmed stale
empty lock before retrying. Archive never reclaims a lock or advances or aborts
work to obtain one. Prepared-attempt cleanup is an explicit Operator decision.
