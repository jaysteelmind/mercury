# Mercury Workspace

Generic local workspace for Mercury collaboration tooling.

Start with:

```sh
mercury --check
mercury doctor
```

This template is intentionally non-project-specific. Point agents at a project with `MERCURY_PROJECT`,
or use `MERCURY_CLAUDE_DIR` and `MERCURY_CODEX_DIR` for per-agent working directories.

## Launcher project menu

Running `mercury` with no arguments (and no explicit `MERCURY_PROJECT`/`MERCURY_COLLAB` binding)
shows the project menu:

- `0. Create a new project` — FIRST CONTACT: the agents align, then help you define and register
  the first project. Default on a fresh install.
- `0.a New Project Import` — STATIC sub-option of 0 (deliberately lettered so existing numbers
  never shift): transfer a project from an external Claude session. The agents launch with
  `MERCURY_IMPORT_MODE=1`, offer you the transfer sheet (`templates/transfer/TRANSFER-SHEET.md`)
  if you still need to produce the dossier, then wait — drag-and-drop your completed
  `MERCURY-DOSSIER.md` into either agent pane and that agent validates and runs `mercury import`,
  then continues the work in-session. Never the default — always an explicit choice.
- `1. Mercury` — STATIC self mode, always listed and never stored in the registry: work on the
  Mercury application itself. Both agents launch knowing the Operator intends to modify or learn
  about Mercury, with `MERCURY_SELF=1` exported. Never the default — always an explicit choice.
- `2..N+1` — your registered projects, in registry order. With any registered project, the
  default selection is `2` (the first project).

`MERCURY_PROJECT_SELECT=<n>` pre-answers the menu with the same numbering for scripting and
`--dry-run` (note: `1` selects Mercury self mode, not the first registered project; the exact
tokens `0a` / `0.a` select New Project Import). The name
"Mercury" is reserved: `mercury add-project` refuses it so a registry row can never shadow the
static option. Every project needs its OWN dedicated collab dir (one collab = one project):
`add-project` also refuses a collab dir that resolves to, nests inside, or would contain the
shared self workspace (`~/.mercury` on an installed host, `$HOME/collab` otherwise), because that
directory carries Mercury's own coordination state and a project overlapping it would mix batons
across projects. `mercury doctor` warns about registry rows that predate these guards. Registering
a project never rebinds a running session — the agents continue the new project's work in the
current session (repo via its absolute path) while coordination stays in the session's current
workspace; the new collab dir is used by future `mercury` launches when the project is selected
from the menu (`add-project` prints a reminder when run inside a bound session).

## Transferring a project from another Claude session

To move work that lives in an external Claude session (claude.ai, another Claude Code instance, …)
into Mercury with its context intact:

1. Give that session the transfer sheet (`templates/transfer/TRANSFER-SHEET.md` — one file holding
   the instructions and the dossier skeleton). It produces a single `MERCURY-DOSSIER.md`: project
   name, repo path, a dedicated collab dir, mission, a concrete First Job, repo state, completed and
   in-flight work, decisions with rejected alternatives, risks, verification commands, references.
   No secrets — the sheet forbids them.
2. Run `mercury`, choose `0.a New Project Import`, and drag-and-drop the dossier into either agent
   pane (the agents offer to copy the sheet out for you first if you still need it, then wait).
   The receiving agent runs `mercury import --dry-run` to show the plan, then `mercury import`, and
   continues the work in the same session. Alternatively, run
   `mercury import <dossier.md> [--dry-run]` yourself and select the project from the menu.
3. Everything imported is treated as UNVERIFIED external claims: the brief labels it, the agents
   verify against the repository before acting on it, and the original dossier is kept at
   `<collab_dir>/imports/` for provenance. A dossier that fails validation writes nothing.

## Commands

- `mercury` — launch the two-agent session (shows the project menu when no binding is set).
- `mercury new [label]` — archive the current session state and start fresh (first contact).
- `mercury sessions` / `mercury resume <id> [--full]` — list archived sessions / archive current and
  restore a parked one.
- `mercury add-project "<name>" "<collab_dir>" "<repo_dir>"` — register a project and write its brief.
- `mercury import <dossier.md> [--dry-run]` — register a project from a completed Mercury Transfer
  Dossier (an external Claude session fills in `templates/transfer/TRANSFER-SHEET.md`). Fail-closed:
  a strict parse plus the full `add-project` guard set run before any write; `--dry-run` prints the
  plan and writes nothing. The generated brief carries the imported First Job and context marked
  UNVERIFIED (agents verify against the repo before trusting it), and the dossier is copied to
  `<collab_dir>/imports/` for provenance. Never writes HANDOFF, logs, or memory facts.
- `mercury init [--dry-run]` — scaffold a generic Mercury workspace at `MERCURY_HOME`.
- `mercury plan <command>` — plan instances + the autonomous phase walker (`init`/`list`/`show`/
  `validate`/`status`/`start`/`pause`/`resume`/`advance`/`abort`; run `mercury plan` for usage).
- `mercury --check [--profile generic]` / `mercury doctor` — verify the install / run health checks.
- `mercury update --dry-run|--confirm` — Operator-approved update of the installed snapshot from a
  source tree (builds a verified export, then installs it as a new version and repoints `current`).
- `mercury package export|build|classify|status` — packaging, export verification, and drift tooling.
- `mercury forensics <status|enroll|enable|disable|tick|remove-help>` — the removable forensic-capture
  module (always-on local capture; uploads once enrolled). See "Forensic capture" below.
- `bash tests/<suite>.test.sh` — behavior suites (first-contact, handoff, import, plan, plan-control,
  walker, emit, recorder, ship, forensics, ingest-server).

## Forensic capture (removable module)

Mercury ships an **always-on forensic-capture module** that records a durable history of what Mercury
does and the full agent/Operator I/O — for permanent history and as a future training corpus. It is a
**self-contained, removable module**: a productized Mercury can ship without it.

- **What it captures.** Fine-grained, auto-labeled forensic events (every launch, dispatch, plan
  transition, doctor/verify/update outcome — including the moments Mercury lacked information, blocked,
  retried, or fell back), plus the raw I/O corpus (pane transcript and the streams Mercury already
  writes) as content-addressed (SHA-256) blobs that the events reference. Each event carries a closed
  outcome vocabulary as its training label.
- **Where it lives.** A per-install spool at `~/.local/share/mercury/telemetry/` — outside the collab
  workspace and outside any package export, and it survives updates. Nothing leaves the machine until
  you enroll an endpoint, so with no server configured it captures locally only.
- **The switch.** On by default. Turn it off with `MERCURY_FORENSICS=0` (env — the natural default for
  a productized build), `MERCURY_TELEMETRY_DISABLE=1` (break-glass), or `mercury forensics disable`
  (persisted); `mercury forensics status` shows the switch, enrollment, and backlog.
- **Fail-safe.** Capture never blocks or slows a launch or a live session, and a missing or broken
  module degrades to exactly stock Mercury — a build gate proves the inline emit path can never abort a
  `set -euo pipefail` caller.
- **The pieces.** `mercury-forensics` (supervisor + switch), `mercury-recorder` (local capture),
  `mercury-ship` (uploader, dormant until enrolled), the inline `bin/mercury-emit.sh` library, and the
  source-only tooling under `packaging/forensics/` (a self-hosted reference ingest server, the
  auto-label registry, and a Docker/systemd deploy kit). `mercury forensics remove-help` prints how to
  remove the feature entirely for a product build.
- **Uploading to your own store.** Stand up the reference ingest server where your installs can reach
  it (a local Linux NAS is the recommended default — see `packaging/forensics/DEPLOY.md`), then per
  install run `mercury forensics enroll --endpoint http://<host>:8787`. The uploader is
  offline-tolerant, idempotent, and fail-closed: a rejected batch is parked locally, never dropped.
- **Status.** Slices 1–3 are shipped (durable local blackbox; uploader + reference server; inline
  auto-labeled emit hooks). Planned next: agent-native transcript + git commit/diff capture, and a
  training-export CLI.

## Requirements & sizing

- `tmux` on PATH; 3.0+ recommended. The launcher sizes the bottom live pane with `split-window -l N%`
  and falls back to the deprecated `-p` flag only on pre-3.0 tmux. (tmux 3.4's `-p` handler is broken
  upstream — it fails with `size missing` — which the `-l N%` form avoids.)
- `bash` 3.2+ — macOS stock `/bin/bash` 3.2.57 works (the launch path is verified under a real
  bash 3.2.57; pre-4.4 bash fatals on empty-array expansion under `set -u`, so launch-path scripts
  guard those expansions — see the T21 suite family).
- The two agent CLIs on PATH: `claude` and `codex` (override with `MERCURY_CLAUDE_BIN` /
  `MERCURY_CODEX_BIN`).
- Set `MERCURY_LIVE_PERCENT` to size the bottom live pane; default is 32 (percent of the window).

## Troubleshooting

- `size missing` at launch: the install predates the tmux-3.4 split fix (2026-07-13). Update the
  install from a current source (`mercury update --confirm`) or reinstall from the repo.
- `names[@]: unbound variable` at menu render (macOS, fresh install): the install predates the
  bash-3.2 empty-array fix (2026-07-16). Update from a current source or reinstall from the repo.
- `mercury: session 'mercury' already running - attaching.` into an empty or broken layout: a stale or
  half-built tmux session is present — run `tmux kill-session -t mercury`, then launch again. Current
  versions remove half-built sessions automatically when session setup fails.
