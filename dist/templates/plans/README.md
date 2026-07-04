# Mercury plan templates (shipped)

Plan templates live here and SHIP with the generic installer. Live plan INSTANCES live in `plans/`
(local-state, never shipped) and coordinator-owned state in `state/plans/` (local-state). A fresh
install has an empty `plans/` and starts no autonomous plan until an Operator creates one.

A plan is generic data the two agents fill in — ordered phases, each with an implementer, a validator,
an acceptance contract, and a state (pending -> in-progress -> needs-validation -> done, with a bounded
needs-revision loop). See the converged plan design for the phase-walker contract.
