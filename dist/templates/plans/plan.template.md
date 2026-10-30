# Mercury plan
plan_id: @@PLAN_ID@@
title: @@TITLE@@
autonomy: off
created: @@CREATED@@

# A multi-phase plan the coordinator can walk once autonomy is turned on. Each phase is implemented by one
# agent and validated by the other; the coordinator advances only on the expected agent's HANDOFF
# transition for the exact phase, with a bounded revision loop. Edit the phases below, then `mercury plan`
# controls initiate/advance.
#
# Optional per-phase field `validation_artifact:` — a workspace-relative path (e.g. reviews/<id>-p1.md).
# When present it is a HARD completion gate: the coordinator will NOT honor the validator's `done` until
# that file exists (status alone is never sufficient). Omit it when a phase needs no declared artifact.
# Must be a relative path with no '..' component.

## Phase 1
phase_id: 1
title: First phase — implement
implementer: claude-code
validator: jaiharness
acceptance: describe exactly what "done" requires (e.g. the review verdict in the artifact below)
max_revision_rounds: 3
validation_artifact: reviews/@@PLAN_ID@@-phase1.md

## Phase 2
phase_id: 2
title: Second phase — implement
implementer: claude-code
validator: jaiharness
acceptance: describe exactly what "done" requires
max_revision_rounds: 3
