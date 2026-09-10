<!-- codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1 -->
<!-- Revised by codex at 2026-09-09T19:30:55-05:00; protocol_version: 1 -->
# Mercury Workspace

Generic local workspace for Mercury collaboration tooling.

Perl is required for installation and project registration (locking and atomic filesystem operations).
Fresh workspaces created by `mercury init` begin with owner-only directory permissions (0700); app
updates preserve existing workspace permissions.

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
across projects. Create the repository directory before registering. Registration creates and verifies
the workspace, writes its `project.md` identity and brief, then publishes the menu entry last. A failed
registration rolls back its own files and can be retried. `mercury doctor` warns about registry rows that predate these guards. Registering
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
  `<collab_dir>/imports/` for provenance. Fresh workspaces get a neutral startup baseline; imported
  claims never become active batons or memory facts.
- `mercury init [DIR] [--dry-run]` — create a complete workspace at DIR (default: `MERCURY_HOME`).
  `init --refresh` overlays managed files while retaining local instructions and unknown files.
- `mercury plan <command>` — plan instances + the autonomous phase walker (`init`/`list`/`show`/
  `validate`/`status`/`start`/`pause`/`resume`/`advance`/`abort`; run `mercury plan` for usage).
- `mercury --check [--profile generic]` / `mercury doctor` — verify the install / run health checks.
- `mercury whoami` — inside a Mercury session (an agent pane), print the binding: collab, repo, app,
  app version, the STARTUP the agents were pointed at, and the mode; exits 2 in a plain shell (it
  never guesses from the current directory or a default workspace).
- `mercury update` — one command on a consumer host: fetch the configured channel into a private,
  push-disabled cache under the install root, verify the fetched commit's exact git objects with the
  INSTALLED tool (nothing fetched runs before that), install the release as `versions/<release>-<sha>`
  through the unchanged install chain, and repoint `current`. While a Mercury session is live the
  release is staged and recorded as pending instead (`<install root>/pending`, bound to the expected
  current and the verified inventory); it activates at the next idle launch, with `--activate-pending`,
  or immediately with `--activate-now` (running sessions keep their version). `--check` only reports:
  exit 0 up-to-date, 10 available, 11 fetch failed (the installed app stays usable offline), 3
  unverifiable (tampered, no manifest, or a rewind of the installed commit without `--allow-rewind`),
  12 not installed; it writes the cache and one status line (`update-check.tsv`), nothing else.
  `--from URL|DIR [--ref NAME] [--save]` selects or saves the channel (`<install root>/update.conf`,
  0600, written once by the distribution clone's `./install.sh`); a URL carrying credentials is refused
  and never stored or printed — authentication is git's (credential helper or deploy key).
  `--rollback [--to DIR] [--allow-downgrade]` activates the previous version (`<install root>/previous`,
  written with every activation) or DIR through the same verified primitive; a legacy snapshot without
  an inventory activates with a printed `activate.legacy=1`. `--prune [--keep N] [--include-legacy]
  [--confirm]` previews, then deletes, retained managed versions; it never touches current, previous,
  pending, a version referenced by a running process, unmanaged directories, symlinks, or installer
  residue, and refuses when liveness cannot be established. `--discard-pending` forgets a staged
  release. `--source DIR --dry-run|--confirm` keeps the developer-host form (source tree -> verified
  export -> new version); a host whose `update.conf` says `role=source` (`mercury update --save --role
  source --from <source home>`, one-time) updates from that source home and refuses `--from`.
  `--source` with `--from`/`--save` is refused. Existing workspaces and development source files are
  never touched (an inherited `MERCURY_HOME` that is not a Mercury workspace never becomes one).
  `mercury` prints a one-line notice from the cached check at launch and never fetches; the installed
  launcher activates a pending release before launching when no session is live. `mercury doctor`
  WARNs `update.available`, `update.pending` and `install.residue` (owner + next command, no deletion).
  An installed command binds to ITS OWN installation by default (the marker records `current_link`,
  `bin_dir`, `workspace`; a custom root never updates the home-directory root by accident);
  `--installed`/`--bin-dir`/`MERCURY_CURRENT_LINK` override deliberately. `--dry-run` previews every
  verb and activates, discards or saves nothing (a channel preview still fills the private 0700 cache
  and says `writes=cache`). Pending records are created and discarded only by the installer under its
  lock, with physical identities, so prune and activation never disagree about a target. A rebuilt or
  deleted cache never weakens the rewind rule: the installed commit must be proven an ancestor of the
  channel head, otherwise `--allow-rewind` is required (also for switching to an unrelated channel).
- `mercury release --dry-run|--confirm [--dist DIR]` — publish the dogfooded source as ONE verified
  distribution commit + annotated tag in a local, clean git checkout of the distribution repo
  (`--dist` or `MERCURY_DIST_DIR`). Runs the package build gates, writes the canonical inventory
  `RELEASE-MANIFEST.tsv` (type, git-style mode 644/755, sha256 or link target, path) and
  `PROVENANCE.txt` (format 2: version, `inventory_hash`, `export_hash`, `built_from`, `state_schema`,
  `trust`), syncs `dist/`, stamps the wrapper `install.sh` and `git-hooks/pre-push` from the source-only
  `packaging/frozen-repo/`, verifies the git index against the inventory, then commits and tags.
  Identical bytes are a no-op whatever the version; a version id is never re-bound to different bytes;
  the source must be up-to-date with the installed snapshot unless `--allow-stale`. It never pushes:
  it prints `git push origin main --follow-tags` for the Operator.
- `mercury package inventory DIR` / `mercury package hash DIR` — the canonical inventory of a tree and
  its `inventory_hash` (mode-aware) plus the legacy `tree_hash`; `package status` treats a differing
  exec bit as CHANGED.
- `mercury package export|build|classify|status` — packaging, export verification, and drift tooling.
- `mercury forensics <status|enroll|enable|disable|tick|remove-help>` — the removable forensic-capture
  module (always-on local capture; uploads once enrolled). See "Forensic capture" below.
- `bash tests/<suite>.test.sh` — behavior suites (first-contact, handoff, import, plan, plan-control,
  walker, emit, recorder, ship, forensics, ingest-server, workspace, install-update, update-chain,
  release). The update-chain and release suites are battery-only because they run the package build
  gates themselves.

## Distribution (frozen repo) and consumer installs

The distribution repo holds `dist/` (the exact export), `RELEASE-MANIFEST.tsv`, `PROVENANCE.txt`, the
wrapper `install.sh`, `git-hooks/pre-push`, `README.md`, `LICENSE` and `.gitignore` — nothing else is
allowed at its root, and the pre-push hook refuses any pushed commit that carries other entries, has no
inventory, or whose `dist/` does not match its inventory (it reads the pushed commits' exact git tree
objects — a tracked file hidden from `git archive` by export-ignore is still refused — never the working
tree and never code from the commit; `mercury release` links it into `.git/hooks` on the first confirm).
Consumers run `git pull && ./install.sh`: the wrapper checks `dist/` against the inventory with the
bundled verifier BEFORE any installer runs (integrity, not publisher identity — releases are unsigned),
then delegates to the transactional `dist/install.sh` with `--version <release>-<short sha>` so every
install lands in a fresh immutable version directory (a legacy `versions/dev` is never touched). All
wrapper arguments are forwarded, including after `--dry-run`.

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
