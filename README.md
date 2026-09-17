# Mercury

Mercury runs a two-agent adversarial collaboration (Claude Code + Codex) over a shared, protocol-driven
workspace, launched with a single `mercury` command. This is the **frozen distribution** of the generic,
project-less Mercury: a clean install ready to add your own projects.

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

That's it. `./install.sh` is a thin wrapper around the bundled installer; a bare run does a real install to a
user-owned prefix, with the workspace + project defaulting to `${MERCURY_HOME:-$HOME/.mercury}` (a clean,
project-less Mercury). To preview first (writes nothing): `./install.sh --dry-run`.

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

```bash
git pull                  # or pin a release: git fetch --tags && git checkout <version-tag>
./install.sh
```
Updates install a new versioned tree and repoint `current`; your workspace state is preserved.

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
- `PROVENANCE.txt` — the source commit + content hash this release was built from (reproducible).
- `LICENSE` — see the license file.

## Provenance / reproducibility

Every release records `source_commit` and `export_hash` in `PROVENANCE.txt` and in the commit trailer. The
`dist/` tree is a deterministic, generic export — it contains no project data, no collaboration state, and
no host- or account-specific values.

## Model combinations and concurrent development

<!-- author: codex; updated: 2026-09-17T16:42:37+00:00; protocol_version: 1 -->
See [the integration plan](docs/model-combinations.md) for coordinating updates from another server, separating the Git checkout from live and installed workspaces, and planning foundation/foundation, foundation/local, and local/local participants with jAiHarness. These combinations are planned; the existing runtime still targets Claude Code and Codex.
