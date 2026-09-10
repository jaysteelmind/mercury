# Installed Command Drift Contract

protocol_version: 1
task_id: 20260614-mercury-packaging-boundary
author: codex
created: 2026-06-14T21:27:00-0700

Mercury installers must make installed commands equal to the verified export, not a hand-copied local
variant.

Part 7 implements the contract for the default user-prefix installer. Real install is only available via
`install.sh --install --confirm`; bare `install.sh` still refuses. The default target is
`~/.local/share/mercury/versions/<version>` with `~/.local/share/mercury/current` and `~/.local/bin`
command symlinks, plus a `~/.mercury` workspace. These paths are sandboxable with installer flags or
environment variables.

The installer must satisfy:

- `mercury` resolves to the exported `bin/mercury` through a symlink to the current exported release, or
  its file checksum exactly matches the exported `bin/mercury`.
- `mercury --check --profile generic` and ship-only `mercury package classify` verification pass before
  an install or upgrade switches the installed symlink.
- A detected installed-vs-export checksum mismatch is a hard installer failure.
- Existing non-Mercury workspaces, non-symlink command targets, and non-Mercury install directories are
  hard failures before install mutation.
- Trusted local profile launchers are not part of the generic installed command set.
- Installed commands execute Mercury from the launcher's own tree: every subcommand and the live
  coordinator resolve sibling scripts next to `bin/mercury` (`$SOURCE_ROOT/bin/*`), never a copy of
  `bin/` inside a collaboration workspace, so one host runs exactly one Mercury version.
  "Own tree" means the directory the running script physically lives in (symlinks resolved);
  `MERCURY_SOURCE_ROOT` is an install-root hint for markers and local profiles, not a tree to run
  or verify. `mercury --check` / `doctor --profile generic` therefore validate that tree, never
  the workspace's files, and the recorded workspace-vs-shim drift below is inert (workspace
  copies of `bin/` are never executed).

The Part 0 baseline recorded live drift:

```text
$MERCURY_HOME/bin/mercury != the system command shim
```

That drift remains intentionally unmodified. Default install does not touch `/usr/local/bin`; system repair
is a separate explicit Operator opt-in.

## Retention and recovery
updated: 2026-09-09T19:03:27-05:00 by codex; protocol_version: 1

Existing workspace files are never refreshed by install/update, including the Mercury development
source home. Every version directory is immutable, whether active or retained for rollback. Writable
install destinations may not overlap the source or workspace, including aliases through symlink parents.

The installer alone holds a kernel lock across verification and activation. A write-ahead journal tracks
exact file identities and restores previous command/current links on failure. A later install recovers
an interrupted transaction under the same lock; unknown residues are retained. Publication uses atomic
renames on the destination filesystem. A fresh workspace gets neutral startup files before publication.

## Release identity and distribution
updated: 2026-09-09T20:45:00-0500 by claude-code; protocol_version: 1

A release is bound to its canonical inventory (`RELEASE-MANIFEST.tsv`: type, git-style mode 644/755,
sha256 or link target, path; `inventory_hash` = sha256 of that file). `mercury release` builds through the
package gates, verifies the git index against the inventory, and makes one commit + one annotated tag in
a clean, on-branch, allowlisted distribution checkout; identical bytes (payload AND the stamped wrapper/
hook, whose mode is 755 by contract) are a no-op and an id is never re-bound. It never pushes. A journal in
the checkout's `.git/` records the parent, then the candidate tree OID (built in a temporary index before
any worktree write), then the commit OID before the branch moves. An interrupted release is recovered on
the next run by what the branch points at AND by proof of ownership: every release-owned path must be in
a state the transaction produced (parent or candidate, worktree and index, untracked files included);
anything else is an Operator edit, reported by exact path and never touched, with the journal retained.
The pre-push hook applies the canonical link rules (relative, non-empty, inside the payload) to the link
blobs it reads, exactly as the filesystem inventory does. Shipped
symlinks are validated (relative, inside the tree, target shipped) before any export byte is copied and
are exported as links. The wrapper stamped into the distribution verifies `dist/` against its inventory
with the bundled verifier before delegating to `dist/install.sh`; the pre-push hook reads the pushed
commits' exact git objects (typed root entries, modes, blob bytes, link targets, furniture hash) and
never an archive view or code from the commit. Releases are unsigned: these checks prove integrity,
not identity.
