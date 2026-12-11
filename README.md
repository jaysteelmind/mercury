# Mercury

Mercury runs a two-agent adversarial collaboration (Claude Code + Codex) over a shared, protocol-driven
workspace, launched with a single `mercury` command. This is the **frozen distribution** of the generic,
project-less Mercury: a clean install ready to add your own projects.

## Mercury Remote

Mercury Remote is a standalone companion for Mac, iPhone, iPad, and Apple Vision Pro.
On a Mac, [download the installer](https://github.com/jaysteelmind/mercury/releases/tag/mercury-remote-v0.3.11-build37)
and follow the [Mac setup guide](dist/packaging/remote/README.md#install-on-a-mac).
Set up the [Python relay](dist/packaging/remote/README.md#install-the-linux-relay) once on each Linux
host. The same relay source runs on ARM64 and x86-64.

## Requirements

- Linux (or macOS) with `bash` and `tmux` on PATH. tmux 3.0+ recommended; tmux 3.4 works — its broken
  `split-window -p` flag (upstream bug, fails with `size missing`) is avoided by the launcher.
  macOS stock `/bin/bash` 3.2.57 is supported: the launch path guards the empty-array expansions
  that pre-4.4 bash treats as fatal under `set -u`.
- The two agent CLIs on PATH: `claude` (Claude Code) and `codex`.
- `~/.local/bin` on your PATH so the installed `mercury` command resolves.

## Install (new server)

This is a **private** repository. Grant the server read access with a fine-grained, read-only GitHub
Personal Access Token scoped to this repository only (revocable; never commit it).

```bash
# clone (HTTPS with a read-only PAT; or SSH with a read-only deploy key)
git clone https://<PAT>@github.com/jaysteelmind/mercury.git
cd mercury

# one-step install
./install.sh
```

That's it. `./install.sh` is a thin wrapper around the bundled installer. It first verifies the checkout:
`dist/` must match `RELEASE-MANIFEST.tsv` (the release's canonical inventory) and that file must match
the `inventory_hash` in `PROVENANCE.txt`, checked with the bundled verifier before any installer runs
(integrity, not publisher identity — releases are unsigned). A bare run then does a real install to a
user-owned prefix as version `<release>-<short sha>`, with the workspace + project defaulting to
`${MERCURY_HOME:-$HOME/.mercury}` (a clean, project-less Mercury). To preview first (writes nothing):
`./install.sh --dry-run` — any other arguments are forwarded, before or after `--dry-run`.

Ensure `~/.local/bin` is on your `PATH`, then:

```bash
mercury --check --profile generic     # verify the install
mercury doctor --profile generic      # health check
mercury                               # first-run onboarding (register a project)
```

The install is versioned under `~/.local/share/mercury/versions/<version>` with a `current` symlink, so a
new install never clobbers an old one.

**Advanced.** Any arguments are forwarded verbatim to the underlying installer, e.g.
`./install.sh --install --confirm --bin-dir /custom/bin` (see `./dist/install.sh --help` for all options).

## Update

<!-- codex — 2026-09-20 — protocol_version: 1: portable manual update and layout transition -->
Close Mercury's agents and tmux sessions. In a separate terminal, use this distribution checkout:

```bash
git pull --ff-only
./install.sh --upgrade
```

This verifies the downloaded release, checks the existing home, installs the app, migrates legacy
projects when needed, and runs the health checks. Preview without writes with
`./install.sh --upgrade --dry-run`. Existing project contents and handoffs are preserved; repeating
the command skips an already matching app and completed migration. Source checkouts are preserved,
so update those separately before using a source-based updater.

Keep independent backups before a layout migration. The command prints a recovery directory with
logs, the previous application path and `RECOVERY.txt`; keep it and all `.migrated-*` originals.
An interrupted migration must be recovered before rolling back the app. Reopen with fresh
conversations, check the selected project and saved checkpoint, and exercise a real handoff/reply.
Custom installations pass `--home DIR --current-link PATH --bin-dir DIR` consistently.

The shipped helper is `dist/bin/mercury-upgrade`; it has no machine-specific recovery bundle or pins.
Do not copy a different machine's local `update.sh`.

Application versions remain under `~/.local/share/mercury/versions/<release>-<sha>`; the previous
version stays available for rollback. Layout migration is journaled separately and retains the
original external collaboration folders. Repository checkouts are preserved.

## Troubleshooting

- **`names[@]: unbound variable` at the project menu (macOS, fresh install)** — you are running a
  build from before 2026-07-16 on macOS stock bash 3.2, which aborts on empty-array expansion under
  `set -u` when no projects are registered yet. `git pull` and `./install.sh` to get the fixed
  launcher.
- **`size missing` when launching `mercury`** — you are running a build from before 2026-07-13 on
  tmux 3.4, whose deprecated `split-window -p` flag is broken upstream. `git pull` and `./install.sh`
  to get the fixed launcher.
- **`mercury: session 'mercury' already running - attaching.` into an empty or broken layout** — a
  stale or half-built tmux session is left over (e.g. from a failed launch on an older build). Run
  `tmux kill-session -t mercury` and launch again; current builds remove half-built sessions
  automatically when session setup fails.

## What's here

- `install.sh` — one-step convenience wrapper: `./install.sh` -> a real install of the bundled `dist/`.
- `dist/` — the verified generic Mercury program tree (`bin/`, `install.sh`, `tests/`, `templates/`,
  `packaging/`, `PROTOCOL_VERSION`, plus generic workspace scaffolding under `locks/` and `tasks/`).
  This is the entire installable payload.
- `RELEASE-MANIFEST.tsv` — the canonical inventory of `dist/` (type, git-style mode 644/755, sha256 or
  link target, path). Verify a checkout with `dist/bin/mercury package inventory dist | cmp - RELEASE-MANIFEST.tsv`.
- `PROVENANCE.txt` — format 2: `version`, `inventory_hash` (sha256 of the manifest), `export_hash`,
  `built_from` (the installed snapshot the source was dogfooded as), `state_schema`, `trust`.
- `git-hooks/pre-push` — the publisher's secondary control: refuses pushes to any other remote, pushes of
  commits without an inventory, with a payload that does not match it, or with root entries outside the
  allowlist (`dist/`, the two metadata files, `install.sh`, `git-hooks/`, `README.md`, `LICENSE`,
  `.gitignore`). Install once per publishing clone: `ln -s ../../git-hooks/pre-push .git/hooks/pre-push`.
- `LICENSE` — see the license file.

## Provenance / reproducibility

Every release is produced by `mercury release` on the development host from the source it has already
installed and run (`built_from`), through the same package gates every install uses. The release commit
carries `Inventory-Hash` / `Export-Hash` / `Files` / `Built-From` trailers and an annotated tag
`v<year>.<month>.<day>[.n]`; identical bytes are never re-released and an id is never re-bound to
different bytes. The `dist/` tree is a deterministic, generic export — it contains no project data, no
collaboration state, and no host- or account-specific values.
