# Mercury forensic-capture module

A self-contained, **removable** module that captures a durable forensic + I/O history of Mercury
sessions for permanent history and as a future training corpus. Always-on by default; a productized
Mercury can ship without it. This directory is the module's source-only tooling (reference ingest
server, auto-label registry, deploy kit, and this doc); the runtime pieces are the `mercury-*` bins.

Read this first to continue the work. Companion docs: `DEPLOY.md` (stand up the server),
`label-registry.tsv` (the auto-label contract). Design of record + rationale live in the workspace at
`reviews/20260816-forensic-capture/consensus.md`; per-slice implementation notes are in
`memory/facts/20260816-*` / `20260818-*` / `20260819-*`.

## What it is (the pieces)

Runtime (per install, ship as `bin/`):
- `mercury-forensics` — module entry point + supervisor + **the switch**. Subcommands
  `run|tick|status|enroll|enable|disable|remove-help`. The live coordinator registers ONE guarded
  supervised loop that runs `mercury-forensics run`; reachable by hand as `mercury forensics …`.
- `mercury-recorder` — local capture: checkpoints the append-only streams Mercury already writes
  (pane transcript, dispatch log, update log) into content-addressed blobs + structured events.
- `mercury-ship` — uploader: drains the spool to a configured ingest endpoint. Dormant until enrolled.
- `mercury-emit.sh` — sourced inline emit library used by the choke-point hooks. Structurally
  fail-safe (see below).

Source-only (this directory):
- `ingest-server.py` — self-hosted reference ingest server (python3 stdlib, append-only, idempotent).
- `label-registry.tsv` — the auto-label contract (capture_point → event_type → allowed outcomes).
- `Dockerfile` / `docker-compose.yml` / `mercury-ingest.service` / `DEPLOY.md` — the deploy kit.

## Data flow

    hot-path scripts ──m_emit──▶ ┐
                                 ├─▶ per-install spool ──mercury-ship──▶ ingest server
    streams Mercury writes ──────┘   ~/.local/share/mercury/telemetry/    (blobs + event index)
    (recorder checkpoints)

The spool lives OUTSIDE the collab workspace and OUTSIDE any package export, and survives updates.
Nothing leaves the machine until an endpoint is enrolled.

## Data model (training-oriented)

- **Events** — one NDJSON line each, in `telemetry/events/*.ndjson`. Envelope:
  `schema, v, ts, install_id, boot_id, host, subsystem, capture_point, event_type, outcome,
  label_known, agent, task_id, session_id, launch_id, pid, seq, kv`.
- **Auto-label** — `outcome` is a deterministic label minted at the code site, drawn from a closed
  16-value vocabulary: `success validated needs_info asked_operator blocked refused retried fell_back
  degraded suppressed superseded deferred recovered gave_up rolled_back noop`. Anything outside the
  vocabulary is recorded but flagged `label_known:false`. Insight labels (needs_info/blocked/retried/
  fell_back/deferred/gave_up) are first-class. `label-registry.tsv` is the contract; a build-time
  hook-drift gate (in `tests/mercury-emit.test.sh`) fails the build if a registered hook disappears.
- **Blobs** — raw I/O (pane transcript, and later git patches / agent transcripts), content-addressed
  by SHA-256; events reference them by hash so the forensic log and the raw corpus stay cross-linked.

Hooks live at: launcher (`launch.started`, mints `launch_id`), live coordinator
(`live.session-started` + `session_id`, `live.dispatch` auto-labeled per dispatch token, `plan.event`),
`doctor.summary`, `verify.result`, `update.event`.

## The switch (enable / disable / remove)

On by default. Off via any of: `MERCURY_FORENSICS=0` (env — the product default),
`MERCURY_TELEMETRY_DISABLE=1` (break-glass), or `mercury forensics disable` (persisted flag). To
REMOVE for a product build: delete the three `mercury-{forensics,recorder,ship}` bins +
`bin/mercury-emit.sh` + this `packaging/forensics/` directory, drop them from the `mercury-init`
copy/refresh lists and the `mercury-package` smoke gate, and delete the guarded hook block in
`bin/mercury-live` (marked "forensic-capture module") plus the `forensics)` case in `bin/mercury`.
`mercury forensics remove-help` prints this.

## Fail-safe guarantees

- The inline emit path can never abort/hang/leak into a `set -euo pipefail` caller: `m_emit` runs its
  body in a subshell that does `set +eu`, sends its own stdout/stderr to `/dev/null`, and defaults
  every expansion; a missing/broken lib degrades to a silent no-op stub. This is build-enforced.
- The recorder/uploader never run on a hot path; a broken/missing/slow module only makes its
  background loop no-op. The uploader is offline-tolerant, idempotent, and fail-closed (rejected
  batches park locally, never dropped).
- Telemetry cannot fill the disk out from under Mercury (a free-disk floor is checked before writes).

## Hosting the ingest server

Recommended for a team on one network: a **local Linux NAS** reached over Tailscale/LAN — cheapest,
zero-egress, on-prem, and the server already stores blobs + events as plain files. Cloud alternatives
if the fleet spreads: Cloudflare R2 (zero-egress) + a small VPS, or AWS/Azure. Full runbook + the
validated require-auth posture are in `DEPLOY.md`.

## Status & roadmap

Shipped:
- **Slice 1** — durable local blackbox (recorder + spool), zero hot-path edits.
- **Slice 2** — uploader + self-hosted reference ingest server; the master switch + removable-module
  refactor; the deploy kit.
- **Slice 3** — inline emit library, expanded training envelope + auto-label vocabulary + registry,
  choke-point hooks, hook-drift build gate.

Planned:
- **Slice 4** — full capture-point map + artifact watcher; **agent-native transcript capture**
  (`~/.claude/projects/*.jsonl`, jaiharness sessions) and **git commit/diff capture** (the code-change
  corpus + a cross-install project identity from the git remote).
- **Slice 5** — labeled turn corpus (clean turns from raw scrollback) and a **derived training-export
  CLI** (dataset manifest joining turns + events + blob bundles per project/time-range), kept separate
  from the raw operational archive.

Known refinement (non-blocking): the uploader treats a 401 as a permanent reject (parks) rather than
auto-re-enrolling — harmless with the current deterministic per-install token, but token rotation would
want an auto-re-enroll-on-401 path.
