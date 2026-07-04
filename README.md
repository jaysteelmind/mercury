# Mercury

Mercury runs a two-agent adversarial collaboration (Claude Code + Codex) over a shared, protocol-driven
workspace, launched with a single `mercury` command. This is the **frozen distribution** of the generic,
project-less Mercury: a clean install ready to add your own projects.

## Install (new server)

This is a **private** repository. Grant the server read access with a fine-grained, read-only GitHub
Personal Access Token scoped to this repository only (revocable; never commit it).

```bash
# clone (HTTPS with a read-only PAT; or SSH with a read-only deploy key)
git clone https://<PAT>@github.com/jaysteelmind/mercury.git
cd mercury

# preview the install plan + dependency check (writes nothing)
./dist/install.sh --dry-run   --source ./dist --workspace "$HOME/.mercury" --project "$HOME/.mercury"

# install
./dist/install.sh --install --confirm --source ./dist --workspace "$HOME/.mercury" --project "$HOME/.mercury"
```

Ensure `~/.local/bin` is on your `PATH`, then:

```bash
mercury --check --profile generic     # verify the install
mercury doctor --profile generic      # health check
mercury                               # first-run onboarding (register a project)
```

The install is versioned under `~/.local/share/mercury/versions/<version>` with a `current` symlink, so a
new install never clobbers an old one.

## Update

```bash
git fetch --tags
git checkout <version-tag>
./dist/install.sh --install --confirm --source ./dist --workspace "$HOME/.mercury" --project "$HOME/.mercury"
```
Updates install a new versioned tree and repoint `current`; your workspace state is preserved.

## What's here

- `dist/` — the verified generic Mercury program tree (`bin/`, `install.sh`, `tests/`, `templates/`,
  `packaging/`). This is the entire installable payload.
- `PROVENANCE.txt` — the source commit + content hash this release was built from (reproducible).
- `LICENSE` — see the license file.

## Provenance / reproducibility

Every release records `source_commit` and `export_hash` in `PROVENANCE.txt` and in the commit trailer. The
`dist/` tree is a deterministic, generic export — it contains no project data, no collaboration state, and
no host- or account-specific values.
