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

## Consumer update, deferred activation, rollback and prune
updated: 2026-09-09T22:55:00-0500 by claude-code; protocol_version: 1

Every consumer artifact lives under the selected install root (the directory of the current link):
`update.conf` (channel, ref, optional `role=source` + `source=`; 0600; written once by the distribution
clone's `install.sh` from its origin/branch, never overwritten silently, never with credentials), `dist`
(a private bare cache with `pushurl=DISABLED` and no hooks; only `refs/mercury/candidate` is fetched),
`dist.lock` (taken before, and independently of, the install lock; order cache -> install), `update-
check.tsv` (one status line; the launcher and doctor read only this, never the network), `pending` (a
staged release: candidate path, expected current, the inventory hash recomputed by the INSTALLED
packager over the staged tree, channel commit, release, schema) and `previous` (the rollback target,
journaled and published immediately before the current link, so it lands and recovers with the commit).
Custom roots are therefore self-contained; nothing is written under `~/.config`.

Trust is the authenticated remote; integrity is object-level: the fetched commit is verified by the
installed `mercury package verify-commit` (typed roots, `git-hooks == {pre-push 755}`, PROVENANCE
`inventory_hash` == sha256 of the manifest blob, furniture hash, `dist/` row-for-row with counts and the
canonical link rules) before any fetched byte executes; the candidate is extracted from cache objects
into an owned temporary tree whose inventory must equal the commit's manifest, and only then does the
unchanged install chain (build gates, `install.sh --install`) run the candidate's own checks. The marker
records `inventory_hash`, `release`, `channel_commit`, `state_schema`. A channel commit that does not
descend from the installed `channel_commit` is refused without `--allow-rewind`.

Activation (`install.sh --activate DIR`) is the single primitive for deferred updates and rollback:
under the install lock, after journal recovery, the current link must equal the expected current of the
pending record (a stale record can never undo a newer activation), the target must be a real direct
child of `versions/` whose marker `version:` equals its directory name, the installed packager must
recompute the pending hash (else the marker hash; a mismatching marker is refused, never downgraded to
the legacy rule; a marker without inventory activates with `activate.legacy=1`), a lower `state_schema`
needs `--allow-downgrade`, the target's own `--check` + doctor run BEFORE the current commit, then
`previous` and the three links are published through the journal. A target that is already current
completes recovery and publishes nothing. `--check`/`--dry-run` disclose the cache write; a fetch failure
leaves the app and the last status line intact; `GIT_TERMINAL_PROMPT=0` always, `GIT_SSH_COMMAND`
BatchMode only when unset.

Liveness (for stage-vs-activate and prune) is host-wide for the root: a coordinator pid file, or any
process outside the tool's own ancestry (maintenance tools excluded) whose arguments reference the root's
`versions/` or `current/`. Unknown liveness (no `ps`, an error, an empty table) defers an update and
refuses a prune with no override. Prune candidates are real directories that are direct managed children
of the selected `versions/` (symlinks, unmanaged directories, residue and legacy snapshots without an
inventory are retained, legacy only deleted with `--include-legacy`); current, previous, pending and
live-referenced versions are protected; the protected set is recomputed under the install lock
immediately before each deletion; `--keep N` counts managed versions newest-first, current included.
Precedence: `--source` > `--from` > saved channel; a workspace's existence never makes a host a source
host; an update never changes project selection or registration.

### Revision after independent validation (codex B1-B5/N1, 2026-09-09)
updated: 2026-09-09T23:50:00-0500 by claude-code; protocol_version: 1

`--dry-run` is a read-only preview for every verb: rollback, pending activation, discard and save print
their plan and change nothing; a channel preview discloses `writes=cache`. Pending records are installer
state: `install.sh --record-pending DIR` and `--discard-pending` run under the install owner lock after
journal recovery with the direct-child, marker, expected-current and inventory checks of activation, and
store physical identities (candidate, expected current); prune compares physical identities for current,
previous and pending. An activation whose target is ALREADY current (an interrupted activation retried,
or another activation of the same candidate) completes recovery and consumes the record idempotently
before the expected-current comparison; a record expecting a different current is still refused. The
marker records the installation binding (`current_link`, `bin_dir`, `workspace`, physical), and every
installed command (updater, launcher, doctor) resolves ITS OWN installation from it by default (legacy
markers: the `<root>/versions/<v>` shape), explicit flags/env overriding. The installed `channel_commit`
is authoritative: after a full fetch of the ref it must be present in the cache and be an ancestor of
the candidate, else the check is unverifiable (rewind or a different channel) unless `--allow-rewind`;
a deleted cache is rebuilt 0700 and changes nothing. Scratch is allocated only after the lock's exec.

### Pending publication guard (codex revalidation, 2026-09-09)
updated: 2026-09-10T00:20:00-0500 by claude-code; protocol_version: 1

One pending intent per install root. The shared record writer re-reads the record at publication time,
under the install owner lock, for BOTH writers (a stage-only install and `--record-pending`): a record
naming a different candidate is preserved byte-for-byte and the writing transaction fails; a stage-only
install then rolls back only the candidate directory and stages it owns (existing versions, current and
previous are untouched), so a rollback staged while a new version was being built still activates.
