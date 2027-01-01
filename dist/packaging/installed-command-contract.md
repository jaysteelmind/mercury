<!-- 2026-10-14 — protocol_version: 1: suite-free updates in all modes. -->
<!-- 2026-09-23 — protocol_version: 1: single-agent operational assignment -->
<!-- 2026-09-23 — protocol_version: 1: dashboard repository release status -->
<!-- 2026-09-23 — protocol_version: 1: shutdown fallback and confirmed interruption -->
<!-- 2026-09-21 — protocol_version: 1: competition and persistent team roles -->
<!-- 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric project menu. -->
<!-- 2026-09-20 — protocol_version: 1: migration reference and memory continuity -->
# Choose agents at launch

Run **mercury** and scroll down past **Your projects** to **Agents**.
Press Space or Enter on a pair to mark it with [x]. Scroll back up to an existing
project or **Register a new project** and press Enter. You can also type
the project number and press Enter. Choosing a pair alone starts nothing.
To clear the choice, select **Project setting (saved or default)**.

For quick selection, highlight a project or registration and press **A**.
In that shortcut, choose a pair with a number or the arrow keys and press
Enter to proceed. Esc returns to the project list. Mercury marks missing
launchers and stops at launch if either selected executable is missing.

| Shortcut key | Left pane | Right pane | Command option |
| --- | --- | --- | --- |
| 1 | Claude | Codex | `--agents claude,codex` |
| 2 | Antigravity | Codex | `--agents antigravity,codex` |
| 3 | Claude | Antigravity | `--agents claude,antigravity` |
| 4 | Symi | Codex | `--agents symi,codex` |
| 5 | Claude | Symi | `--agents claude,symi` |
| 6 | Symi | Antigravity | `--agents symi,antigravity` |

For example, `mercury --agents claude,antigravity --select 3` chooses the third
pair for project number 3. The registration form lists the selected agents for
lead and reviewer. The generic profile runs Claude, Codex and Antigravity without permission prompts
by default. Mercury checks Antigravity CLI 1.5.29 or 1.6.1 and launches it with
`--dangerously-skip-permissions` and `-i`.

With no override, Enter keeps the saved pair. A fresh generic project defaults
to Claude and Codex, with Antigravity on the left if Claude is absent and agy
is available. Symi is the next fallback if both are absent. An explicit `MERCURY_CLAUDE_BIN` takes precedence over detection.
Use Mercury shutdown before changing an existing pair. Mercury pauses unfinished
tasks on a switch and retains the original workflow and handoff in private
`state/restart-<digest>` files. The new lead or single active agent asks which
work to resume. The saved task and older handoff can refer to different jobs.
The old handoff stays intact until an explicit task decision. Finish pending
reviews, plans and edit claims with the saved pair before switching.
Roles follow the left and right seats, including the active seat in single mode. Mercury saves both seats together
before starting tmux. If tmux fails, retry with Enter. The single-seat
`--replace` commands remain available.

## Start a project with Symi

Install [Symi](https://jaysteelmind.github.io/symi-install/install.sh) separately.
Check `symi --version` before launch. Mercury accepts 2026.12.101, 2026.12.102 and 2026.12.103.
It checks PATH and then `~/.local/share/symi/native/bin/symi`. To select
a specific executable set `MERCURY_SYMI_BIN`. Trusted launches require
`MERCURY_TRUSTED_SYMI_BIN`.

Choose Symi with Codex, Claude or Antigravity under **Agents**. For example,
run `mercury --agents symi,codex` and select your project. Mercury opens a
new chat in the project directory. Complete Symi setup and sign in if needed.
Symi controls its own permissions. For unattended tool access, review
`/permission` in Symi and confirm Full access only for a project you trust.

Selecting any pair explicitly enables dual mode, including when both agents
were already selected. Project setting keeps the saved mode. To work solo,
select one agent in the management panel.

Mercury sends the startup note once when Symi shows a new, empty Ready chat.
The private note includes the launch identity for commands from a shared Host.
Wait for project initialization before assigning work. If startup stays pending,
check for a setup dialog or draft. If no startup message was sent, use tmux
Prefix then = and select the current `mercury-symi-<project-id>` buffer in
an empty chat. Check the file path and press Enter. Never reuse an old note.

Symi Ready and Antigravity Auto chats can receive wakes on recognized empty
screens. Check the live feed for pending work if a dialog, draft or unfamiliar
screen blocks delivery. If the live feed asks you to widen the Symi pane,
give it more columns. Mercury waits until it can verify the full message
and retries automatically. If Mercury cannot confirm a paste or submit it,
automatic input pauses for that Symi pane. Inspect the draft and undo unwanted
pastes with Ctrl+Z. Clearing the editor alone will not retry the message.
To resume pending delivery from a shell, run
`tmux set-option -pu -t %0 @mercury_symi_hold` with the pane ID shown in
the pause notice in place of `%0`. Prompt tracking is separate from wake delivery.

# Current migration continuity boundary

The manual upgrade runs `mercury migrate references --dry-run` and `--confirm` after layout commit,
including homes already migrated. The explicit reference command uses validated committed layout
journals, current record headers and an allowlist of current brief bodies, memory indexes, task boards
and repository READMEs. It changes known references only when their relocated targets exist; linked
or ambiguous references are reported. Historical facts, raw logs, artifacts and native bindings retain
original bytes. Neutral generated root indexes become relocation notices. Private reference journals
retain preimages and after-images; interrupted repairs require `references --rollback`. Rollback refuses
to overwrite later edits. Layout rollback requires reference rollback first. Missing relocation history
for migrated records is an error, not proof of clean references. Repairs require no live sessions.

Memory commands reject a layout-2 home root and missing memory directories. An explicit collaboration
binding selects the search scope, which recall prints. Paths containing spaces retain fact discovery.
The upgrade distinguishes partial layout recovery, reference recovery and post-commit doctor failure;
custom prefixes keep their version store beside the current link. Unwritable moved directories refuse
migration preflight without making unreadable regular files a copy/hash requirement.

<!-- 2026-09-18 — protocol_version: 1: default-v2 initialization and home targeting -->
# Current initializer boundary — S6b, 2026-09-18

Plain init creates a v2 home. An explicit DIR wins; otherwise MERCURY_HOME or HOME/.mercury selects
its home root. A COLLAB-only binding does not select the home (direct or launcher invocation). Other
helpers retain their existing binding resolver. Plain init never repairs or migrates an existing home;
explicit --layout v2 repairs only a missing self record, --refresh remains read-only, and --final-home
still supports installer staging. The initializer refuses file/link/live/nonempty targets before writes.
Internal `--state-only DIR` reuses atomic staging to create only the prior project state baseline:
.gitignore, PROTOCOL_VERSION, tasks/README.md, locks/README.md and neutral HANDOFF/memory/log plus state
directories. Explicit DIR required; --layout/--refresh/--final-home incompatible. Registration/new/import
invoke this mode instead of copying an application and removing it. The root application scaffold stays.
Legacy recovery tests use the provenance-pinned older initializer in an isolated test app; current init
has no legacy-creation mode. Historical initialization descriptions below are superseded by this section.

<!-- 2026-09-18T21:22:00-05:00 — protocol_version: 1: operational v2 home requirement -->
# Current operational boundary — S6b, 2026-09-18

Launch (including dry-run/new/import onboarding), registration and import require a supported complete
v2 default home. Missing homes name explicit `mercury init <home> --layout v2`; legacy homes name
`mercury migrate layout --dry-run`; incomplete homes name repair. File/broken-link home paths require
path repair. Admission is read-only and precedes activation, intake parsing or child-tool dispatch.
Registry selection, three-argument registration, implicit workspace scaffolding and bootstrap binding
are removed. Records and state remain at `<home>/projects/<id>`; first-contact/import finalize that
record in place. Import uses the dossier's First Job without prepending a conflicting pending job.
`doctor --project` requires v2 records; legacy diagnostics without selection, migrate/rollback,
session archives/restore, update and package remain available. An existing installation is never
migrated by this change. Legacy recovery fixtures use the shipped historical initializer.

The dated sections below record earlier implementation stages. Any description of operational legacy
registry/bootstrap support is historical and superseded by this boundary.

<!-- 2026-09-18T20:02:14-05:00 — protocol_version: 1: scope alias emission contract -->
<!-- 2026-09-18T18:20:56-05:00 — protocol_version: 1: F1 export-compatible wording -->
# Installed Command Drift Contract

protocol_version: 1
task_id: 20260614-mercury-packaging-boundary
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
updated: 2026-09-09T19:03:27-05:00; protocol_version: 1

Existing workspace files are never refreshed by install/update, including the Mercury development
source home. Every version directory is immutable, whether active or retained for rollback. Writable
install destinations may not overlap the source or workspace, including aliases through symlink parents.

The installer alone holds a kernel lock across verification and activation. A write-ahead journal tracks
exact file identities and restores previous command/current links on failure. A later install recovers
an interrupted transaction under the same lock; unknown residues are retained. Publication uses atomic
renames on the destination filesystem. A fresh workspace gets neutral startup files before publication.

## Release identity and distribution
updated: 2026-09-09T20:45:00-0500; protocol_version: 1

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
updated: 2026-09-09T22:55:00-0500; protocol_version: 1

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
install chain (`install.sh --install`) run the candidate's own checks. Channel updates install the
verified prebuilt export directly; the full package test suite runs at release publication, not again
on every consumer. The installed packager rechecks the extracted inventory after status and before
installation. Local source classification, candidate checks and doctor still gate activation. Explicit
source updates and source-role hosts use `mercury package prepare`, which checks coverage, shipped
links and private-content exclusions without running development test suites. Every update path is
suite-free; explicit `mercury package build` and `mercury release` retain the full behavioral gates.
The marker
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

### Revision after independent validation (B1-B5/N1, 2026-09-09)
updated: 2026-09-09T23:50:00-0500; protocol_version: 1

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

### Pending publication guard (revalidation, 2026-09-09)
updated: 2026-09-10T00:20:00-0500; protocol_version: 1

One pending intent per install root. The shared record writer re-reads the record at publication time,
under the install owner lock, for BOTH writers (a stage-only install and `--record-pending`): a record
naming a different candidate is preserved byte-for-byte and the writing transaction fails; a stage-only
install then rolls back only the candidate directory and stages it owns (existing versions, current and
previous are untouched), so a rollback staged while a new version was being built still activates.

## Runtime scoping and session identity (S1, 2026-09-10)
updated: 2026-09-10T01:30:00-0500; protocol_version: 1

The coordinator runtime of a collab is `<collab>/state/live` (mercury-live, doctor, session, mercurynew,
recorder resolve it identically; `MERCURY_LIVE_DIR` overrides; the launcher passes it explicitly on the
coordinator command and the panes; the updater's live check uses its workspace's runtime plus the
host-wide process scan). Sessions are `mercury-<id>` and the launcher addresses tmux with exact `=`
targets. Before creating anything the launcher inspects the runtime: an alive coordinator under the same
session name is attached; under another name (self vs bootstrap) it is named and the launch refused; a
coordinator alive in the pre-S1 per-user /tmp runtime is refused the same way. The launcher writes
`<runtime>/session` at launch; the coordinator writes best-effort `instance.md` (pid, collab, session,
launch_id, start, app) that consumers accept only when pid and start match the live process. Menu 0 /
1 / `mercury new` bind the reserved id `bootstrap` to the self collab's runtime until S4 mints ids.
Inherited MERCURY_* paths never select a launch; the launcher un-exports every MERCURY_* name before
spawning tmux and binds the session with `-e` (set-environment fallback). The doctor's duplicate
predicate is scoped per collab (attribution by the coordinator's working directory; unattributable
extra coordinators warn, never fail). `state/live/` is ignored by git and stays local-state.

### Revision after independent validation (B1-B3, 2026-09-10)
updated: 2026-09-10T12:30:00-0500; protocol_version: 1

A session name is never proof of ownership. Launch ids are unique per registry: the slug of the name,
with the reserved ids (`mercury`, `bootstrap`) and any earlier row's id disambiguated deterministically in
registry order (`alpha-beta`, `alpha-beta-2`, `bootstrap-2`); existing projects keep their context. An
inherited `MERCURY_SESSION` is ignored for selection like the other bindings; `--session NAME` is the
explicit escape hatch. Before ANY attach — a live coordinator under the same name, or a tmux session
without a coordinator — the session's own binding (its session env `MERCURY_COLLAB` + `MERCURY_PROJECT_ID`)
must equal the selected one; a session bound elsewhere, or carrying no binding (pre-S1, foreign), is named
and the launch refused. The runtime is reserved atomically (`<runtime>/launch.claim`, mkdir) after the pid
preflight and held until the coordinator owns the pid file (bounded wait, `MERCURY_LAUNCH_CLAIM_WAIT_SECONDS`);
a competing launch on the same runtime is refused while the reservation's launcher is alive, a stale
reservation (dead launcher, no coordinator) is reclaimed, a failed setup removes only its own tmux session,
reservation and session file, and two different collabs launch concurrently. The session/pane context is
COMPLETE: the session env carries the selected binding (home, collab, runtime, session, launch id, project
id, app, and project/repo/name/brief/self or first-contact/import) and overrides every other binding name a
pre-existing tmux server may hold with an empty value; every pane/coordinator command scrubs those names
with `env -u` before its explicit assignments; exported non-binding `MERCURY_*` settings (e.g.
`MERCURY_FORENSICS`, `MERCURY_LIVE_POLL_SECONDS`) are captured before un-exporting and forwarded
explicitly to the coordinator and the panes; the server's globals and other sessions are never mutated.

### Revision round 3 (revalidation RB3a/RB3b, 2026-09-10)
updated: 2026-09-10T13:40:00-0500; protocol_version: 1

The reservation records its holder the instant it is acquired and then RE-READS the runtime while holding
it: a coordinator that became live in between owns the runtime, the attempt releases only its own claim
and takes the ordinary gate (attach when the live session is ours, otherwise refuse) — the winner's pid,
session file, instance and panes are untouched; the same rule applies after reclaiming a stale claim.
Partial-setup cleanup kills only a tmux session this launch actually created, addressed by tmux's own
session id (never a bare name another owner may hold, e.g. two collabs launched with the same explicit
`--session`); a failed creation removes nothing; an owned session whose later split/send step failed is
still removed, together with only this launch's reservation and session file.

### Revision round 4 (round-3 validation: stale-reclaimer race, 2026-09-10)
updated: 2026-09-10T14:40:00-0500; protocol_version: 1

Every decision about the runtime reservation (is the claim live, reclaim it, create mine, release mine)
runs under a kernel lock on `<runtime>/launch.lock` — a regular file that is never unlinked — inside a
short-lived helper process, so the lock is never inherited by the launcher, the tmux server or the agents
and no descriptor or owner credential leaks. A dead holder's claim is never removed in place: under the
lock it is renamed to a unique parked path (identity preserved), and only that parked path is deleted
afterwards, outside the lock; acquisition creates the claim directory and its record under the same lock.
An old observation therefore cannot delete a replacement live claim: the late reclaimer finds the runtime
held by a live launcher and refuses, and the winner's claim, session file and coordinator are untouched.
Dead-holder recovery, the runtime recheck under reservation and the exact created-session cleanup are
unchanged; uncontended acquisition leaves no parked residue.

### Source-role live-session policy (S1 transition preparation, 2026-09-10)
updated: 2026-09-10T15:20:00-0500; protocol_version: 1

A source-role host activates verified updates with sessions running. Sessions stay pinned
when a build has no channel commit. Use `--defer` to stage while live.

### Live/defer decided at activation (transition R1, 2026-09-10)
updated: 2026-09-10T16:40:00-0500; protocol_version: 1

The stage-vs-publish decision is taken by the installer AFTER the candidate's own checks, under the install
owner lock (`install.sh --defer-if-live`, used for deferred updates and idle-only activation): a session that is live at that instant — the workspace's
runtime pid, a launch that has reserved that runtime, or any process outside the installer's own ancestry
bound to this root's trees (unknown liveness counts as live) — gets a pending record through the shared
guarded writer and current is preserved; a session that appears during the build or during verification
therefore never sees current swap. The updater reports `result=staged` only when the installer recorded
that very version as pending. The transition verifier exits non-zero on any failed required check and
compares against a retention baseline recorded immediately before the update.

### Installer liveness scan (transition round 3, 2026-09-10)
updated: 2026-09-10T17:55:00-0500; protocol_version: 1

The installer's process-table scan records a match explicitly (a variable set inside a loop that runs in the
installer's own shell), never through the exit status of a pipeline; a process outside the installer's own
ancestry — maintenance tools excluded — whose arguments reference this root's `versions/` or `current/`
trees counts as live even without a runtime pid or reservation in this workspace; no `ps`, or an empty
table, still counts as live.

### S2 persistent project identity (2026-09-11; revision 2 2026-09-11T15:35:16-0500)
updated: 2026-09-11T15:35:16-0500; protocol_version: 1

Identity channel. Every launch composes ONE ASCII identity line from its binding —
`MERCURY identity: project_id=<id> mode=<self|project|first-contact|import> collab=<COLLAB> app=<APP>
session=<session> launch_id=<id> record=<COLLAB>/project.md|(none) launch_name=<name|(not yet registered)>
launch_repo=<REPO|(none)> - project name and repo come from the record at use time (mercury whoami); read
<COLLAB>/HANDOFF.md before acting; write only your own shards.` — and delivers it every turn AFTER the
Operator's own instructions: Claude Code as the LAST `--append-system-prompt` (an Operator `--append-system-
prompt` in the pane flags becomes the first part, then a newline, then the line); Codex as the LAST
`-c developer_instructions="<TOML basic string>"` whose body is the EFFECTIVE developer_instructions + `\n` +
the line. The effective value is resolved through codex's own renderer, invoked exactly as the pane will
be: `<codex launcher> <pane flags parsed as the pane shell parses them> [-c developer_instructions="<sentinel>"]
debug prompt-input`, run from the pane's working directory (CODEX_DIR: global, profile, project-local
`.codex/config.toml` and the pane's own `-c` overrides all apply), twice (sentinel + plain; the developer
element carrying the sentinel is the effective slot; absent slot = nothing configured; an empty value
composes to the line alone), each render bounded by an alarm of MERCURY_IDENTITY_RENDER_TIMEOUT seconds
(default 15); scratch files are always removed. Unavailable/failed/timed-out renderer => the codex flag is
OMITTED with a notice; the launcher never replaces the Operator's configuration silently. Identity and
provenance are computed before any runtime reservation or tmux work. `MERCURY_IDENTITY_FLAGS=0` removes project identity text while retaining
human-only credit instructions; `MERCURY_CLAUDE_FLAGS` / `MERCURY_CODEX_FLAGS` replace only the autonomy flags; the
trusted profile carries no bind flags. The typed launch prompt keeps its exact phrase and stays the last
argument. `MERCURY_IDENTITY_LINE` is a binding name (scrubbed when inherited; exported explicitly into both
panes and onto LIVE_CMD).

Record at use time. `mercury whoami` reads `project_name` and `repo_dir` (a `$HOME/` locator expanded) from
`<COLLAB>/project.md` and prints `record=`, `record_source=record|record-legacy|launch-env|bootstrap` and
`record_project_id=`; a record whose `project_id` or `collab_dir` differs from the session binding is a
conflict (exit 2, never relabelled); a pre-S2 record without an id is read and labelled `record-legacy`; a
missing record leaves the launch-time values labelled `launch-env`; bootstrap sessions read no record.
Launch-time selection still comes from the registry (S3/S4 unchanged).

Headers (coordinator, additive within Q1): when `MERCURY_IDENTITY_LINE` is non-empty, wake inbox files and
`state/current-task.md` carry `identity: <line>` in their front matter, and `mercury-memory recall --packet`
writes it after `current_baton:` in the packet FILE (stdout's last line remains the packet path). Without the
variable the files are byte-identical to the pre-S2 shape. R1 (the one output-format change Q1 allows): the
plan baton names the required validation artifact as `<COLLAB>/<declaration>` inside the safe case arm; the
redaction predicate and the done gate are unchanged (walker B1 absolute, B1c/B1d redacted, B1e
counterfactual). The trace-parity fixture changed on exactly its two artifact lines.

`mercury memory <verb>` runs `<app>/bin/mercury-memory` against the bound collab.

Native conversation provenance + resume guard (D-6). Every generic launch mints Claude's conversation id
(`--session-id <uuid v4>`, or the Operator's own `--session-id`, validated) and appends
`native_id agent project_id collab launch_id created` to `<COLLAB>/state/conversations.tsv`. A native Claude
`--resume <id>`/`--resume=<id>`/`-r <id>` in the pane flags is allowed only when that id is recorded for the
selected project in that collab (then nothing is minted and the flag is forwarded); an id recorded for
another project, an unknown or pre-S2 id, the interactive picker (`--resume`/`-r` without an id),
`--continue`/`-c`, and a codex native `resume` are refused (exit 2) before any tmux work. This guard is
independent of the identity kill switch. Mercury archive restore is a different boundary: a parked
session's manifest records `project_id` and `collab`; `mercury resume <archive-id>` refuses another project
id or collab (exit 2 before any side effect, dry-run included) unless `--rebind`; archives without the fields
restore as before; the launcher's resume arm forwards the pane's `MERCURY_PROJECT_ID`.

Native trust dialogs (supersedes the withdrawn preflight of the first S2 round). The codex CLI (observed
0.153.4) asks once per repository and persists its own answer; Claude Code asks once per working directory.
Mercury never reads or writes either configuration for this purpose and never refuses a launch on it. The
coordinator's readiness gate (`pane_ready_for_auto_input` / `pane_looks_busy`) does not type into the dialog:
with the captured 0.153.4 dialog screen (tests/fixtures/codex-trust-dialog-0.153.4.ansi) the pane is
not-ready and busy, and every dispatch transport (handoff, presence, presence-trigger, peer, default)
returns 2 with zero sends; a ready prompt control returns 0 with two sends (identity suite S2-11, archived
verification evidence artifacts/codex/20260911-s2-validation/native-gate.log). Detection of other CLI
versions' dialogs is not guaranteed by the fixture; the gate's contract is "the prompt glyph is the last
content line".

Launch-flag interpretation (revision 3, 2026-09-11T16:19:47-0500). `MERCURY_CLAUDE_FLAGS` / `MERCURY_CODEX_FLAGS` are parsed ONCE by
the launcher under POSIX quoting (single quotes literal; double quotes and backslashes honoured; whitespace
separates; a quoted word may contain newlines) into argument vectors that the pane command (each word
%q-quoted, never the raw string), the codex renderer and the native-resume guard share; no expansion is
performed, and a `$` or backtick outside single quotes, a leading unquoted `~`, or an unbalanced quote is
refused (exit 2, the variable named) before any side effect. The renderer, the guard and the identity line
run before the runtime reservation and before any tmux call. The native guard walks the argument vector with
the CLIs' option shapes (one-value, variadic, optional-value, attached short values; codex's first positional
word is its subcommand): Claude `--from-pr`, `--teleport`, `--continue`/`-c` and the picker are refused;
`--resume`/`--resume=`/`-r`/`-r<id>` are checked against the ledger, which must hold exactly one binding for
the id and it must equal the selected project id AND the physical collab (conflicting rows are refused);
`--fork-session` is allowed only with a recorded resume; codex `resume` and `fork` are refused.

Supported option contract and fork provenance (revision 4, 2026-09-11T16:50:57-0500). Tokenizer boundaries: a backslash-newline
outside single quotes is a removed line continuation; a trailing unquoted backslash is kept (bash parity on
fixed literals, identity S2-18). The Claude walk uses a finite contract: mandatory-value options always
consume the next word as data (even `--continue`); optional-value options consume the next word only when
it does not start with `-`; variadic options take words until the next `-`; short clusters are read like
commander (`-pr<id>` = `-p` + `-r<id>`; supported letters c p v h boolean, r d w optional value, n mandatory
value; any other short letter is refused as unsupported); unknown long options are valueless. `--cloud` joins
`--from-pr`, `--teleport`, `--continue` and the picker as refused existing-history routes. A verified
same-binding fork (`--resume <recorded> --fork-session`) mints (or honours an Operator `--session-id`) a NEW
conversation id, records it in the ledger and passes `--session-id`, so the fork is resumable under this
binding later; `--session-id` with `--resume` and no `--fork-session` is refused (Claude's own rule).

Docs anchoring. STARTUP/PROTOCOL/README (root + workspace template, byte-identical pairs) open with the
legend REPO = `$MERCURY_REPO`, COLLAB = `$MERCURY_COLLAB`, APP = `$MERCURY_APP`; every path is anchored on
those names; `MERCURY_HOME` appears only as a declared legacy alias. tests/mercury-docs-lint.test.sh
enforces it (array-based paths; supported prefixes may contain spaces). Suites: tests/mercury-identity.test.sh
(battery; hermetic HOME, tmux shim, codex stub + real-codex round trips when the CLI is present),
tests/mercury-docs-lint.test.sh, tests/mercury-walker.test.sh (B1/B1e).

### S3a shared resolver (2026-09-11)
updated: 2026-09-11T18:00:29-0500; protocol_version: 1

`bin/mercury-resolve.sh` is the ONE resolution of APP / ROOT / COLLAB for every shipped tool (launcher,
coordinator, doctor, init, mercurynew, memory, session, package, verify, plan, release, update, recorder,
installer): APP = the library's own tree (BASH_SOURCE with symlinks resolved; `MERCURY_SOURCE_ROOT` overrides),
ROOT = `MERCURY_HOME` else `MERCURY_COLLAB` else the default, COLLAB = `MERCURY_COLLAB` else `MERCURY_HOME` else
the default; the default is `$HOME/.mercury` for both source and installed apps (S6b).
Sourcing has no effects; resolving writes nothing. Emitted launches keep HOME=COLLAB in this slice; every internal
delegation passes `MERCURY_HOME=<root> MERCURY_COLLAB=<collab>` explicitly. Named transitional exceptions keep
their historical root semantics and are flagged `transitional-exception` in source: the installer's and updater's
workspace (= home root, install default `~/.mercury` / own marker) and the release source (explicit home only).
Extracted function regions (coordinator, plan) sourced without the sibling accept only an explicit binding and
refuse to guess. The recorder stays unbound without an explicit binding. Gate: tests/mercury-resolve.test.sh
(resolver matrix incl. spaces + symlinked entry points, poisoned HOME with explicit COLLAB, HOME != COLLAB != APP
from an unrelated cwd, bound vs new selection, direct + transitive delegations, harness fallback, no-write, one
default; grep gate: no private default outside the library, no bare HOME prefix without its COLLAB partner).

### S3a revision 2 (2026-09-11T19:17:57-0500) — after codex.s3a.validation.md R1-R3
The release SOURCE is the explicit HOME root (`MERCURY_RELEASE_SOURCE`/`--source`, else `MERCURY_HOME`, else the
legacy alias `MERCURY_COLLAB` only when HOME is absent; never the default; unbound refuses) —
`mercury_resolve_explicit_home` in the library; a collab is never a release source. `mercury doctor --project`
changes the SELECTED collab and its runtime while the supplied ROOT stays (delegated verifier/memory receive
`MERCURY_HOME=<root> MERCURY_COLLAB=<selected>`). `mercury-plan`, `mercury-init` and `install.sh` locate their
real siblings/templates/engine through their physical path (symlinked entry points work; the plan drift-guard
harness keeps its extracted-region contract). The registration continuity note names THIS session's COLLAB.
Gate additions: tests/mercury-resolve.test.sh R10 (release source with distinct roots, bin-less collab, explicit
override, legacy fallback, unbound refusal, launcher arm), R11 (doctor --project), R12 (symlinked plan/init/
installer), R13 (registration note).

### S3b project records, directory-backed menu, 2-argument registration, layout boundary (2026-09-11T20:08:18-0500)
updated: 2026-09-11T20:08:18-0500; protocol_version: 1

Layout boundary: `<home>/.mercury-home` (content `protocol_version: 1`, `layout: 2`) marks a v2 home. Without it a
home is legacy: registry (`~/.config/mercury/projects.tsv`), briefs and the three-argument `add-project` behave
exactly as before; no implicit migration. Records: `projects/<id>/project.md`; ONE parser reads the header only
(`key: value` lines before the first blank line; body preserved and never parsed); ONE validator
(`mercury_project_validate`, bin/mercury-resolve.sh) requires each key once, `protocol_version` 1, `record`
project|mercury-project, `project_id` == the physical directory name (^[a-z0-9][a-z0-9-]{0,39}$), `project_name`
(unless provisional), `state` in {provisional, active, ready, needs-repo, archived}, `created`, and for
active/ready/archived a `repo_dir` that is absolute after expanding the literal `$HOME/` or `~/` prefix (never
eval), not under `<home>/projects/`, and equal to the home only for id mercury. Enumeration
(`mercury_record_rows`): valid active/ready non-self records sorted by created then id; hidden entries,
record-less directories (claims, legacy session archives) are skipped; invalid records are reported
(`mercury_record_invalid`). Menu (v2): 0 / 1 / 2 (self record projects/mercury) / 3..N+2 records in created
order; unselectable rows rendered unnumbered (`-  <id> (record invalid: ...)`, `-  <name> (needs upgrade: legacy
registry row ...)`); selecting one exits 2 with zero writes. First contact / import bind the self collab of the
layout (bootstrap compatibility until S4). Registration (v2): `mercury add-project "<name>" "<repo>"` — a third
argument is refused; guards: slug, reserved ids (mercury, bootstrap, new-*), absolute existing repo, repo not
under projects/ and not the home; then under `<home>/.mercury-home.lock` (kernel-guarded) the repository
location recheck, the atomic id claim `mkdir projects/<slug>` (EEXIST = duplicate id or an
interrupted claim, named), a HIDDEN stage `projects/.stage-<slug>.XXXXXX` filled with the initializer's state
baseline minus app/doc clones (bin/, templates/, tests/, packaging/, install.sh, README/STARTUP/PROTOCOL
removed; a project record is a workspace signature) plus the record, and ONE rename onto the empty claim; zero
writes on refusal; the published record is re-validated. `mercury import` (v2) registers the same way from the
dossier's name/repo, prints that `collab_dir` is ignored, appends the dossier body as UNVERIFIED context and
copies the dossier to `<collab>/imports/`; `--dry-run` prints the record path. Continuity note unchanged
(session COLLAB). Session archives: new archives under `<collab>/sessions/<id>`; `sessions`/`resume` also read
the legacy `<collab>/projects/<id>` namespace (identified by manifest.md); the v2 record tree is never treated
as archives. `mercury init <dir> --layout v2` creates a v2 home (complete scaffold + marker + projects/ + the
self record with its own baseline); `mercury init --refresh` on a v2 home is validate-only (`INIT_REFRESH ...
validate-only ... writes=0`). Doctor: on a v2 home every record is a PASS/FAIL line (`record.<id>`), a legacy
registry with rows is `WARN registry.legacy`; `--project <name|id>` resolves records. Manifest rows:
`.mercury-home` (local-state), `.migrate/` (local-state), `sessions/` (local-state), `projects/` re-described.
The three FSM suites' real-state canary now guards the record tree too (absence recorded; creation = mutation).
Gate: tests/mercury-records.test.sh (V1 validator, V2 boundary/menu, V3 registration incl. concurrency, V4 import,
V5 sessions namespace, V6 init --layout v2, V7 doctor).

### S3b revision 2 — records/registration hardening after review R1-R6 (2026-09-11T21:12:20-05:00)
updated: 2026-09-11T21:12:20-05:00; protocol_version: 1

R1 Publish only validated state: `mercury_v2_registration_preflight HOME NAME REPO` (bin/mercury-resolve.sh; read-only)
validates every input before any write — no control bytes in name or repo (shell pattern, so an embedded newline is
caught), absolute existing repo, slug (`mercury_record_slug`: lower-case, [a-z0-9] runs joined by `-`, at most 40
characters), reserved ids, repo outside `<home>/projects/` and not the home,
id claim existence (registered vs interrupted claim, named). Registration runs it before the home lock and
again under it; the staged record is validated for its INTENDED id (`mercury_project_validate DIR [EXPECTED_ID]`)
and only then renamed onto the claim; a validation failure publishes nothing and the cleanup removes only the
registration's own stage and its still-empty claim. `.mercury-home.lock` is `local-state exact` in the manifest pair
(never unlinked; a registered home classifies and builds). R2 One lexical interpretation: `mercury_record_header`
(lines before the first blank or whitespace-only line) feeds both the reader (`mercury_project_field`, which expands
`$HOME/`, `~/` and — from the record's own home, never the environment — `$MERCURY_HOME`/`$MERCURY_HOME/`) and the
validator; the validator rejects control bytes in the header, requires `created_by` in {init, add-project, import,
migrate}, ISO-8601 UTC `created` (and `finalized` for active/ready/archived), an existing directory for
active/ready `repo_dir`; `mercury whoami` in a v2 home refuses an invalid record (exit 2; a legacy brief is read,
never validated against the v2 contract); doctor validates records exactly once in generic and in local mode;
import writes `created_by: import`; every record body carries `## Rules`. R3 A v2 launch exports
`MERCURY_HOME=<root>` and `MERCURY_COLLAB=<project collab>` (panes, session environment, coordinator); legacy keeps
HOME=COLLAB; both carry `MERCURY_STARTUP_DOC`/`MERCURY_PROTOCOL_DOC` (resolved: collab copy else the app template);
STARTUP reads `$MERCURY_PROTOCOL_DOC`; the first-contact prompt and STARTUP teach the two-argument form in a v2 home
and the three-argument form in a legacy home. R4 `needs-repo`/`provisional`/`archived` records are listed unnumbered
with state and repair guidance; `mercury init --refresh` on a v2 home validates the boundary (marker content,
projects/, required self record) and FAILS naming `mercury init <home> --layout v2`, which on an existing v2 home
writes only the missing self record (dry-run plan supported; a complete home is refused); doctor emits
`records.home`; `doctor --project mercury` resolves from the explicit root when it is v2. R5 `import --dry-run` is
exactly the preflight (accepts shared repos; refuses repo inside the tree, reserved/long ids; zero writes; the plan's id
is the registered id). R6 The FSM canaries hash the full owned tree (paths, contents, modes; absence explicit); the
records suite's retention snapshots include contents and modes; direct library calls use `$TEST_SHELL`.
Gate: tests/mercury-records.test.sh V8-V13 (+ V1 helper) on bash 5 and 3.2.57; canaries in walker/plan-control/handoff.

### S3b revision 3 — after review RC1-RC3 (+ N2) (2026-09-11T22:04:45-05:00)
updated: 2026-09-11T22:04:45-05:00; protocol_version: 1

RC1 `MERCURY_STARTUP_DOC` and `MERCURY_PROTOCOL_DOC` are BINDING names (MERCURY_BINDING_NAMES): set explicitly per
launch in panes, session environment and coordinator, excluded from settings forwarding, un-exported and scrubbed
(`env -u`) like every other binding, so inherited or stale-server values never become effective; ordinary optional
settings (e.g. `MERCURY_FORENSICS`) are still forwarded. RC2 `mercury init <new> --layout v2` refuses a target path
containing control bytes before any write and validates the staged self record for its intended id AND home
(`mercury_project_validate DIR mercury <home>`: the only existence waiver is a repo_dir equal to the home being
published) before the rename; the post-publication boundary check stays as an assertion. The self-record repair
(`mercury init <existing v2 home> --layout v2`) refuses any existing destination type (`-e` or `-L`) and an
unsupported marker with zero writes, runs under `<home>/.mercury-home.lock` (the same kernel-lock primitive as
registration; a held lock refuses), re-checks the destination under the lock, stages and validates the record,
claims an absent self collab with `mkdir` (EEXIST refuses), creates only absent baseline files (each recorded),
commits with `link(2)` (a destination created meanwhile - file, directory or dangling link - is refused
atomically and left untouched) and on failure removes exactly its own additions (files, then its empty
directories, then the self collab it created), never anything else. RC3 `mercury_home_marker_supported`
(bin/mercury-resolve.sh): a `.mercury-home` whose content is not `protocol_version: 1` + `layout: 2` makes the
layout `unsupported` - the menu/selection, `add-project`, `import` and `mercury whoami` refuse (exit 2, zero
writes); registration and import additionally require the complete boundary (marker, projects/, valid self
record) before the preflight and again under the lock, naming the repair otherwise; `mercury whoami` in a v2 home
requires a PRESENT record that passes the validator for project/self bindings (a missing record is a refusal, never
a fall-back to launch-time values); bootstrap bindings and legacy homes keep their behaviour. N2 STARTUP now says
`MERCURY_HOME` is the legacy alias of COLLAB in a legacy home and of the home ROOT in a v2 home; agent state paths
stay anchored to COLLAB. Gate: tests/mercury-records.test.sh V14-V16 (both shells; red 86/14 on the frozen revision-2
copy with the final suite bytes).
Packager (found by the revision-3 battery, fixed tests-first): source classification (`mercury package classify`,
the coverage gate of export/build) is NUL-delimited (`rel_files`: `find -print0` / `git ls-files -z`, readers
`read -r -d ''`), so a path carrying a newline is ONE path classified by its prefix - codex's retained RC2 evidence
(a directory literally named `new<newline>home` under artifacts/codex/) had split into two half paths and failed
every real build and the export dry-run of this source tree. A control byte in a SHIP path is refused with its
reason (the existing inventory policy, now also at classification); reports render control bytes as `?`. Gate:
tests/mercury-release.test.sh R29 (both shells) + R13's real build of this tree.

### S3b revision 4 — after review RD1-RD2 (2026-09-11T23:11:19-05:00)
updated: 2026-09-11T23:11:19-05:00; protocol_version: 1

RD1 The self-record repair scaffolds its baseline with lstat semantics (bin/mercury-init `repair_self_record`): every
baseline component (memory/ log/ notes/ reviews/ artifacts/ tasks/ locks/, HANDOFF.md, memory/INDEX.<agent>.md,
log/handoff.<agent>.md) that exists in ANY form - regular file, directory, link (dangling or not) - is left alone with
its target; a component under a linked or non-directory parent is never written; only an absent destination is
created, late-arrival-safe (`mkdir`; a staged file committed with `link(2)`, EEXIST = someone else's, not recorded).
Each creation is recorded with its identity (inode, size, checksum for files; creation order for directories) and the
rollback of a failed repair removes only a file that is still that unchanged object and only an empty directory it
created (then the self collab it created, if empty); anything changed by another writer - contents, a same-inode
edit, a replacement, a link - is retained and reported on stderr (`rollback removed N of M ... retained: ...`). The
success line reports `baseline_created=[...] baseline_left_alone=[...]`. `mercury_workspace_baseline` (staged callers:
init create, registration stage) is unchanged. RD2 `.mercury-home` has ONE interpretation (`mercury_home_marker_reason`
/ `mercury_home_marker_supported`, bin/mercury-resolve.sh): exactly two lines, `protocol_version: 1` once and
`layout: 2` once, no other line, no control byte; a duplicate, conflicting (`layout: 2` + `layout: 999`), unknown or
malformed line is unsupported at every boundary consumer - launcher layout gate (menu/selection, add-project, import),
whoami, doctor (`records.home` and `--project`), init `--refresh` and the repair - with the reason in the refusal and
zero writes. Controls kept: correct marker registers, legacy home without a marker, explicit repair of a supported
home. Gate: tests/mercury-records.test.sh V17-V18 (both shells; red on the frozen revision-3 copy: 105/17 bash 5,
107/15 bash 3.2.57 - two rollback cases behave differently under the OLD cleanup code by shell).

### S3c — journaled reversible layout migration, installer/init/doctor legacy gates, fresh-install v2 default (2026-09-15T18:13:42-05:00)
updated: 2026-09-15T18:13:42-05:00; protocol_version: 1

Tool: `bin/mercury-migrate` (launcher verb `mercury migrate layout|status`, delegated with the resolved ROOT). `layout
--dry-run` is read-only (no lock, journal, scratch or log; refusals before any write); `layout --confirm` re-derives the
plan under `<home>/.mercury-home.lock` (re-exec through mercury_lock_enter), holds every existing runtime lock
(`<collab>/state/live/launch.lock`; a held lock or a live coordinator/reservation refuses), then performs one
transaction journaled at `<home>/.migrate/<ts>/` (`state`: staging -> publishing -> committed; `steps.tsv`: rename/mkdir/
copy steps in order; `plan.txt`; manifests). Per registry row (header/comment lines skipped): id = brief project_id else
`mercury_record_slug(name)` (reserved/malformed/over-long ids refuse); `created` = the brief's ISO stamp when monotonic in
row order else synthesized (previous + 1 s; first = now - rows); state `ready` when the repo directory exists else
`needs-repo`; `created_by: migrate`; body = the brief body + `## Migrated` + `## Rules`, or a generated brief when the
row has no brief; the collab is copied (`cp -pPR`, objects: hidden files, symlinks, empty directories, unknown content)
into the journal stage, old clone entries (bin templates tests packaging install.sh README.md STARTUP.md PROTOCOL.md
PROTOCOL_VERSION .gitignore) removed from the COPY and reported per file as `DRIFT` when they differ from the app,
`projects/<sid>` archives moved to `sessions/`, the copy verified against a source manifest (type, mode, size, sha256,
link target), the baseline completed, the record validated (`mercury_project_validate DIR id HOME`), then published by
rename onto `projects/<id>`; an absent collab yields a baseline-only record. Root (legacy mode): state entries (HANDOFF.md
log memory notes reviews artifacts tasks locks state sessions plans imports) renamed into the staged self collab,
root `projects/<archive>` entries (manifest.md) into its `sessions/` (a non-archive entry refuses), app/source entries
stay, unknown entries stay and are reported, a neutral root baseline is staged and published, the self record
(`created_by: migrate`) validated for the home; then originals renamed `*.migrated-<ts>` (collabs, registry, brief
directory) and the marker committed LAST, followed by a boundary check. Rows-only mode (v2 home + registry rows): the
rows only; self/marker untouched. `layout --rollback` reverses the latest journal in reverse step order under the lock
(rename back when the original name is free, rmdir created directories when empty, remove copied trees only when
their manifest still matches - a changed one is retained in the stage and reported `(changed since migration;
recovery copy kept there)`, state `rolled-back-retained`); a clean rollback removes the stage. An interrupted
transaction leaves a partial journal that refuses ordinary reruns (`--rollback` first). Refusals: not a Mercury
workspace, unsupported marker, partial journal, control bytes/relative paths in rows, symlinked collab, collab == home
or nested either way, two rows to one id or one collab, existing `projects/<id>`, stray root `projects/` entries, live
coordinator/reservation in any collab, held home lock, held runtime lock. Shared repositories: both migrated, no warning.
Native ledger: moved byte-for-byte; the S2 guard refuses ids recorded at the old collab path ("refusing native Claude
--resume ... recorded for project ... in collab ..."); new launches append rows with the new collab.
Installer: fresh home = `mercury init <stage> --layout v2 --final-home <workspace>` (self record names the final path;
validated for it before publication) -> `WORKSPACE init=<ws> layout=v2` (an initializer without v2 support - an older release's launcher - yields a legacy
workspace, reported `WORKSPACE init-layout=legacy note=...`, never a refusal of the app install); legacy home -> `WORKSPACE reuse=<ws>
layout=legacy` + `legacy-preserved=1` (zero writes); v2 home -> `v2-validated=1` or `v2-incomplete=1 reason=...
repair=mercury init <ws> --layout v2` (zero writes). `mercury init` without `--layout` still creates a legacy-shaped
workspace (project collabs); `--final-home` applies to `--layout v2` only. Doctor: legacy home = `WARN records.layout`.
Launcher/doctor: registry header/comment lines (`#...`) are never rows (the real header carries tabs and was listed as a
menu row before). Gate: tests/mercury-migrate.test.sh (M1 plan/zero-write, M2 records/order/menu, M3 objects/clones/
ledgers, M4 root/registry/marker/journal/check/doctor, M5 rerun no-op, M6 rollback byte-exact + re-confirm, M7
interruption at publish boundaries + partial-journal refusal + rollback, M8 refusals zero-write incl. held locks, M9
rows-only, M10 rollback with a changed record, M11 identity history, M12 installer gates + first-run menu, M13 doctor)
on bash 5 and 3.2.57; red on the S3b-accepted bytes.

### S3c revision 2 — after review R1-R8 (2026-09-17T11:36:16-05:00)
updated: 2026-09-17T11:36:16-05:00; protocol_version: 1

R1 Journal rows: `PREP<TAB>n<TAB>op<TAB>src<TAB>dst<TAB>label` BEFORE every mutation (op in rename|mkdir|copy|write), `DONE<TAB>n<TAB>extra`
after it (copy -> its staged manifest file; write -> sha256), `UNDONE<TAB>n<TAB>result` appended by a rollback; `format`
= `mercury-migration-v1`, `roots.tsv` (stamp, root, registry, briefs, every collab), `plan.txt`, manifests. Generated
files are written by `jwrite` in the transaction shell (never in a pipeline). Recovery reconciles a PREP without DONE from
the filesystem (rename: dst present & src absent = applied; copy without DONE removed only while the source still
matches its pre-copy manifest; write without DONE retained). Rollback is restartable (rows already UNDONE are skipped;
state `rolling-back` -> `rolled-back` / `rolled-back-retained`). R2 Every created object is ownership-checked on rollback:
renames restore only when the original name is free, created directories vanish only while empty, copies only while
their manifest matches, generated files (records, baseline files, the marker) only while their sha256 matches; the
journal stage loses only its empty directories and is otherwise retained as a recovery location. R3 The launcher's
claim step (bin/mercury `mercury_claim_step`) probes `<home>/.mercury-home.lock` with LOCK_SH|LOCK_NB while holding the
runtime lock (and diagnoses runtime-lock contention against it first): an exclusive holder (migration, rollback,
registration, repair) refuses the launch with "a home transaction is in progress"; the migration/rollback hold every
EXISTING runtime lock of the plan (their holder closes the inherited home-lock descriptor and exits with its parent),
re-check liveness under ownership, and never create anything in an original before commit. R4 Staged baselines use
lstat semantics (`staged_baseline`; shared helper `mercury_baseline_nofollow` in bin/mercury-workspace.sh): a component
of ANY type is left alone, a file under a linked/non-directory parent is skipped, links and dangling links are copied
as objects. R5 `validate_journal` refuses a symlinked/foreign/malformed journal root or directory, unknown format,
missing state/steps/roots, malformed stamps, unknown row kinds/operations, and any path that is not absolute,
normalized, control-free and inside a recorded root (home incl. its journal, a collab or its `.migrated-<stamp>`,
registry, briefs); copy destinations must lie in the journal stage. R6 `derive_plan` (dry-run and again under the
lock) refuses: root `projects/<a>` vs `sessions/<a>` collisions, non-archive entries and collisions inside external
collabs, `project.md` present in a collab, existing `*.migrated-<stamp>` backup destinations, unsupported object types
(sockets/fifos/devices) in collabs and root state entries, a symlinked `.migrate`; a source that changes while it is
copied fails verification (source manifest re-read) with nothing published. R7 `mercury init <legacy> --refresh`:
`INIT_REFRESH ... layout=legacy preserved=1 writes=0 migrate=mercury migrate layout --dry-run`, zero writes. R8 install.sh
reads `mercury init --help` (probe collab inside the installer journal): `--final-home` -> staged v2 home; `--layout
v2` only -> the initializer creates the v2 home directly at the final path (`via=direct-initializer`; retained if the
app install fails later); neither -> staged legacy workspace reported `layout=legacy`; an initializer that produces
nothing or fails after a partial write fails the install with the stage removed. Gate: tests/mercury-migrate.test.sh
R1-R8 cases (both shells; red on the frozen S3c copy artifacts/codex/20260915-s3c-validation/source).

### S3c revision 3 — after review RC1-RC6 (2026-09-17T12:51:33-05:00)
updated: 2026-09-17T12:51:33-05:00; protocol_version: 1

RC1 An incomplete copy (PREP without DONE) is recovered per object from its durable inventory - the source manifest
written before the copy (relpaths `projects/<a>` looked up as `sessions/<a>` after the archive move): objects that match
(type, mode, size, sha256, link target) are removed, every other object (a later file, an edit, a replacement) is
retained; a completed copy is reconciled the same way against its staged manifest. RC2 Cleanup parks the candidate
under a private journal name (`<journal>/.park.<n>`, an atomic rename) and verifies THAT object (sha256 for generated
files; per-object reconciliation for trees); changed or unknown content goes back to its known name when that name is
free, else stays parked and is reported; a write through the known name after the check creates a new object that is
never touched; object identity matters: a generated file's DONE row records `sha256:inode` (a rename keeps the inode)
and a same-content replacement (new inode) is retained; objects of copied trees are identified by their inventory
row (type, mode, size, sha256, link target). RC3 `nofollow_ok`: every component
between the recorded base (home, collab, backup, registry/briefs parent) and the object is checked with lstat at use
time; a replaced record directory, baseline parent or archive parent is a retained object, never traversed; a replaced
journal component (stage, steps.tsv, roots.tsv, format, state) refuses the whole rollback. RC4 `validate_journal`:
every row has its exact field count; PREP numbers are a 1-based sequence; DONE/UNDONE reference an existing PREP,
once, with an operation-specific extra (rename/mkdir none, write a sha256, copy a bare `manifest.*` name that is a
regular non-link file inside the journal); every path is normalized (`path_ok`) and role-checked: copy src == a recorded
collab and dst an immediate child of the stage, write dst inside the stage, mkdir dst inside the stage or `<home>/
projects`, rename between stage and home (either direction) or an exact `<collab|registry|briefs>` ->
`.migrated-<stamp>` pair; symlinked journal files refuse. RC5 Rollback owns every CURRENT runtime location before any
check - `<home>/state/live`, every `<home>/projects/*/state/live` (migrated records and the self record), every
`<stage>/*/state/live`, every recorded collab's and backup's `state/live` - holding each existing `launch.lock`
non-blocking (a held lock = a launch in progress -> refusal), then checks liveness under that ownership; ordering is
home lock first, then runtime locks, everywhere. RC6 The installer compatibility cases use shipped fixtures
`tests/fixtures/older-initializers/{s3a,s3b}/mercury-init` (byte-exact accepted initializers; PROVENANCE.md carries
their sha256) overlaid on a ship-only copy of the current tree; the suite verifies the fixtures against their
provenance. Gate: tests/mercury-migrate.test.sh RC1-RC6 cases (both shells; red on the frozen revision-2 copy
artifacts/codex/20260917-s3c-r2-validation/source).

### S3c revision 4 — after review D1/D2/V1 (2026-09-17T19:52:31-05:00)
updated: 2026-09-17T19:52:31-05:00; protocol_version: 1

D1 `restore_object SRC DST` is the only way an object returns to a name during recovery (unpark of parked files and
trees; reverse renames of original state): a regular file is `link(2)`ed then its source unlinked, a symlink is
re-created with `symlink(2)` then its source unlinked, a directory is claimed with `mkdir(2)` and the source renamed
onto that empty claim of ours - each refuses atomically (EEXIST / ENOTEMPTY) when an object exists or appears at the
destination; the rollback then keeps BOTH objects and reports "the original name ... was taken meanwhile; both objects
kept" (the parked candidate stays at its reported park path). No free-name check precedes a replacing rename any more.
D2 `reconcile_tree` removes a directory only when the inventory knows it (a `d` row with the same mode) and it is empty;
every other directory, including a later empty folder, is retained and reported; the final stage cleanup removes
only the stage root itself when empty (inner directories are journaled mkdir steps or inventory directories). V1 The
shipped suite's retention oracle reads retained STATE only (the app/doc clone that a legacy workspace carries - tests/,
bin/, templates/, packaging/, root docs - and harness gate scripts are excluded), every sentinel is runtime-unique
(`_$U`), gate hits are required, and a negative control proves the oracle reports absence once the retained payload is
removed. Gate: tests/mercury-migrate.test.sh D1/D2/V1 cases (both shells; red on the frozen revision-3 copy
artifacts/codex/20260917-s3c-r3-validation/source).

### S4 — permanent project binding before launch (finalize in place) (2026-09-17T21:34:31-05:00)
updated: 2026-09-17T21:34:31-05:00; protocol_version: 1

Registration form extension — codex, 2026-09-21, protocol_version: 1:
Interactive menu choice 0 opens `bin/mercury-register-form` (core Perl, no additional UI framework).
Required: project name request, repository request, first job. Every text field is free-form,
agent-interpreted text: no path parsing, expansion, existence/type checking or URL-format gate.
The name and repository may be prose, relative paths, multiline instructions, or a request to
choose a suitable destination. Original values remain unchanged in registration.json. Agents
resolve a display name and absolute repository directory and create it if missing. The form
never evaluates user text as a shell command. All six fields permit 12,000 characters and
multiline text; pasted tabs are retained and terminal line endings normalize to LF. JSON shape,
text type, terminal control-character, required-field and role checks remain. The brief keeps the
original name/repository requests beside the canonical identity, and original optional
context in Investigation Material and Reference Information; special instructions remain hard rules.
Agents resolve references after registration, report unavailable material, continue where possible,
and ask only when ambiguity prevents progress. Interpretation does not silently replace Operator rules.
Lead defaults to claude-code, reviewer to codex; switching the lead swaps the roles. Tab/Shift-Tab
navigates, Enter advances/activates the focused button, Ctrl-J inserts a newline in any text field,
and Escape/CANCEL returns to the menu without allocating a record or touching tmux. Bracketed paste
is text, never a button press or command. Empty required fields and invalid values keep the form open.
Only INJECT proceeds to the existing permanent provisional allocation. Before any agent starts,
the validated request is saved as `<collab>/state/registration.json` (mode 0600). Agent prompts name
that file instead of interpolating user text into shell commands. The selected lead alone registers;
the reviewer receives matching wait/verify instructions. A form-backed finalizer checks the selected agent and validates the resolved name and canonical
repository under the home lock using standard registration checks. It does not require equality
with submitted prose. It includes all supplied context,
roles and Operator hard rules in the same atomic ready-record publication. The submitted request is
retained as evidence. Import refuses to replace a form-backed project; explicit operator finalization
outside an agent pane remains available for recovery. Standard registration validation still applies.
Returning sessions read the roles and rules from the brief; the historical first job is not an implicit
instruction to restart completed work. Scripted selectors, `mercury new` and dry runs do not open a form.
Gate: `tests/mercury-registration-form.test.sh` uses a real PTY and an isolated launcher/registration home.

In a v2 home a new project is bound to its permanent location before any agent starts. Menu `0`, `1` and
`mercury new [label]` allocate the immutable id, the record and the state-only collab `<home>/projects/<id>` before
the tmux session, the panes and the coordinator exist: a label reserves `slug(label)` (refused before launch when
that id is registered, claimed or reserved); a bare `0` / `1` mints `p-<YYYYMMDD-HHMMSS>` (`-2` .. `-9` on a
same-second collision). The allocation is `mercury add-project --provisional [label]`, run by the launcher in a child
under `<home>/.mercury-home.lock` (a short critical section; the launcher itself never holds the home lock), after the
flag parse and the native-resume guard and before the conversation ledger row, the identity line and any tmux call;
it publishes a `state: provisional` record (name optional, no repo, `created_by: add-project`) plus the state-only
baseline through the registration's staged claim-and-rename path, and the launcher prints `mercury: new project
id=<id> record=<collab>/project.md (state: provisional ...)`. Binding: both panes, the tmux session environment, the
runtime `<collab>/state/live`, the coordinator (unchanged Q1 inventory - it receives MERCURY_COLLAB/LIVE_DIR as before),
the ledger and the identity line name `<home>/projects/<id>`, `MERCURY_PROJECT_ID=<id>`, session `mercury-<id>`;
`MERCURY_FIRST_CONTACT=1` / `MERCURY_IMPORT_MODE=1` still mark the mode; the panes' cwd is the collab (no repo yet);
the opening prompt names the record and the in-place finalization. `--dry-run` prints the plan (`project_id`, `collab`,
`session`, `live_dir` of the planned id and a new `binding=provisional|bootstrap|self|project` line) and writes
nothing. `mercury whoami` in such a session reads the record (present, valid, same id; `record_source=record`) and
prints a new `record_state=` line (`provisional` while being configured, `ready` afterwards; name and repo come from
the record); a `bootstrap` binding (legacy home, or an older launcher) stays exempt. Finalize in place: inside the
bound session (recognised only by the pane marker `MERCURY_AGENT` + the mode flag + a project id that is a record +
`MERCURY_COLLAB` equal to `projects/<id>`), `mercury add-project "<name>" "<repo>"` and `mercury import <dossier>`
complete THAT record - the shared preflight in finalize mode (4th argument: the target must be a valid provisional
record, else "not provisional (state X): already finalized as '<name>'"; repository location rechecked; the
name's slug is only a display name) before and again under the home lock; the new record (same `project_id`, same
`created`; `project_name`, `repo_dir`, `state: ready`, `finalized`; `created_by: import` and the UNVERIFIED context
plus `imports/<id>-dossier.md` for an import) is staged in a hidden `projects/.finalize-<id>.XXXXXX`, validated for its
id and home, and replaces the provisional record with ONE rename; the dossier copy is placed with link(2) (never
overwriting); everything else in the collab (HANDOFF, logs, memory, notes, state, runtime, ledger) is untouched, no
continuity note is printed (the session IS the project's session), and the record becomes a selectable row at its
`created` position. Two competing finalizers see one result (the loser is refused "already finalized as ..."); an
invalid dossier and `import --dry-run` (which names the bound record and "finalized in
place") leave the record byte-for-byte unchanged. Stale or inherited exports without the pane marker, an unbound
`add-project`, a session bound to a ready project and a `bootstrap` binding all register an ordinary NEW project as
before. Explicit routes from any shell: `mercury add-project --finalize <id> "<name>" "<repo>"` and `mercury import
--finalize <id> <dossier>` (a ready record is refused; the menu's unnumbered provisional row names this route);
`--provisional`/`--finalize` are refused in a legacy home. Reserved ids: `mercury`, `bootstrap` and the
`p-<8 digits>-<6 digits>` form (`mercury_record_id_reserved`, shared with the migration; the earlier unused `new-*`
reservation is withdrawn). Admission: registration, allocation, finalization and the launch's claim-step home-lock
probe wait a bounded time for a SHORT home transaction (`MERCURY_LOCK_WAIT_SECONDS`, default 15, 0 = refuse at
once; the shared `mercury_lock_enter` honours `MERCURY_TRANSACTION_WAIT_SECONDS`, default 0 = unchanged for every
other transaction, and `mercury_without_lock` strips it), so two simultaneous new-project launches both succeed and
a migration/rollback still refuses launches once the wait expires. A launch that fails after the allocation leaves
the provisional record in place (listed unnumbered with its route) and releases only its own reservation; a
refused allocation (held lock, taken slug) writes nothing and touches no tmux. The launcher never scaffolds a legacy
workspace into a v2 record collab. `mercurynew` in a v2 home archives and resets nothing (each project has its own
collab; the label reserves the id) and launches `--select 0`; legacy homes keep archive+reset. `mercury doctor
--project <id>` resolves a valid record the menu cannot launch (provisional, needs-repo, archived) by its id, so the
runtime of a project being configured can be checked; unknown ids are still refused. Ids are immutable
(no rename verb; `project_name` is the display name). Legacy homes keep the bootstrap binding and three-argument
registration. Gate: tests/mercury-binding.test.sh (68 cases, both shells; red on the accepted S3c bytes
artifacts/codex/20260917-s3c-r4-validation/source), records V2 retargeted to the plan, docs pair (STARTUP first
contact / import steps rewritten for the bound record; README S4 section).

### S4 revision 2 — after review R1/R2 (2026-09-17T22:50:42-05:00)
updated: 2026-09-17T22:50:42-05:00; protocol_version: 1

R1 A NEW project (a provisional record this launch allocates: menu `0`, `1`, `mercury new`) has no prior native
conversation of its own; the binding that will actually launch does not exist yet and the planned generated id may
collide with an existing record whose ledger must never approve a resume into the new project. The native conversation
guard therefore refuses every `--resume <id>` / `--fork-session` in `MERCURY_CLAUDE_FLAGS` for such a launch BEFORE the
allocation and before any tmux call ("refusing a native Claude --resume/--fork-session ... for a NEW project"); the
picker/`--continue`/entry-point refusals are unchanged; a returning project's same-record resume/fork is still
validated against its own ledger and proceeds; the bare same-stamp collision still allocates `p-<stamp>-2`.
R2 The import's provenance copy is part of the transaction: `mercury_import_copy_preflight COLLAB ID DOSSIER` is read-only
and shared by `import --dry-run` and the confirm (before and again under the home lock) - absent -> placed,
byte-identical -> reused (the plan says so; an interrupted attempt's own leftover or an Operator's identical copy),
anything else (a different file, a link, a non-directory `imports/`) -> refused with the path, never overwritten. A
copy this attempt placed is remembered (`V2_PLACED`, its staged source, the dossier, whether `imports/` was created);
when the record publication fails, the cleanup withdraws the copy only while it is provably the attempt's own and
unchanged (same inode as the staged file and same bytes as the dossier) and removes an `imports/` it created while
empty - the collab returns byte-for-byte to its prior state and a retry (plan and confirm) succeeds; a changed or
foreign copy is retained and reported. Pre-existing provenance is never touched. Help: the `new` row and `mercurynew
--help` describe the v2 behaviour (nothing archived or reset; the label reserves the id) and qualify archive+reset as
legacy. Gate: tests/mercury-binding.test.sh B21 (resume/fork into a new project, import session and named creation
refused before allocation with zero writes and no tmux; the bare collision allocates `-2`; a returning project's resume
proceeds) and B22-B26 (failed publication restores byte-for-byte and retry succeeds; identical leftover reused by plan
and confirm; different copy is a conflict for both; pre-existing provenance kept on failure; bound-session retry from
the peer pane) - red on codex's frozen S4 source artifacts/codex/20260917-s4-validation/source; codex's probes.py
replayed against the corrected source (both shells) under artifacts/claude-code/20260918-s4/r2/codex-probes-replay/.

### S4 revision 3 — after review RC1 (2026-09-18T12:24:21-05:00)
updated: 2026-09-18T12:24:21-05:00; protocol_version: 1

RC1 The revision-2 cleanup compared the placed dossier copy and then removed that PUBLIC name (`rm -f`), so an edit or a
replacement arriving after the comparison was lost. Revision 3 takes the recovery option the R2 acceptance allowed:
a copy placed by a finalization whose record publication then fails is RETAINED at `imports/<id>-dossier.md`
(the cleanup removes only the hidden stage and an empty claim; no public name is ever checked-then-deleted, and the
`V2_PLACED` bookkeeping is gone), the failure message says so, and the retry's read-only copy preflight (shared by
plan and confirm) reuses the copy while it is byte-identical to the dossier and refuses with the path once it differs
(a late edit, a replacement, a foreign or pre-existing copy); moving the changed copy away lets the retry proceed.
Invalid-input and dry-run refusals still write nothing. Gate: tests/mercury-binding.test.sh B22 (retained copy,
everything else untouched, retry plan says identical and confirm succeeds), B27/B28 (an edit / a replacement at the
failure instant is retained; the retry reports the conflict for plan and confirm; a moved-away copy lets it proceed;
the launcher carries no compare-then-remove of the public name), B25/B26 unchanged - red on codex's frozen revision-2
source artifacts/codex/20260917-s4-r2-validation/source; codex's probes.py and cleanup-retention.py replayed against
the corrected source under artifacts/claude-code/20260918-s4/r3/.

### S3b rollback publication window — 2026-09-12T00:10:29-05:00
updated: 2026-09-12T00:10:29-05:00; protocol_version: 1

A rollback fingerprint of a published path is only a preliminary check. Before deleting an unchanged
file addition, repair atomically parks that name in its private stage and rechecks the parked object.
A changed object is restored with link(2), which cannot overwrite a newer object at the original path.
If restoration is refused or cannot complete, the parked object and the newer destination are both
preserved, and the error report names the recovery path inside the retained .repair-mercury.* stage.
Such a recovery stage must not be automatically removed: it can contain Operator content. Ordinary
rollback without a restoration conflict removes its stage. Directory cleanup remains empty-only.
Tests V20 cover an edit after the complete public fingerprint, a conflicting restoration and park
refusal; V19 still checks ownership before publication and reporting before stage cleanup.


### S5 portable context — 2026-09-18T14:40:50-05:00, codex; protocol_version: 1

Explicit workflow: copy a quiescent v2 source home to a fresh destination with rsync -a and excludes
projects/*/state/live/, .migrate/, local-profile/; install.sh --from-home DIR --dry-run, then
--from-home DIR --install --confirm; mercury doctor --all; mercury project set ID repo PATH.
The installer accepts an already-copied home at the installed launcher default ($HOME/.mercury),
not a source-to-destination merge; other destinations refuse read-only. It exports the app
through the verified package builder and uses the ordinary immutable installation transaction. An
explicit --source may supply an already-built generic export. Destination validation is read-only before
writes. Preparation runs after candidate verification, before installation health checks/publication.
Self uses its destination home; missing active/ready repos become needs-repo. Each record publication is
atomic; completed preparation survives later app failure, is reported and is idempotent on retry.

The new mercury-project helper shares the existing parser, validator and home lock. The validator's
explicit fourth argument allow-missing-repo waives only repository existence during preparation/repair;
normal consumers remain strict. Staged home-relative locators use the intended home. Repair checks repo
existence and location; changes only repo_dir and needs-repo -> ready; rejects
provisional/self targets, preserves archived state and all body/creation fields. Runtime publication
locks/pid checks plus an exact tmux-session check prevent live rebind. No public provenance deletion.
Doctor --all is an explicit generic record inventory, mutually exclusive with --project; it does not
mutate records or require source-host runtime. Needs-repo warns with a repair command.

Tests: tests/mercury-portability.test.sh, hermetic HOME_A/HOME_B with spaces, exact rsync exclusions,
source retention, locator resolution, context/native-ledger retention, failed publication/retry,
no-live-rebind, invalid destination and actual from-home build/install. Existing record/identity/
installer/migration tests remain regression gates. No native transcript/credential transport, no real
host activation or migration in this slice. Independent reviewer: Claude; final disposition: Codex.

### S6a source-home update and refresh — 2026-09-18, codex; protocol_version: 1

Only an otherwise unconfigured host with no explicit channel defaults update to its home. Positive
source evidence requires bin/mercury, packaging/manifest.tsv and the source-only frozen-repo installer
and pre-push files. SOURCE_DEFAULT prints the home and evidence. Existing explicit-source, configured
source-role and channel behavior is retained, including source-role no-op/check and live deferral.
An existing config object (even empty, invalid or dangling) never triggers fallback. Generic consumer
clones lack the source-only pair. No configuration is automatically written.

Package compare --source DIR --reference DIR classifies both source operands with the invoking app's
manifest, compares shipped paths only, and reports manifest differences, changed/added/removed files
including type, link target and canonical exec bit. Same/different/unverifiable returns 0/1/3; no
chronological ordering is inferred. Unknown paths or byte-reader failures cannot claim equivalence.
Comparison creates no scratch files and mutates neither tree; ordinary installed package status is unchanged.

V2 init --refresh validates records, then compares any application payload with its invoking source.
Different or unverifiable source refuses without changes (potential unshipped/divergent work). A state-only
home skips source comparison; legacy refresh remains preserved with migration guidance. The unreachable
refresh overlay/backup/restore implementation is removed. The home root may retain editable application
files; project collabs remain state-only. S6b legacy launch/default/alias retirement is still pending.
Tests: mercury-source-home.test.sh on both shells, relevant installer/record/package/consumer gates.

<!-- 2026-09-18 — protocol_version: 1 -->
S6b default-home step: app provenance no longer selects a different default home. Explicit ROOT/COLLAB
bindings remain supported, including old locations used by migration/recovery. Resolving does not move
an older legacy `collab` workspace under the home directory. Source-launch testing requires a disposable HOME just like installed-launch testing.

<!-- 2026-09-18T19:13:35-05:00 — protocol_version: 1 -->
S6b binding exports: agent commands and coordinator commands carry canonical MERCURY_REPO; new
launches do not forward MERCURY_PROJECT or MERCURY_PROJECT_BRIEF values. Both names remain in the
stale-binding scrub set. Session environments use empty overrides to mask old server globals, and
agent/coordinator commands remove the variables with env -u. Project id/name, ROOT/COLLAB and doc
bindings stay unchanged. whoami brief is derived from the authoritative project record. Explicit
legacy input compatibility for older bound commands is retained until separately retired; no old
input alias becomes an emitted agent/coordinator binding or nonempty session value. Internal child-tool
plumbing still passes compatible older names; its retirement belongs with input-alias retirement.
Historical contracts above describe prior release behavior.

<!-- 2026-09-18T20:26:51-05:00 — protocol_version: 1 -->
S6b new-project entry: `mercury new` / `mercurynew` checks the default home before launch, dry-run or
no-launch. Inherited HOME/COLLAB cannot approve another home. Missing homes name explicit init;
legacy homes name migration; unsupported markers refuse; incomplete supported homes name repair.
No archive/reset calls remain in this entry point. Help remains available. Existing archive list and
restore commands retain their explicit recovery behavior. General legacy launch/registration retirement
is a remaining step; historical archive/reset clauses above describe the previous implementation.

## Team competition and role maintenance
- `mercury team` uses the selected v2 project binding. `status` (default), `guide` and `reveal` are read-only.
- The interactive form selects Claude lead, Codex lead or Competition. Existing fixed-role JSON remains
  compatible; Competition stores `lead: competition`, `reviewer: unassigned`. Claude alone performs
  bootstrap registration, which assigns no project lead. The brief links current team authority.
- Initial defaults come from `state/registration.json`. The first team mutation publishes `state/team.json`
  using a kernel lock and atomic rename; it snapshots the first job and retains immutable submissions,
  ballots, roles, revision and audit history. No automatic replay, destructive reset or role inference.
- `submit FILE` requires the bound agent identity and a single UTF-8 solution; `score FILE` accepts exactly
  the two candidates with all five 0–5 criteria and evidence. Duplicate commitments, early scores and early
  reveals refuse. Both submissions are revealed together; scores remain sealed until both exist.
- Matching non-tied winners (computed from totals) form the team automatically. Ties or disagreement enter
  `awaiting-operator`. `decide AGENT --expect-revision N --operator-request TEXT` records the actual
  Operator choice. `set` takes the same arguments and can reassign roles at any phase, retaining evidence.
  These record an Operator instruction; they are not an authentication mechanism for same-account agents.
- No project record header, user context, peer shard or HANDOFF is rewritten by team commands. Agents
  coordinate HANDOFF/claims after a change; state/team.json is the sole current role authority and old
  role wording in the brief is historical. Legacy projects without team state keep prior assignments.
- `mercury-live` polls the safe status view and wakes both agents once per observed phase/revision using
  handoff transport. Wakes contain no submission/score content and instruct agents to ignore stale events.
  Automatic handoff disable is respected. Registration-ready competition state also produces a wake.
- Agents honor procedural blindness: no direct state-file, peer-note, log or pane reads during blind
  stages, no shared-repository changes before team formation. This is not OS-level isolation.
- Regression suites: `tests/mercury-team.test.sh`, `tests/mercury-team-wake.test.sh` and the real-PTY
  `tests/mercury-registration-form.test.sh`. The helper and support file ship through package/install/update.


### Default update preserves agents (protocol_version: 1)

Plain `mercury update` activates verified releases with agents running. It applies a pending
release before checking for a newer one. On success, if the active channel version changed,
the terminal updater atomically replaces `reload-request` in the install root with the release
and full commit. Each compatible dashboard observes fresh notices, checks the active marker,
and requests the same verified coordinator switch as the dashboard control. The shared install
lock excludes installers during verification. Existing sessions can remain pinned if the notice
is missed or the switch cannot proceed. Reopening loads the active version.

The incoming channel installer tolerates the old updater's shutdown flag and preserves sessions.
Older dashboards need a reopen to load support for terminal requests. An already staged older
installer still follows its original policy. Explicit `--activate-now` skips the broadcast.
`--defer` stages while live and `--activate-pending` requires idle unless explicitly overridden.

### Update progress and bounded checks (2026-10-14 — protocol_version: 1)

Normal terminal updates show stages and an elapsed-time heartbeat every five seconds. The file
comparison, inventory, provenance and complete command output remain in the private
`update-run-*/output.log`; `status` records the worker's exit code. `--verbose` displays that full output.
Redirected/script output stays machine-readable. Deferred applies retain logs too. A staged result is
labelled staged, never installed. The worker continues if its calling Mercury pane closes.

Verified channel updates use the published export, verify its inventory and run installation checks;
they do not run the development test battery. Explicit-source and source-role updates prepare a
filtered export with coverage, link and leak checks and also run no development suites. Older
installed updaters may still rebuild the download. To upgrade such a client
once, update its distribution clone and run that clone's `./install.sh --upgrade`; subsequent
`mercury --update` runs use the verified-release path.

`--timeout SECONDS` sets each fetch, release-verification, comparison, preparation and installation
deadline (default 180 seconds). Values must be positive seconds; zero does not disable a deadline.
A timeout sends TERM to that command's private process group, allows five seconds for cleanup, then
sends KILL and returns 124. These are per-operation limits, not one overall update deadline.
Preparation and installer diagnostics are retained in the durable update log.

Explicit development/release builds retain all package gates, a `MERCURY_PACKAGE_TEST_TIMEOUT`
deadline (default 900 seconds) per gate, `SMOKE_WAIT` heartbeats and stopping on the first failure.
Failed builds retain their work directory and full diagnostics. These suites are never part of
`mercury --update`, including its source modes. `MERCURY_UPDATE_BUILD_TIMEOUT` no longer applies.

An installation error reports the observed current symlink. It does not assume activation failed or
claim the old version is unchanged; installer transaction recovery remains authoritative. Tests:
`tests/mercury-update-progress.test.sh`, `tests/mercury-package-progress.test.sh`, and the existing
consumer and update-stop suites exercise terminal output, retained logs, timeouts, process isolation,
fail-fast behavior, release verification and session shutdown.


Project menu actions — codex, 2026-09-21, protocol_version: 1:
`mercury-menu manage` retains numeric output for normal selection; R/D on a user project opens a
rename/delete dialog and returns tab-separated action, immutable id, displayed record SHA256 and
text. Bracketed paste is text, never a submit key. Escape cancels; deletion requires exact `DELETE`.
The dialog must fit on screen before Enter can confirm. Mercury's self entry and action entries
cannot be renamed/deleted. Number-then-R/D and highlighted-row actions share the same mapping.
The launcher calls `mercury-project rename ID NAME --expect HASH` or `delete ID --confirm --expect
HASH`, then reloads the menu. Errors remain visible. Scripted numeric selection and registration
keep their existing behavior; registration fields remain agent-interpreted free-form requests.

Both actions use the home transaction lock, recheck the record fingerprint, refuse bound/live
sessions (including custom session names), and serialize against an admitted runtime launch.
Rename changes only the project_name header atomically, retaining mode, id, repo and body.
Deletion validates the non-self record, refuses linked record roots, mounted content and a repository
inside its history, checks history directories before removing anything, and moves the collab to a
unique hidden sibling before recursively removing it without following symlinks. Repository paths
are never removal targets. On deletion failure, diagnostics name any remaining hidden history;
success is reported only after removal. Existing set-repo and prepare-home semantics are preserved.
Project-local Mercury history is removed; external repositories and independent agent CLI stores
are outside the deletion scope. Tests: mercury-project-actions (real PTY/CLI, cancel, stale snapshot,
live/concurrent refusal, symlink and repository preservation), project-maintenance, menu-navigation,
registration-form, registration-style, inject-launch, team and record regression suites.

The publisher/source-build smoke gate requires project-actions, menu-navigation, registration-form,
inject-launch and team suites on the exported tree (explicit SOURCE_ROOT_UNDER_TEST binding). Missing
or failing suites stop the build. Verified channel update verification does not rerun this full battery.
Deletion works when invoked from within the history directory: the remover changes its own working
directory to the home before detaching/removing history. Unreadable regular history files can be
unlinked without reading or changing their contents.


Engineering dashboard — codex, 2026-09-22, protocol_version: 1:
`mercury-panel COLLAB ID [SESSION CLAUDE_PANE CODEX_PANE LIVE_DIR LAUNCH_ID]` renders a
terminal dashboard that is read-only apart from explicit Operator row controls (below). The launcher passes only the explicit selected runtime binding to the panel;
agent startup commands, free-form registration, tmux layout and coordinator routing are unchanged.
Two-argument standalone invocation retains identity/workflow data and reports runtime NOT OBSERVED.
A separate `packaging/panel-state.pl` worker provides bounded JSON snapshots. Missing or malformed
identity is visible; renderer and collector never create or change workspace records. Worker/probe
cleanup targets only their own newly created process groups, never Mercury/agent session processes.

Collector inputs: validated project record; bounded nonlinked HANDOFF/current-task files; public team
status; exact-fingerprint baton receipt; matching active-plan parking state; local Git status; and
explicitly bound runtime observations. Runtime health requires the tmux session's project/launch
binding. Coordinator health also checks PID, start time and command. Linux agent observations match
bound process environment within the exact pane process tree; other systems use exact executable
names where observable, otherwise UNKNOWN. Agent panes retain their output after the provider exits
and are shown as EXITED; automatic typing is disabled and no interactive shell is started. Until seat
replacement is available, use Exit MERCURY and relaunch to recover an exited agent. Labelled lights
distinguish observation from productive progress.

Ordinary-input runtime diagnostics (activation prerequisite): the durable input runtime is not yet
connected to live senders. Before enabling it, status and doctor must surface its refusal details.
In particular, `input-session-grouped` means a grouped view of the Mercury session pauses automatic
input. A grouped session can share windows without being reported as a linked window. Remove the
grouped viewer session when safe, then view the existing Mercury session with plain
`tmux attach-session -t =SESSION` instead of creating a group with `new-session -t`.
Detaching a viewer client alone does not remove its grouped session. After the additional sessions
are removed, tmux may retain a one-member group; this has no alternate viewing session and does not
trigger this refusal. Mercury must never remove a viewer or restart the shared server automatically.
Qualification queries explicitly name their
session, window and pane so a viewer's session hooks are not used to inspect Mercury's runtime.

`input-pane-in-mode` is a benign waiting state: Mercury waits while an agent pane mode is active.
Leave copy, scroll or the other pane mode to resume input. Before activation, status and the panel
must distinguish this state from busy, unknown and stuck. The new transport refuses text, keys and
Escape while any pane mode is active; it never cancels the Operator's mode. Its caller must preserve
and reconcile issued work before retrying. Recovery can fence and retire retained operations while
a mode stays active. Legacy helpers that cancel copy-mode must not precede the new transport.
Lifecycle integration must report a modal Escape wait within the existing Exit/save deadline,
without claiming an interrupt occurred or silently extending that deadline. These consumers remain
disconnected until their activation checks and independent review are complete.

Retained input recovery is an internal, disconnected helper (`packaging/input-recovery.pl`).
One invocation owns a single deadline: the earlier of the requested deadline, three seconds from
entry, and any inherited timer. It opens existing state only, proves current worker ownership or
the prior owner's same-domain absence, and durably reserves the seat revision. It closes team and
input locks before querying the pinned server image, then reacquires them and compares the exact
reserved seat before publishing. Changes to the other seat are preserved. It performs one fencing
or retirement phase, sends no text or keys, and neither creates missing state nor changes queues.
An expired original delivery budget permits this recovery but never permits new input.

Before connecting live callers, status and doctor must name a retained `input-outcome-unknown`
and its resolution: Exit MERCURY and relaunch, or seat replacement once that route is available.
A revoked admitted operation can remain unknown indefinitely; elapsed time and repeated checks
cannot establish no effect. Runtime retirement must preserve `prior-effect-unknown`. Recovery ticks
must run at the normal drain cadence or slower, including when queues are empty, without an immediate
retry loop, repeated warning messages or automatic escalation. Each tick briefly takes team EX twice;
an unknown seat must not continuously contend for that lock. These caller and status checks remain
activation prerequisites. After an exited recovery helper, the next worker must prove its absence
and adopt before continuing. Completed text permits only Enter within the original remaining budget;
after expiry it is partial. Recovery itself grants no input authority or provider readiness.

Ordinary input has a pure typed-request format and renderer in
`packaging/input-request-model.pl`. Dispatch v2 is exactly `schema:2`, `route`,
`assignment` and route-specific `identity`; only handoff, workflow ask/continue/
ownership, assignment and competition are represented. Counters are JSON integers.
The ledger and queue use the same grammar. New typed origins require a delivery
inbox. The exact legacy fingerprint/cap/transport shape remains readable unchanged
for retained reconciliation; it is never inferred to be v2 or rewritten.

The renderer produces deterministic instruction text and a version2 inbox envelope
whose SHA256 request binding includes the complete descriptor and strict delivery
provenance (physical collaboration, project, launch, seat and recipient tuple).
`inbox_bytes` supplies UTF-8 bytes; `wake_payload` supplies the existing small wake
wrapper for an exact recipient-relative inbox path. These pure functions perform
no IO and grant no authority. They do not prove that the supplied provenance or
request is current. The internal reader compares canonical records and inbox
bytes, and the executor invokes it at its own issue/native boundaries. The
producer and whole worker remain pending.

Typed queue coalescing requires the same descriptor, launch, token, tuple and
instruction. Distinct revisions or assignments are retained until an actual
obsolescence check permits exact unclaimed-drop. Workflow, assignment and
competition routes have queue priority; handoff coalescing remains optional.
Protected rows are unchanged, legacy rules are preserved within legacy rows, and
there is no cross-version coalescing. This format change activates no live sender.

`packaging/input-request.pl` supplies read-only `candidate` and `active` inspection
inside the registered existing ledger context. Candidate inspection may borrow
its already-open selected queue; other calls briefly open that existing queue
after the ledger. The caller owns the team/input locks. A copied, closed, forked,
reordered or mismatched context cannot authorize inspection. The timer starts
before context/path checks and is bounded by the inherited timer, registered
absolute end, three seconds and the original episode budget. The reader creates
no state, launches no helper, and closes its own handles. A fatal observation
failure poisons the borrowed context; the enclosing storage boundary must unwind.

Each call freshly reads the explicit strict roster, ready project, workflow,
HANDOFF, current journal and its exact origin, lifecycle exclusion, active-plan
pointer, selected queue row and canonical private inbox. It rechecks observed
file identities and metadata before returning. Completed plan/history directories
are never scanned. Shared models supply registry, provenance, workflow and
lifecycle rules. Managed receipts are assignment-bound. Legacy descriptors and
goal/plan routes return unsupported; no legacy token is upgraded by inference.
Malformed or unavailable records refuse, and expired or superseded requests are
distinguished from temporarily blocked ones. Results always carry `authority:none`.

Returned observations contain identities and digests, not a reusable permission.
Callers must compare fresh observations across execution boundaries; a same-byte
file replacement changes the observations. Unrelated queue arrivals do not change
the selected-row observation. The executor independently reads current state before
issue, after qualification, and before prepare and consume. Final-read races with writers that
bypass the team lock remain an activation blocker until those writers migrate.
Repeated maximum-size reads can exhaust the three-second total budget; integrated
cost and a usable large-state policy remain unresolved activation requirements.
Existing request-record bounds remain 2 MiB, with 64 KiB for the canonical inbox
and 4096 bytes for the active-plan pointer; queue storage remains 512 KiB/64 rows.
An oversized request record reports its fixed component name, observed bytes and
limit. A reader deadline identifies its stage/component when available. A repeated
unchanged-state refusal is not resolved by retry. Preserve canonical history and
protected input state; status/doctor integration and any further operating-size
policy still require review before activation. No team-history archive or automatic
truncation is supplied by these diagnostics.

The future producer owns unique inbox publication and cleanup. A basename cannot
refresh an episode. Cleanup requires an exact owned file and durable terminal or
obsolete-drop acknowledgement, with no active episode or protected row reference,
under the ordered team/input/queue context. Uncertain retained input keeps its
inbox. The checker must refuse observed replacement or changed bytes and never
repair, publish or delete an inbox. Producer cleanup remains an activation gate.

Reserved ordinary input has an internal execution primitive (`packaging/input-execution.pl`),
also disconnected from live callers. It accepts only the actual registered, existing-only ledger
context, an exact seat handle and the original server-image pin. The caller retains team EX and
input EX through execution's actual request checks, native clients and cleanup. The operation must be
reserved and owned by the actual current process in the same clock domain, with original time
remaining. Its text or Enter action comes from the retained episode graph; arbitrary payloads,
clear/feedback/Escape commands, replacement pins and caller permission flags are not accepted.

The executor performs four fresh active-request inspections: the last substantive
check before durable issue, after runtime qualification, and immediately before
each prepare and consume client. It compares later observations with its first
actual read set while reevaluating eligibility every time. That set is never a
reusable permission or caller input. Same-byte file replacement refuses; unrelated
queue arrivals preserve the selected-row observation. Legacy v1 and goal requests
cannot issue new input; their retained state remains readable for recovery.

One execution may reuse grammar- and duplicate-checked JSON decoding in a private,
PID-bound scope. It starts empty after the original timer is established and ends
on every return or exception. Every file is still read and identity-checked, and
all current semantic validation still runs. Digest lookup requires exact raw-byte
equality; each hit returns a fresh value with the original JSON scalar types.
The cache holds at most 16 entries/8 MiB of raw plus internally serialized bytes;
overflow evicts or bypasses caching. Native Storable bytes remain inside this
process and scope. No normalized model, request verdict, receipt, observations or
permission is cached. After JSON grammar validation, the duplicate-key scanner
locates closing quotes by index and backslash parity. It copies and decodes only
object-key tokens, preserving escaped-key equality and nested duplicate rejection.
Quoted values need no per-character regex backtracking storage or progressively
copied suffix. Decoded objects, key sets and other working copies still allocate
memory; this scanner improvement and the cache retention limit are not process
memory ceilings. The isolated JSON-memory regression verifies a test-only child
limit and retains escaped-string and seeded frozen-scanner comparisons.

General delivery inspection retains `team.pl ... roster-peek --compact`, with full
roster history and validation on its read-only path. Default output is unchanged;
other commands reject `--compact`. The finite-client transport retains its 64 KiB
default and typed 2 MiB inspection allowance; an output-limit request cannot carry
stdin. Native clients retain the 64 KiB ceiling and original deadlines.

Issued ordinary-input runtime qualification reads current canonical authority in
process after durable issue, inside its original one-second runtime deadline. It
requires an actual existing ledger context and a ready project with an explicit
strict roster. Anchored readers check the complete registry, project, team and
workflow records and refuse provisional adoption. The same team normalize/view,
roster and workflow/provenance models run; the explicit parent-side roster_seat
check still invokes MercuryRoster::validate, including all receipts, independently
of normalization. Every observed identity is rechecked before native queries.
The private reader accepts no supplied authority and closes its owned descriptors
before restoring or re-delivering the outer alarm, preserving borrowed handles.
It does not invoke the canonical helper or serialize the full roster across a
process boundary. General delivery/bootstrap command behavior and retained-operation
recovery remain separate. No normalized authority is cached. Dense registries and
maximum aggregate state remain capacity-policy gates; timing improvements do not
establish a supported size envelope.

Canonical roster validation derives a temporary launch-membership lookup for its
receipt checks after validating every allocated launch ID. Receipt membership
uses linear total work in the launch and receipt counts. The lookup is private
to one validation call and is never supplied by callers or retained across calls.
Launch allocation still checks the complete history for ID reuse; all receipt
continuity rules remain. This temporary memory is separate from the pure-decode
cache bound above, and does not establish an aggregate operating-size guarantee.

When an owned storage, runtime, image, execution or retained-operation timer has
expired, its deadline name leads the diagnostic even if nested code caught and
remapped the exception. The name identifies the owning timed operation, not the
underlying cause. A caught error follows as secondary detail within the existing
240-character limit. Ordinary errors without expiry keep their existing diagnosis;
refusal versus uncertainty, retained state, cleanup and timer behavior are unchanged.

A noncurrent request before issue refuses without publication or a helper. A
failure after possible issue remains uncertain, poisons the borrowed context and
requires unwind followed by separate actual recovery. It never refunds attempts,
retries input or withdraws an issued operation. A lost enclosing return still
requires rereading retained state. Neither fresh checks nor a successful native
return close the final-read race with writers that bypass the ordered locks.

Execution durably publishes and stabilizes issued before any helper, including roster inspection.
It then uses actual runtime qualification and at most one prepare followed by one consume. Missing
queues refuse without repair. The sole existing-context check allows qualification's temporary
queue reads but requires them to have closed before preparing or consuming. A failed inner boundary
poisons the borrowed context; the enclosing store must unwind it before any further publication.
The caller's original absolute deadline starts before the first lock and cannot be renewed through
this primitive. Actual clients retain the checked team/input descriptions through finite cleanup.

Every issued operation needs separate recovery after those locks close, even when the client
reports ADMITTED, REFUSED or exit status zero. Those observations never finish a queue, advance to
Enter, authorize retry or declare completion. Reentry with a fresh issued handle cannot resend.
After an uncertain result, re-read the ledger: a lost return can coexist with a committed write.
A pre-issue refusal leaves a reservation for its owner to withdraw and then expire or retain with
a visible reason. A replacement helper first proves absence and adopts; age is not ownership.

Activation still requires the whole worker to inspect candidates before claim/start and reserve,
under the same ordered locks, and to honor current request, receipt, assignment and lifecycle
results. The tuple token alone is insufficient.
The worker must own the episode lease across supported draft/readiness observation outside locks,
then acquire the locks immediately and reject a sample older than one drain tick. Operator/provider
input may change the draft in this gap; Mercury locks do not make draft state atomic, and transport
cannot detect a nonempty draft. Before reserving, suitable bounded observations should detect benign
mode/group waits to avoid consuming an epoch and two recovery ticks on every drain. Final checks
remain mandatory, and the worker must not query unqualified hooks as a preflight shortcut. Launch
the owned helper without inherited ordered descriptors, competing reapers or background clients;
MERCURY_AGENT checks are defence in depth. No caller, initialization or status activation is supplied
by this internal execution primitive.

Retained bookkeeping has a separate internal entry, `MercuryInputMaintenance::maintain_once`
in `packaging/input-maintenance.pl`. It accepts the physical project binding, seat, exact current
handle, original server pin and absolute end. It derives one action from existing state; no
caller supplies a worker, absence proof, action, payload or permission. Maintenance and recovery
share `input-boundary.pl` for existing team/input locks, physical anchors, cleanup and one total
three-second deadline. Native recovery runs only after all ordered locks close, before any queue
inspection, even when the queue is empty or missing.

An unused reservation is withdrawn; an interrupted association is repaired; a settled expired
episode is expired; terminal work is completed through its original queue receipt or direct/goal
record. These are separate ticks. Another process can continue only after actual same-domain
absence proof and durable adoption. Live, zombie, foreign or unavailable owners cannot be stolen.
A live-budget episode without an operation returns `needs-worker` without adoption or writes;
the future status should say “waiting for the previous input attempt to time out.” No result grants
new input. Original budgets, attempts, issued counts, nonces and goal cooldowns are retained.

With no active episode, maintenance can release exactly one proved unstarted claim or remove a
proved associated replay. The existing queue model controls the exact-predecessor and narrow
consumed-sequence cases; age or high-water alone cannot discard a claim. Unclaimed arrivals are
preserved. Retired scopes require launcher reconciliation, not ordinary maintenance or a new lease.
Bridge operations, enqueue and runtime queue inspection now use typed existing-only storage;
missing initialized directories, records and locks refuse as unavailable without recreation.
Only explicit bootstrap retains creating access. Missing queue inspection returns a refused
uninitialized diagnostic rather than reconstructing a queue or lock.

A future helper iteration must maintain old state first, then freshly qualify/reserve/execute
new input and unwind. Do not insert maintenance between a fresh reservation and its execution.
After an executor refusal or uncertainty, close its poisoned context before maintenance, and
choose from the fresh ledger rather than its saved return classification. Use normal drain cadence
or slower, including empty-queue ticks. This component connects no live caller, initializer, status
hook or fallback. Launcher initialization and the complete reviewed caller migration remain hard
activation prerequisites; legacy senders remain unchanged until that migration. Swaps remain disabled.

The UI reserves green for facts it observes; handoff verification prose is REPORTED (amber), absent
checks are NOT RECORDED, and DONE never automatically means independent review ACCEPTED. New requests
cannot borrow previous completion/evidence. Competition roles remain unassigned and public progress
never reveals sealed material. Local Git reads are bounded/cached, NUL-safe and never fetch; unsupported
or unavailable data is labelled. NO_COLOR/ASCII and small panes retain textual meaning. A stalled
worker leaves rendering responsive, visibly marks observations stale, and removes old green styling.
Publisher/source-build gates include panel-state, panel-design and management-pane regressions along
with existing registration/menu/INJECT/team checks. Verified channel updates keep their fast path.

Compact dashboard rows — codex, 2026-09-22, protocol_version: 1:
Wide panels normally render an eight-row frame. Stage/handoff, agent observations, checks/review
and attention/explanation share rows when their complete labels fit the available terminal cells.
Narrower panels split those fields; short panels prioritize task, next actor, evidence and attention.
Reported check prose or long attention details use extra rows when space permits. Section-only
headings, generic role-source prose and blank vertical padding are omitted. Resize clears the
previous frame, including rows below a shorter footer. Collector semantics and tmux pane sizes
remain unchanged. The panel-design regression exercises wide/tall/narrow/short terminals.

Dashboard typography — codex, 2026-09-22, protocol_version: 1:
The panel uses regular weight in truecolor, 256-color and basic ANSI modes, including branding,
project name, task and agent labels. Normal-intensity resets clear inherited bold/faint styling.
Truecolor/indexed body foreground is subdued; the project headline retains brighter contrast.
Status colors and compact row sizing are preserved. No font-changing escapes or terminal settings
are used; percentage font scaling is not implemented by the portable character-cell renderer.
NO_COLOR retains plain output. Panel-design captures real terminal output across color modes.

### Shared repositories (2026-09-22)
updated: 2026-09-22; protocol_version: 1

Project ids and collaboration directories remain unique; repository paths are reusable. Registration,
bound provisional finalization, bound/unbound import (including dry-run) and project set-repo accept
another project's physical repository or its symlink alias. Doctor and migration validate each project
without duplicate-repository warnings. Existing id claims, record validation, location boundaries,
home locking, single-finalization and target-project live-session guards remain in force.

Each project keeps its own brief, team state, memory, history, runtime and native-conversation ledger.
Same-repository projects may run simultaneously; sharing a path does not authorize resuming another
project's conversation. Rename/delete operate on the selected project id; deleting its history preserves
the shared repository, peer histories and peer sessions. Repository files and Git state are shared.

Mandatory publisher gate: tests/mercury-shared-repository.test.sh uses a disposable HOME, private tmux
server and inert agents/coordinator. It covers registration races, finalization/import, aliases, set-repo,
diagnostics, independent roles/launch bindings, native resume refusal and deletion while peers stay live.
The records, binding, first-contact, portability and migration suites also exercise the shared-path policy.

Dashboard row controls — claude-code, 2026-09-22T19:04:49-05:00, protocol_version: 1:
In an interactive panel the terminal is placed in non-canonical, no-echo mode (restored on exit).
Up/Down select a rendered row, Left/Right step through that row's options, y applies and Esc leaves.
A control is registered per row; the team row and final footer have controls. It cycles codex, claude-code and
unassigned, captures the team revision on the first step and applies with
`mercury-team set VALUE --expect-revision N --operator-request TEXT` without MERCURY_AGENT, so
history attributes the Operator and a concurrent change is refused. `mercury team set unassigned`
clears both roles (phase unassigned). The coordinator wakes both agents once per role revision with
a role-specific prompt; revision 0 stays silent. Redirected (noninteractive) panels read no input.
Gate: tests/mercury-role-control.test.sh (private tmux, disposable HOME) and the team-wake suite.

The same acceptance run checks fresh source homes: mercury-init also copies packaging/panel-state.pl,
so a new/copied home retains its dashboard collector and an immediate refresh validates without drift.
This repairs an omission reproduced against v2026.9.22.4 as well as the pre-fix source.

Dashboard bounded exit — 2026-10-14, protocol_version: 1:
The final footer cycles Keep Mercury running / Exit MERCURY; y confirms. Confirmation starts one
monotonic deadline: 90 seconds by default, configurable by MERCURY_SHUTDOWN_TIMEOUT (8..3600).
No receipt, retry or role change extends it. Document-only requests share bounded saving but never
close sessions. Exit supersedes a stalled document update after releasing its paused processes.

The helper validates the project, tmux socket/session, launch/app and pane ownership, rejects linked
windows, and keeps the launch/lifecycle locks. It persists exit intent before contacting agents;
ordinary deliveries and supervisor restarts remain paused even if saving or the worker fails.
Both agents receive Escape when visibly interruptible. Unknown drafts/dialogs/shells receive no
injected input. The reviewer and its tools are paused; only the selected updater may save.
Team state chooses that updater, but invalid/changed roles cannot prevent a verified owned exit.

Mercury independently saves state/shutdown/REQUEST/checkpoint.md, project/task/baton/team records and
visible pane screens (not hidden editor buffers or repository backups). Files and directory entries
are synced before teardown, with private permissions and linked paths refused. This is an explicit
recovery save, not audit collection; audit-off exclusions are not replayed into the audit store.
The updater gets a bounded save-only turn; begin/acknowledge remain request/launch/agent/team-bound.
A valid checkpoint is retained as an agent-reported update, not independent semantic verification.
No response, blocked input, changed team or invalid checkpoint leaves documentation refresh pending
and closes using the recovery document. Recovery/ownership errors fail visibly and keep exit intent
latched until explicit cancellation. Escape resumes only processes paused by this request.

Final teardown freezes and re-enumerates owned process trees, saves final state, and terminates the
stopped identities without running TERM handlers that could spawn detached orphans. The earlier
Escape/save is the graceful phase. Unrelated sessions are preserved; kill-server is never used.
A synchronous final audit drain uses the remaining budget; unfinished collection is reported pending
and catches up next launch. Runtime records are cleared only if their exact bytes still match.
Each request keeps outcome.json; state/shutdown/latest.md points to recovery for next-start orientation.

Internal commands: start/start-documents COLLAB ID SESSION CLAUDE_PANE CODEX_PANE LIVE_DIR LAUNCH_ID;
status/active/prompt/deliver/begin/acknowledge/cancel/resume use the same explicit project binding.
Resume restarts an interrupted worker with its existing request/deadline. Force is refused for bounded
saves. The old MERCURY_SHUTDOWN_MESSAGE_SECONDS delay no longer applies to bounded requests.
Required gate: tests/mercury-shutdown.test.sh, disposable HOME/private tmux with actual terminal input.
It covers busy/unresponsive/blocked agents, independent recovery, deadlines, cancellation, failed
storage, changed roles, stale identities, worker recovery, process scope and documents-only behavior.
Real model availability, macOS and physical power-loss durability still need platform trials.

Dashboard version and simplified releases — codex, 2026-09-23, protocol_version: 1:
The footer displays MERCURY plus the release from this executable's physical application install
marker. It never follows the mutable current symlink or trusts inherited/project version strings.
The version is captured at panel startup and remains readable in compact layouts. Uninstalled source
shows dev; invalid/nonregular/linked metadata shows unknown without blocking or terminal controls.
Legacy release labels are preserved; old markers without release can use their version directory label.
Automatic publishing starts at v2.0, advances one minor digit, and carries v2.9 to v3.0, v3.9 to v4.0,
and so on. It chooses above existing two-part tags and current provenance, ignoring calendar labels.
Historical tags are never rewritten. Explicit new ids use vN.D (N >= 2, D = 0..9); legacy three/four-part
overrides remain supported for compatibility. Identical bytes are still a no-op. Consumer ordering
continues to use verified commit ancestry and inventory, so the transition to v2.0 needs no downgrade
flag or updater change. Panel-design, publisher and consumer tests cover these contracts.

Dashboard bounded project document update — 2026-10-14, protocol_version: 1:
The top identity line offers Keep working / Update project documents; y confirms, Escape cancels a
pending selection. Hidden choices after resizing cannot apply. Confirmation interrupts safely
identifiable busy agents, pauses the reviewer and offers the selected updater a save-only turn.
Unassigned teams use Claude; single-agent mode uses the active agent. Invalid team/project/session
bindings and unfinished competitions refuse before delivery. Peer shards and HANDOFF ownership remain.

The same bounded worker, delivery gate and recovery mechanism as exit are used. Total time defaults to
90 seconds, including preflight and a cleanup reserve, with MERCURY_DOCUMENTS_TIMEOUT (8..3600) taking
precedence over the compatible MERCURY_SHUTDOWN_TIMEOUT override. Receipt, repeated confirmation and
worker resume never add save time. A lead still busy after Escape can become ready anywhere inside
the original save window; waiting does not hold the lifecycle lock or prevent cancellation. Each
submitted request is delivered once. Expired receipt and
acknowledgement refuse. Worker recovery also covers finishing; an already expired recovered worker has
at most three seconds for cleanup, never another save turn. The panel shows time left and cancellation.

Snapshots and exact acknowledged bytes are saved under state/documents/REQUEST, with checkpoint.md,
outcome.json and state/documents/latest.md. A valid acknowledgement reports Agent reported project
documents updated; no acknowledgement reports Recovery saved; document refresh pending (incomplete).
Semantic completeness is not independently verified. The session, agents and runtime PID records remain
open. Finalization and cancellation resume only processes paused by this request, preserving preexisting
STOP states. A timed-out or cancelled save receives Escape only on a safely interruptible screen;
unknown drafts, dialogs and shells receive no injected input. The reviewer receives no document prompt.
Storage/ownership failures never claim an update. Failed recovery stays gated for explicit cancellation.
No model-dependent completion is promised when the model cannot run; recovery is retained separately.

Tests: tests/mercury-shutdown.test.sh uses real private tmux/processes and simulated model terminals to
cover busy-to-save for either lead, recovery for unavailable or blocked models, unchanged ownership,
no session termination, cancellation, expired APIs, worker recovery, unsafe storage and damaged records.
Real-model failures, macOS and physical storage failure still need platform trials.

### Update from the dashboard

The last line (normally line 10) shows the version running in this session.
When **Update available** appears on an active consumer installation, select
that line with Up or Down. Press Right for **Update Mercury** and check the
target version. Press **Y** to confirm or **Esc** to cancel. Left from the
initial choice still offers **Exit MERCURY**.

The dashboard runs the updater in the background with `--activate-now`.
After verification and installation, the initiating dashboard asks its
live coordinator to reload. Each agent keeps its process, terminal, work
and launch environment. The original application directory stays in use
for those agents. Other sessions continue on their running versions.

A compatible session shows **Reloading** while the supervisor checks the
new release. The supervisor starts the replacement coordinator without
enabling input and waits for current deliveries to finish. The replacement
starts its workers with dispatch disabled. During a two-second startup
check, the original workers stay paused. A startup failure restores the
previous coordinator and its session records. After checking the workers,
session binding and roster, Mercury enables the new coordinator. The dashboard then restarts and shows the running version.
An agent that is working does not need to finish its task for this switch.

If the coordinator crashes after takeover, the live pane warns that
automatic handoffs have stopped. Save your work and reopen the project.

If a session lacks reload support, the protocol changes, or the workers
cannot pause safely, the installed version remains available to new sessions.
Reopen this project after normal shutdown to use it. Older versions such
as v6.5 need one normal session restart to gain reload support. Raw pane
display mode also requires a restart. Plain `mercury update` requests a compatible live reload. Terminal `mercury update --activate-now`
keeps sessions open and does not request a dashboard reload.

The control checks the advertised commit and release again. Stale or changed
offers require a refresh. A separate pending release requires a terminal
decision. Failed updates leave details in the installation's update-run
directory. Source builds and inactive versions do not offer this action.

The collector reads its physical application marker and that marker's install-root update.conf,
independently of the current symlink target, inherited MERCURY_* overrides and selected project repo.
Legacy markers use their physical versions directory as the root. A source-role installation without
a consumer channel may use the recorded distribution checkout's origin. An uninstalled dev tree does
not claim a release status. Unsafe/missing/invalid files and channels fail to unknown.

A three-second, noninteractive Git ls-remote probe reads the configured branch/tag and version tags.
A pinned version tag selects its release. For an untagged head, the collector recognizes the
installed commit or reads PROVENANCE.txt at that commit from local Git or public GitHub via curl.
Conflicting tags and unrecognized metadata yield unknown.
Unrelated higher tags do not win. Date-based releases precede the decimal series, decimal components
compare numerically, and an older channel never recommends a downgrade. This is advertised version
status; normal update artifact/inventory verification still applies when the Operator runs the updater.
Observation alone performs no Git fetch, cache write, project change or installation.
Collector memory caches the result for 300 seconds, invalidated when marker/config content changes.
Network errors replace the result with unknown. Rendering and navigation stay independent of probes.

Panel-state tests use private local Git repositories (annotated and lightweight tags), channel changes,
version rollover, legacy dates, offline/slow probes, unsafe metadata, changed current pointers, source
origins and cached polling. Panel-design tests cover footer status, compact widths, stale/expired or
wrong-version observations and preserved exit controls. Neither test uses the production channel.

Single-agent assignment — codex, 2026-09-23, protocol_version: 1:
Team state stores work_mode (dual/single), active_agent and mode_revision alongside saved permanent
lead/reviewer roles. Missing fields in legacy records default to dual/unassigned/0 without writes;
invalid fields fail closed. Mode changes use the existing atomic lock/revision/history transaction.
Single defaults to the lead or Claude if unassigned. Explicit agent choices are allowed; unresolved
competition refuses mode changes. Roles and competition evidence survive every mode switch.
The agent row offers single choices (lead first) and Dual agents using its existing Left/Right/y
control; cancel, invalid record, stale revision and hidden-row protections apply to mode changes too.
The collector shows SOLO/STAND BY, NOT REQUIRED review and paused automatic handoff in solo.
Ordinary automated delivery is suppressed for both agents, including already queued work; current
assignment notices still reach both with safe-input gating. New team notices replace older queued
team notices and take priority. Delivery checks revision again before terminal submission. A notice
never invokes Codex goal resume. The plan walker parks in solo and on unverifiable team status.
The current single agent owns document updates/shutdown saves even when it is the saved reviewer;
mode/role revision changes invalidate old receipts/checkpoints. Returning dual restores saved roles.
STARTUP/PROTOCOL document the review waiver, safe stand-down, preserved locks/shards and current-state
revalidation; the application never interrupts a busy turn merely to change mode. The team-wake
fixture pins its runtime directory as well as HOME/COLLAB to prevent inherited live-state writes.

Terminal input recovery — codex, 2026-09-23, protocol_version: 1:
Shutdown progress and cancellation fit a four-line operation pane. Background wakes
and goal-resume input defer while a pane is in a tmux mode; they must not interpret generated text
as copy-mode commands. Explicit save/exit delivery cancels only copy mode, rechecks normal input,
and then applies the existing busy/draft/dialog guards. Confirmed exit also exits a copy view before
probing and sending any agent Esc. Ordinary scrolling/selection remains available. A tmux command
prompt already opened by the user is dismissed with Escape by the user; Mercury does not send
client-wide keys. Shutdown tests use real private tmux modes, compact panes and actual save receipts.


<!-- 2026-09-24 — protocol_version: 1 -->
## Returning-project lifecycle and acknowledged delivery
Returning registered launches export `MERCURY_WORKFLOW=1` to both agents and the coordinator, and
call coordinator-owned `mercury workflow boot` with the fresh launch ID. First contact/import keep
`MERCURY_WORKFLOW=0`; their explicit initial instructions retain the established path. Binding scrub
includes this flag. `bin/mercury-workflow` resolves a supported v2 project and gated team status;
`packaging/workflow.pl` publishes private atomic, locked `state/workflow.json`. Status is read-only;
malformed or linked state refuses. Boot in the same launch is idempotent; a new launch clears readiness,
question/continuation claims and receipts, preserving task scope and its recorded resume policy.

Canonical coordination derivations live in `packaging/team-model.pl` and
`packaging/workflow-model.pl`. The team normalizer validates a private copy, retaining legacy
defaults, roster membership rules, competition evidence and assignment epochs. Its public status
contains only the existing fields and submitted/scored participant IDs, never blind paper or ballot
contents. Workflow decisions consume validated workflow state, the canonical team projection,
roster, launch, exact observed HANDOFF bytes (or a captured read error), observed mtime and explicit
wall time. Parsing remains lazy: a path that does not require HANDOFF keeps its previous behavior.
`gate`, `received` and the diagnostic `blocker` retain their distinct contracts.

The CLIs retain file reads, initialization, locks, binding checks, mutations and publication. They
rebuild decision context after changes, including HANDOFF projection synchronization. Unlocked
status remains diagnostic. Model results grant no input, readiness, lock ownership or durable
receipt. Team locking excludes command-mediated workflow writers; direct HANDOFF edits can still
occur outside that lock. A future input checker must independently read and recheck actual current
request bytes at its boundary. No worker, provider input or swap constructor is enabled by this
extraction. `tests/mercury-coordination-view.test.sh` covers model/CLI decisions, explicit clock
boundaries and post-mutation freshness; an optional caller-supplied source freeze enables command
and live-gate differential checks.

Readiness is tied to operational roles/mode, not every competition submission revision. Both agents
must be ready in dual mode, only the active agent in single mode. One named agent atomically claims
`ask`; a stale/repeated claim exits 3. A saved authorized in-progress task instead gets an owner-only
`continue` claim. The lead/active agent records the actual request through `start TASK --operator-request
TEXT [--resume-policy ask|automatic]`. Automatic resumption is explicit and scope-bound; paused,
complete and matching done/blocked checkpoints never restart automatically. `gate [TASK]` controls
handoff delivery and plan walking. Role changes require refreshed readiness without discarding the task.

The recipient acknowledges SHA256 of the exact current HANDOFF bytes through `ack REQUEST_ID`
before editing the baton. It must target that agent, have an actionable status and match the granted
task/plan ID. `received AGENT` is checked by delivery and reconciliation; task mentions in logs are
not receipts. Quiet reconciler polling survives missed events and retries at existing bounded backoff.
Queued copies are checked again before delivery. Queues include launch ID; legacy queues remain
parked. Workflow notices supersede queued notices and retry at most once per 45 seconds until claimed.
Observer/peer/presence/default transports never enter agent prompts, including compatibility launches;
NBSP-only prompt text is empty even on the compatibility path. The launcher no longer defaults peer
log auto-input on. Explicit shutdown, document saving and role/mode notices retain their own gates.
Historical current-task presence summaries are not lifecycle authorization; workflow status is authority.

`tests/mercury-workflow.test.sh` checks the state machine and actual coordinator functions, then runs
private-tmux returning-project startup with inert agents, safe busy-pane delivery, missing receipts,
retries and quiet completion. It is a mandatory package setup gate. No model or live home is used.

<!-- 2026-10-14 — protocol_version: 1 -->
### Handoff and assignment hardening
`team status` exposes `assignment_revision`, an operational epoch persisted with role/mode changes;
older records derive the initial epoch from their retained history.
A switch A→B→A invalidates old readiness/receipts; reaffirmed roles and competition submissions do not.
`ready --expect-assignment ID` refuses stale role notices. Both agents may acknowledge orientation or
stand-down, while only the required active set authorizes work. `oriented AGENT` checks that exact epoch.
Team notices observed in the current launch retry every 30 seconds until acknowledged, coalescing one
queued assignment; initial bootstrap does not gain a role wake loop. Enqueue failure propagates, so it
cannot falsely advance last-notified state. Known Claude update/context footers below the input separator
are idle chrome. Unknown dialogs and real drafts still block input. Queue diagnostics count the actual file.

`workflow review --expect-request ID --artifact FILE`, `return ... --outcome accepted|needs-revision`,
`transfer --expect-request ID --to AGENT --checkpoint FILE`, `progress --expect-request ID --checkpoint FILE`
and `accept --expect-request ID --artifact FILE` use one task authorization and exact current request.
Artifacts must be nonempty regular files within COLLAB without linked components. Only the existing
owner can transition; review returns require the recipient's current receipt. A passing review schedules
an actionable result to its original owner. Acceptance records disposition and completes the task;
revision results require another review. Selected single-agent completion is explicitly labelled.
Transfer preserves checkpoints and refuses outstanding owned edit claims. It never silently takes over
another agent's task or transfers an independent review to its implementer in dual mode.

Managed transitions hold the team shared lock then workflow exclusive lock, bounded to three seconds.
The team snapshot is refreshed while locked. workflow.json records the new delivery and a pending
HANDOFF projection before publishing HANDOFF atomically. `sync` finishes an interrupted publication
only when the physical HANDOFF matches its recorded before/after hash; observed conflicts remain intact.
The pending state blocks delivery. Repeating the same successful transition is idempotent. Legacy and
plan handoffs remain supported; an active plan owns its own transition path. Cooperating managed writers
serialize through this lock; hand-editing a managed request concurrently is unsupported.

Status includes `assignment_id`, `delivery`, `blocker` and fresh launch-bound `transport_blocks`,
shared with doctor and the panel. Input diagnostics use the actual readiness parser and never include
Operator draft text. They expire after 15 seconds or when the matching queue empties. Receipt,
checkpoint progress, result return and acceptance are separate states. Missing progress is visible after
120 seconds acknowledged or 1800 seconds working. Stalled-task status is shown in the panel and records;
it never generates a recovery prompt. A status timer does not authorize more model work.
An unchanged checkpoint does not reset progress. Legacy in-progress handoffs without a receipt
remain observable and can adopt the checkpoint command. Progress or another legitimate state change updates that status; pause/completion remove work
authority. No claim is made that a failed model will complete work; its task remains visibly stalled.
`MERCURY_ASSIGNMENT_RETRY_SECONDS` configures explicit assignment retries. The former
`MERCURY_WORKFLOW_RECOVERY_RETRY_SECONDS` setting no longer generates prompts.
The workflow gate includes failure-seeking command tests and private-terminal tests of real idle footers,
missed assignment acknowledgements, review return through role changes, and quiet completion.

## Claude feedback dialogs and wake submission

Mercury launches Claude with `CLAUDE_CODE_SEND_FEEDBACK=0` and
`CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY=1`, both in its process environment and in the native
session settings overlay. This disables optional drafted bug reports and quality surveys in
Mercury sessions. It does not disable manual `/feedback`, change global Claude configuration,
or apply these overrides to Codex. Existing unrelated settings remain intact. Native managed
settings keep their precedence; a failed settings merge retains the existing launch behavior
and environment fallback. Already-running agents need a new launch to receive these settings.

The exact `1 to review · 2 to send · 0 to dismiss` footer is reported as
`claude-feedback-draft`. For a current authorized handoff, ownership/continuation request or explicit
role change, Mercury can dismiss this exact optional menu with `0` (never Enter, review or send).
The bug-report title and controls must be below the current input separator, with otherwise recognized
chrome, and the input must be empty or match the tracked Mercury wake. History quotes, human drafts
and unknown dialogs remain untouched. The screen is checked twice and dismissal is rate limited. Ordinary compact Claude
wakes (handoffs, role notices and workflow prompts) are checked after typing and after Enter. Only the exact wake just typed into that pane,
with recognized idle chrome and no modal, permits Enter or up to two additional Enter attempts.
Terminal and application line wraps are reconstructed through the input separator for comparison;
altered input, extra lines of text and other wake drafts are preserved. The separately bounded
shutdown/document-save transport keeps its existing submission behavior. Before each Enter, task/role authorization and shutdown state are rechecked.
An unsuccessful submission stays pending. Mercury records its own wake before typing in a private
launch-and-pane-bound record. The queue worker, or the next authorized delivery, can remove that exact
unsent wake with end-of-line/clear-line keys, then verify the input is empty. It never submits a stale
wake. The producer and cleanup share an input mutex. A user edit retires the cleanup authority;
an untracked, different-launch/pane or linked record cannot authorize clearing. No text is erased based
only on a "Mercury wake" prefix, and older untracked drafts need manual handling. Human input and unknown
dialogs still block delivery. A wake leaving the input box is not a review receipt: workflow
acknowledgement remains the evidence that the receiving agent accepted the current handoff.
Only real task/review/result handoffs and explicit lifecycle controls can create prompt input.
Routine peer logs, presence events and stalled-progress nudges stay in records/status, even when old
`MERCURY_*_AUTO_INPUT` flags request them. Startup asks the lead once through its receipt-controlled
notice; granted automatic continuation remains supported. Handoff delivery rechecks recipient,
actionable status, current fingerprint and receipt before submission. Cleanup runs without an agent
turn and does not revive an obsolete request. These checks use terminal observations, not an atomic
agent input API; unknown layouts are deferred.

## Human-only credit at launch

Every launch prompt carries the human-only credit policy after mode/registration context, including
returning projects, recorded native Claude resumes and trusted custom launchers. The policy overrides
old agent-signature guidance without rewriting collaboration-local documents. Private routing/audit
identifiers, task grants, review receipts and restart policy remain operational and unchanged.

Generic native launches also compose the rule after the Operator's existing Claude append prompt and
Codex developer instructions. `MERCURY_IDENTITY_FLAGS=0` removes project identity text only; it keeps
credit instructions. Codex resolution remains bounded and preserves configured instructions on failure;
the launch continues with credit guidance in the startup prompt. No undocumented Codex toggle is used.
Trusted custom wrappers keep their CLI contract and receive policy through the startup prompt.

Claude gets `attribution.commit=""`, `attribution.pr=""`, and `attribution.sessionUrl=false` in an
additional session settings argument. Existing user/project settings keep their native merge behavior.
An explicit `--settings` JSON object or file is merged at the attribution keys and the session feedback
controls below into a private
mode-0600 `COLLAB/state/credit-settings.<launch-id>.*` file. This keeps settings-file contents out of the
pane command. Original files are never modified; generated copies stay in local collaboration state.
If composition fails, Mercury keeps the original settings and the credit instructions and continues.
Native managed settings retain their own precedence; this is guidance and native attribution control,
not a content filter or a Git/publication enforcement boundary.

No new identity, approval, pause or publication requirement is introduced. This does not authorize new
work, bypass existing workflow gates, rewrite Git history or change the running installed snapshot.
Regression coverage is in `tests/mercury-identity.test.sh` and is included in package smoke checks.
Historical initializer fixtures preserve their original bytes as test inputs; maintained source and
documents no longer carry agent author signatures.

## Project export and import (offline core)

<!-- 2026-09-27 — protocol_version: 1 -->
`mercury project export <id> -o FILE|-` and `mercury project import FILE|- [--id] [--repo] [--dry-run]`
are implemented by `bin/mercury-transfer` and `packaging/transfer.pl` (Bash and Perl only; no new
dependency; `bin/mercury-init` copies the helper into new homes). The archive is a POSIX tar:
`mercury-export/header.json` first (kind `mercury-project-export`, format 1, validated field types, no
control characters), `repo/` and `collab/`, then `mercury-export/manifest.json` last with the type, mode,
size and SHA-256 of the bytes actually written.

Export reads the source without locks or pauses and refuses the self record, provisional records and an
existing output. It writes a private file beside the output and publishes it create-only (hard link, or an
exclusive-create copy where links are unsupported). A file appearing at the output meanwhile is kept and
the export fails; cleanup removes only the private file. That private file is identified by device and inode
and never captured, even when the output is saved inside the project. Selection follows Git's ignore rules relative to
the project folder, also when the folder is inside a larger repository; tracked files always travel. A
folder in Git with no usable `git` stops the export. Non-Git folders skip `.env`, `.venv`, `venv`,
`node_modules` and `__pycache__`. Fifos, sockets and devices are skipped, and special permission bits are
dropped. Files that change while being read are archived as read (bounded zero padding if they shrink),
listed as changed during the copy, and reported. This is a best-effort copy of an active project, not an
application snapshot. Git history outside the folder (enclosing repository, linked worktree, external
gitdir, object alternates) is not copied, and both commands say so.

Import accepts only that structure: no absolute, `..`, duplicate, hard-link, device or unknown-root
members, and every parent must be an archived directory. Links are created last and never traversed, and
the manifest must match exactly. Independently of the producer, the receiver installs no links inside
Mercury history, and from `state/` and `locks/` only `state/team.json` and `state/registration.json`
(JSON objects). Everything else there is verified, discarded and reported, so a copied task
authorization, plan pointer, inbox or lock never arrives, and a copied HANDOFF cannot run until it is
authorized locally.

The repository destination is resolved physically, and `.`/`..` components are refused. It must lie
outside the Mercury home. Extraction happens in `<home>/.import-*` without the home lock. Publication
takes the home lock and checks that the record tree is writable. It then places the repository and then
the record with the kernel's no-replace rename (`renameat2` RENAME_NOREPLACE on Linux, `renameatx_np`
RENAME_EXCL on macOS). This fails if anything, even an empty directory, holds the name, so no reservation
directory exists to be replaced or cleaned up. Across filesystems the repository is copied into a hidden
sibling and published the same way. Filesystems or platforms without a no-replace rename refuse rather
than overwrite. If the record cannot be registered, the placed repository is kept and reported as
`IMPORT_RETAINED`, never deleted. An arrival at either destination is kept, and nothing is merged. The record is rewritten to `state: ready`, `created_by: import`, the new repository
locator and id, with an imported-project note that asks the lead before any work resumes.

Regression coverage: `tests/mercury-transfer.test.sh` covers two disposable homes, real Git state,
hostile archives, receiver policy, and filesystem arrivals injected through a PATH perl wrapper. Run it
also with `MERCURY_TEST_OLDBASH`.

### Import over SSH (P2)

<!-- 2026-09-28 — protocol_version: 1 -->
`mercury project list [--json]` lists valid, non-provisional projects with a present repository: id, name,
repository folder name, the size an export would copy in KiB (repository minus the same exclusions as
export, plus Mercury history minus runtime; `null`/unknown when something to be copied cannot be read or Git
cannot be queried, which never blocks the list) and whether a session is open. Pickers label it "MB to copy". An unreadable record tree is an error with its cause. The JSON adds `format` (1), host, user
and `instance`, a SHA-256 of this computer's node name and Mercury home. `mercury project import --from
[user@]host[:port] [--project ID] [--id] [--repo] [--dry-run] [--yes]` starts one ssh ControlMaster
(`ssh -f -N`, private `$TMPDIR/mercury-ssh.*` socket, closed and removed on exit), so the listing and the
streamed export share one authentication. ssh's own host-key and password prompts are unchanged.
Remote commands run with `ssh -n` and every authentication method disabled, so they work only through the
established connection. If it has gone away they fail (the connection was lost; nothing installed)
instead of logging in again. They locate `mercury` on PATH or at `~/.local/bin/mercury`. The source
must match `[A-Za-z0-9._@:-]`.

Failures are reported specifically and install nothing: connection or authentication (255), Mercury not
found (127), a Mercury without `project list` (update required, recognised by its usage message), a listing that
fails for another reason (its own message is shown; no update advice), a different transfer format, text printed
by login scripts before the listing, an unknown project id, a matching `instance` (this computer's own
Mercury), and a stream that ends early (the importer refuses the incomplete archive). The export streams
into the local importer as a separate process, so its staging, receiver policy, confirmation and
create-only publication are exactly those of file import. Without `--yes` the importer asks on `/dev/tty`
after showing the plan and every item not transferred or not installed. `--dry-run` shows the plan only.
Every question first discards typed-ahead input (tcflush). Without a terminal, `--project` and `--yes`
are required. A publication failure ends with the child's own outcome: `IMPORT_RETAINED` is no longer
followed by a contradictory "nothing was installed" (N4). Regression coverage: `tests/mercury-transfer-ssh.test.sh`
runs a real private sshd on loopback with per-key pinned HOME/PATH, a PTY with a controlling terminal,
and SSH authentication counts from the server log. Password authentication and macOS are exercised in
the P4 two-computer trial.

### Discovery through Tailscale or the local network (P3)

<!-- 2026-09-28 — protocol_version: 1 -->
Each coordinator (`mercury-live run`) supervises one discovery responder. The loop is registered with
the predicate `MERCURY_DISCOVERY` not `off` and runs `mercury-transfer __respond <coordinator pid>`.
A lock on `<home>/.discovery.lock` keeps it to one responder per Mercury home; a waiting responder takes
over when the holder's session ends. The responder exits when its coordinator does, and retries rather
than exits if the UDP port is busy. It listens on UDP `MERCURY_DISCOVERY_PORT` (default 49733) and answers
only a query of 512–1024 bytes that starts `MERCURY-DISCOVER 1 <nonce>` (8–64 alphanumerics). Answers are
at most 20 per second and smaller than the query: JSON with `mercury: here`, `v` 1, the nonce, `instance`,
user, host label and `ssh_port` (`MERCURY_DISCOVERY_SSH_PORT`, default 22). They never include project
names.

`mercury project discover [--json] [--network auto|tailscale|lan]` defaults to
`MERCURY_DISCOVERY_NETWORK` or `auto`. Auto prefers the `tailscale` executable on PATH. The read-only
`tailscale status --json` supplies online peers (idle online peers remain eligible); valid non-self
IPv4 addresses are de-duplicated and receive the existing Mercury query. The status must report
`BackendState: Running` and a supported peer map. An installed but unavailable, failing or malformed
Tailscale status causes an actionable error, not a LAN fallback. Each status/interface command has
a five-second deadline and a four-MiB output ceiling; an abandoned command and its children are killed
and reaped. IPv6-only peers are not discoverable by this IPv4 responder and produce a warning.

Without Tailscale, or with explicit `--network lan`, broadcast addresses come from UP/BROADCAST,
non-loopback `ifconfig` interface blocks (macOS, current and legacy Linux formats). If that yields no
addresses, `ip -4 -o addr show up` is the fallback. Missing usable interfaces produce an explicit error.
`--network tailscale` requires Tailscale. `MERCURY_DISCOVERY_ADDRS` remains an explicit comma-separated
IPv4:port override, reported as network `custom`; it bypasses automatic peer/interface lookup.

The query repeats every 0.5 s during the first 1.5 s and listens for `MERCURY_DISCOVERY_SECONDS`
(default 2.5). Solicited replies avoid beacon timing gaps. The querier requires a well-typed reply with
its nonce, takes the address from the received packet, drops its own instance and de-duplicates. In
Tailscale mode, only queried peer IPs may answer; this check precedes instance de-duplication.
JSON output includes `network` (`tailscale`, `lan` or `custom`) alongside `computers`.

`mercury project import [--network auto|tailscale|lan]` without a source requires a terminal. It labels
the selected network, shows responding Mercuries (not all Tailscale devices), offers manual `user@host`
entry, and continues exactly as `--from user@ip:port`. `--from` and archive imports do not depend on
Tailscale status. Network selection controls outgoing discovery; the responder still listens on IPv4
interfaces permitted by the host firewall. SSH authentication/host-key checks and confirmation remain
unchanged. No network policy is modified. Tailscale routing does not bypass tailnet access rules.

Regression coverage in `tests/mercury-transfer-ssh.test.sh` uses per-test ports and loopback addresses,
controlled CLI/status/interface fixtures, and real SSH. It covers preference, no silent fallback,
command limits, peer filtering, explicit LAN, ifconfig/ip parsing and the complete picker/import path.
Actual network/platform validation remains part of P4; Bash 3.2 on Linux is not macOS evidence.

N5: a publication that keeps a repository exits 4. Remote import never overrides that outcome with a
connection-loss message, even when the remote side also ends with status 255.

### Launcher Import and menu-time discovery (P3 integration)

<!-- 2026-09-28 — protocol_version: 1 -->
While the interactive launcher menu is open (arrow picker or terminal prompt, not `--dry-run` and not a
scripted selector), `bin/mercury` runs `mercury-transfer __respond <launcher pid>` for the selected home.
It uses the same opt-out and the same `<home>/.discovery.lock` as coordinator responders, so a session's
responder stays silent until the menu responder is stopped. The launcher stops it as soon as the menu
returns, before any project launch, registration or dossier import. If the launcher exits, the
responder's parent check ends it within a second. An interactive choice of `1` asks
`1. From another Mercury computer` / `2. From a Claude session dossier`. Choice 1 runs
`mercury-transfer import` (Tailscale/LAN discovery picker, SSH, preview, confirmation) with no
agent-program prerequisite, then waits for Enter and redraws the menu with a notice. The notice is
imported (exit 0), a kept repository copy (exit 4) or nothing installed (anything else). Choice 2
continues to the existing dossier import (`MERCURY_IMPORT_MODE=1`). Enter returns to the menu.
`--select 1` and `MERCURY_PROJECT_SELECT=1` remain the dossier route. Regression coverage in
`tests/mercury-transfer-ssh.test.sh` drives the real launcher in a PTY without `claude`/`codex` on PATH.
It checks import, cancellation and return, the menu responder, same-home silence and takeover, opt-out,
the dossier route, and responder release while a launch keeps running.

### Password login when no key is accepted (P4)

<!-- 2026-09-28 — protocol_version: 1 -->
The shared connection first logs in with keys and other non-interactive methods only
(`PasswordAuthentication=no`, `KbdInteractiveAuthentication=no`, `NumberOfPasswordPrompts=0`,
`LogLevel=ERROR` so a `LogLevel QUIET` user configuration cannot hide the refusal the fallback relies on). ssh's own
host-key question is unchanged. If that fails with `Permission denied` and a terminal is present,
Mercury says the key login did not complete (no key was accepted, or a password is also required) and
asks `Username on <host> [<default>]:`. The default is the
`user@` part, or the discovered account, or the local account; names must match `[A-Za-z0-9._-]`. ssh
then asks that account's password once. The retry still offers keys (`BatchMode=no`,
publickey then keyboard-interactive/password, `NumberOfPasswordPrompts=1`), so servers requiring both a
key and a password (`AuthenticationMethods publickey,password`) reach the password prompt. The first,
key-only attempt counts as one failed login toward OpenSSH 9.8+ per-source penalties: 5 s, well below the
default 15 s refusal minimum. The same single login serves the listing and the copy. Mercury never reads
the password. Without a terminal the import stops with "could not log in with a key", before any password
prompt. Other connection failures show ssh's message as before. Coverage in
`tests/mercury-transfer-ssh.test.sh` checks key-first behaviour (no early password prompt), the username
default and override, a single rejected password prompt installing nothing, a key+password server
reaching the prompt after `Partial publickey`, no prompts when a key works, and the no-terminal refusal.
The fixture sshd disables per-source penalties because the suite fails many logins on purpose. The fixture's sshd cannot verify passwords, so a successful password login is
part of the P4 real-machine trial.

### LAN subnet sweep (P4)

<!-- 2026-09-28 — protocol_version: 1 -->
The real LAN trial (Spider → tradingpi) showed that the source answered a broadcast query, but the importing
computer's default-deny firewall dropped the reply (`[UFW BLOCK] … SPT=49733`). A reply to a query sent to a
broadcast address matches no connection-tracking entry. In LAN mode discovery therefore keeps the broadcast
query and also queries each address of every active broadcast-capable interface's subnet directly. The
address and netmask come from `ifconfig` (macOS hex, current and legacy Linux forms) or `ip -4 -o addr` CIDR.
Only contiguous netmasks from /22 to /30 are swept; the host span is checked before any address is
enumerated (at most 1022 addresses). Malformed or larger masks are only broadcast. No address of any
local interface is queried, including overlapping interfaces. The sweep is sent twice (at 0 s and 1 s); broadcast and Tailscale
targets keep their four sends. Unicast replies match the outgoing query, so the importing computer needs no
firewall change. The source computer must still accept UDP 49733 and SSH from the LAN. `discover --json`
reports the addresses it `queried`. Coverage observes actual datagrams on distinct loopback addresses
(the swept peer answers only its second query; two sweep and four broadcast sends; none to the own or
network address), plus malformed-mask and overlapping-interface cases.

### Interactive import engine (private; menu-design stage A)

<!-- 2026-09-29 — protocol_version: 1 -->
`mercury-transfer __worker` is private to Mercury's import screens. It reads one UTF-8 JSON request per line and
writes one JSON response per line. A failed request answers `status:error` with `message` (Mercury's reason) and
`detail`: the request's own diagnostics, such as ssh's changed-host-key warning or `Connection refused`, bounded
to 2000 bytes. Callers render it as untrusted text. The terminal is reached only by ssh; passwords never pass
through the worker. It owns exactly one SSH ControlMaster and one verified stage in a private session directory.
Requests and request completions form one event stream, so `cancel`, input end-of-file (the caller disappeared)
or TERM/INT/HUP is acted on while a copy or listing is still running: the connection is closed, which ends it
even when the source is stalled but connected, the request is awaited, and stage, session and connection are
removed. The request's own processes are ended even before any connection exists (for example an ssh still
waiting for the server's banner): TERM to its process tree, then KILL after 3 s, then reaped. A running
`install` is never interrupted: it completes, and its real outcome is still reported, also when the worker
itself is signalled.
- `connect {target[,user]}`: ends any previous transfer (stage and approval) first. Key-first login;
  `need_username {host, default}` when no key completes. With `user`, ssh asks the password or passphrase on the
  terminal. Returns `connected`. It runs in the foreground so Ctrl+C at an ssh prompt reaches ssh.
- `list`: `{projects:[{id,name,kb,active}]}` over the same connection.
- `fetch {project}`: one export over the same connection, verified into the stage (never published), then the
  default `review`.
- `review {id?,repo?}`: revokes the previous approval first, then re-plans the destination against the same
  stage. Destinations containing control characters are refused. The record is rewritten from a pristine staged
  copy, so repeated reviews never add provenance twice; a failed preparation restores the pristine record and
  grants no approval. The response is structured: name, source,
  id, repo, collab, files, bytes, excluded, dropped, absolute_links, changed, git_external, active, and `error` for
  an unusable destination.
- `install {id,repo}`: publishes only the exact last successful review, under the home lock with no-replace
  placement. Outcome `installed`, `retained` (repository kept, path given) or `failed`.
Refactored shared steps (`extract_stage`, `stage_checks`, `plan_destination`, `prepare_record`, `publish_staged`,
`key_login`, `password_login`, `parse_target`, `remote_listing`) back both the worker and the unchanged scripted CLI.
`mercury-transfer __discover-stream [network]` emits each validated computer as one JSON line as it answers, then
`{"done":1,"network","found","queried"}`. It shares the discovery loop and bounds with the unchanged public
`discover --json`. Coverage in `tests/mercury-transfer-ssh.test.sh`:
- one authentication and one export per session;
- two reviews, then a source change, then install of the reviewed bytes with one provenance note;
- refusal of an unreviewed destination;
- an arrival kept on collision;
- the retained outcome;
- EOF cleanup;
- the username request;
- early/late streamed answers;
- revision R1–R4: a failed review or preparation revokes the earlier approval; a successful or unfinished
  switch to another computer does not install the old review; cancel, EOF and TERM during a copy stalled on a
  healthy connection end promptly with nothing left before the source continues; a cancel during publication
  reports `installed`; a changed host key and a refused connection carry ssh's reason.

### Interactive import screens (menu-design stage B)

<!-- 2026-09-29 — protocol_version: 1 -->
Menu `1. Import a project`, and `mercury project import [--network auto|tailscale|lan]` with nothing else
on a terminal, open `bin/mercury-import-ui` (Perl); an explicit `--network` wins over
`MERCURY_DISCOVERY_NETWORK`. It follows the launcher's design: the wordmark header, a muted screen title,
`›` rows with arrows, typed numbers and Home/End, `[value]` fields, `[ BUTTONS ]`, a muted footer and Esc
for one step back. The shared drawing and raw-terminal primitives are in `packaging/menu-screen.pl`. The
launcher menu and the registration form keep their own loops. Giving `--project`, `--id`, `--repo`,
`--dry-run` or `--yes` without `--from` is refused; the scripted CLI is unchanged.
Screens: source (another computer or a Claude dossier), then the computer, then the project, then copying,
then review:
- **Source:** `1`/`2` or arrows; other digits say "Choose 1 or 2.".
- **Computer:** a live list that appends rows as computers answer. Numbers never renumber, and a typed number
  binds to a shown row. The selection is an identity (a computer's instance/address/port, or the manual
  action), so arrivals never change it; with nothing found at entry the manual action is selected. R
  searches again, L switches to the local network, and m opens an address dialog. The scan stops when a
  computer or address is chosen.
- **Lists** scroll to keep the focused row visible (also after a resize); Home/End jump.
- **Sign-in:** before each sign-in the screens are left, so ssh asks any host-key question, passphrase or
  password itself on the normal terminal. A `need_username` reply opens a username dialog. A failure keeps
  ssh's own reason readable, then waits for Enter.
- **Copying:** shows the elapsed time. Esc cancels, and nothing is installed.
- **Replacing (screens only; the scripted CLI never replaces):** importing a project whose id is already
  installed proposes replacing it. The destination defaults to that project's own repository folder.
  - **Warning:** shown in orange with a `[ REPLACE ]` button (the Operator's choice: button, no typed
    confirmation). It says that REPLACE permanently deletes the project's Mercury history and, when the copy
    goes into its folder, that repository folder too. CHANGE NAME / FOLDER can install a separate copy
    instead; a different folder keeps the old one.
  - **Refused at review, with the reason:** while the project has an open session (tmux, bound pane or live
    coordinator). Also when the folder is `/`, the home folder, the Mercury home or contains them, when
    another project uses it, or when any other project's record or repository path cannot be read or
    resolved (fail closed).
  - **Approval binding:** the approval covers the record's fingerprint, the history folder's identity, and
    the old repository folder's path and identity (device/inode).
  - **Locking:** installing runs one transaction (`mercury-transfer __replace`) under the home lock. It also
    holds the project's runtime `state/live/launch.lock` (non-blocking, as the guarded delete does), so
    registration, repository changes and launches (including one already admitted by the runtime lock) wait
    or are refused. It re-plans and re-checks everything; any difference refuses with "nothing was changed".
  - **Moves:** every move is `transfer.pl move`: a create-only rename (never onto an occupied path), then a
    check that the moved object is the reviewed one. A swapped history, folder, link or parent is moved back
    untouched. The copy is then published create-only, and only then are the held copies deleted.
  - **Failure outcomes:** the old repository and history are restored as a pair. If the record could not be
    registered, the incoming repository is first moved aside and its location reported. History is
    registered again only once its own repository is back. Anything that cannot be put back exactly is
    reported where it is kept. Messages never say "restored" or "nothing was changed" unless that is true.
    Notes and locations reach the menu notice. It wraps over the footer as far as the terminal allows while
    keeping the focused row visible. A notice too long for the screen shows what fits, then "… M shows the
    full message". **M** opens the whole message in a scrollable view (↑/↓, Page Up/Down, Home/End; Esc or
    Enter returns). Under 7 rows the notice is shown on its own line if it fits, otherwise "M shows the
    message".
  - **Deletion never leaves the project:** as with the guarded project delete, the history and the old
    repository folder are deleted only if nothing is mounted at or below them (Linux `mountinfo`; a
    same-filesystem bind mount has no device boundary), no filesystem boundary is crossed, and every folder
    is writable. This is checked at REVIEW (a review error), again inside the transaction after the moves (a
    failure puts everything back), and by the final deletion itself (`transfer.pl safe-remove`, which never
    follows links or crosses into a mount). A mount that appears after the checks is never deleted through,
    and what remains is reported.
- **Installing:** cannot be cancelled. A signal is noted and the real outcome reported. A lost engine is
  reported as an unknown outcome to check, never as "nothing was installed".
- **Review:** shows project, source, repository, history, what stays behind and notes. It opens focused on
  `[ CANCEL ]`. `[ INSTALL ]` needs deliberate focus plus a fresh Enter, and is disabled when the essentials do
  not fit or the destination is unusable. `[ CHANGE NAME / FOLDER ]` re-reviews in place.
Input safety: typed-ahead keys are discarded before every step and prompt, and whenever the terminal changes
owner. The key parser is incremental: escape sequences, UTF-8 characters and bracketed pastes split across
reads are reassembled. Paste content (bounded to 64 KiB) is never an action. A paste without a terminator is
abandoned after 5 s of silence. On every exit the terminal is fully restored.
The outcome goes to a `--result` JSON file: `installed` 0, `retained` 4, `failed` 2, `cancelled`/`back` 3,
`dossier` 5. It is also printed on the normal screen. The launcher returns to its menu focused on the new
project with the notice "Imported NAME from SOURCE. Enter opens it." It never launches it automatically.
Coverage in `tests/mercury-transfer-ssh.test.sh`, in a real PTY against the private sshd:
- keys typed during a copy, held Enter and pasted arrows/Enter never install;
- a terminal too small cannot install;
- a first-contact host-key question, a changed host key and key-plus-password sign-in happen on the normal
  screen, and the terminal is restored after each;
- Ctrl+C at ssh's password prompt, and Esc during a stalled copy, cancel promptly with nothing left;
- a listing failure shows its reason;
- a kept repository prints its path;
- keys queued while installing never open the project from the menu;
- revision U1–U6/R3a:
  - a paste split at every byte never acts; split arrows and UTF-8 arrive whole; an oversized
    unterminated paste is harmless;
  - a signal or a lost engine during publication reports the real or unknown outcome (CLI and launcher);
  - a sign-in stalled before the SSH banner is cancelled by cancel, EOF or TERM;
  - late arrivals keep the manual or numbered choice, and the scan stops on leaving;
  - source numbers work;
  - 18 projects at 80×24 scroll, also on resize;
  - `--network` wins over the environment.
- replacement: an installed id is offered as REPLACE with a warning; open sessions, shared, unreadable or
  unresolvable owners and home-containing folders are refused. A link, parent or same-path swap and a record
  change after REVIEW are refused with everything intact, also when swapped inside the transaction (history
  or folder). A registration during the transaction cannot land inside it, and a held launch lock refuses
  it. A failed record registration restores the old pair and keeps the incoming copy aside. An occupied
  original path is never nested into or reported as restored. A real bind mount inside the history (present
  at REVIEW, added after REVIEW, or added during publication) or a mounted repository folder never has its
  contents deleted.

### Audit store: record contract (phase 1a)

<!-- 2026-10-02 — protocol_version: 1 -->
The local audit store keeps a labeled record of everything Mercury and its agents receive, investigate,
run and output. Its policy is continuous capture with no storage limit and no time frame; it is local only
and never uploaded. Its record contract ships in `packaging/audit/`:
- `SCHEMA.md` defines the `maudit-v1` event envelope, identities, canonical form, hash chain and what
  verification proves;
- `registry.tsv` is the closed vocabulary of actors, kinds, labels, links, flags, coverage classes and
  source kinds;
- `sources.tsv` is the source inventory with each source's coverage class;
- `audit.pl` (core Perl) implements the canonical form, genesis, event and chain hashes, validation and
  day-file chain verification.

New homes receive these files from `mercury init`. Collection, the store and the `mercury audit` commands
arrive in later phases. Coverage in `tests/mercury-audit-contract.test.sh`:
- the vocabulary is well formed and matches `SCHEMA.md`;
- the canonical form, genesis and event identity are computed independently in Python and match;
- a golden day file validates and verifies;
- invalid records are rejected (unregistered vocabulary, wrong types, missing or extra keys, oversized or
  incomplete inline content, a mismatched event id, floats);
- tampering is detected (edit, reorder, deletion, a broken sequence, non-canonical lines, the wrong
  genesis).

### Audit store: the writer (phase 1b)

<!-- 2026-10-02 — protocol_version: 1 -->
`packaging/audit/store.pl` (core Perl) is the store's single writer: `init`, `commit`, `seal`, `verify`,
`status`. Its specification, with revisions r1–r4, is the phase-1b note of the audit-store task.
- **Layout:**
  - `inventory.json`;
  - `events/YYYY/MM/<segment>.ndjson` (open) or `.ndjson.gz` (sealed). A segment is a UTC ingestion day, or
    `<day>~N` after a clock rollback, so a sealed segment is never reopened;
  - `commits/YYYY/MM/<segment>.log`: completion records;
  - `ids/<aa>.idx`: the store-wide committed-id index, in fixed-width records; `progress.json` records how
    far it has caught up;
  - `sources/<aa>.idx`: a derived index of each source identity and its first completion record;
  - `raw/` and `blobs/`: content-addressed and gzip'd;
  - `cursors/`: a cache that names the completion record it reflects;
  - `recovered/`: bytes set aside, never discarded.
- **Commit:** one writer at a time (`flock`, bounded wait, taken before any metadata is read; `verify` and
  `status` hold it shared). Each capture commits raw evidence, then blobs,
  then event lines, then **a completion record** in the commit log, then the id index, then the cursor
  cache. Only the completion record makes a capture committed.
- **Recovery:** one validated recovery runs under the lock before every `commit` and `seal`.
  - Bytes after the last completion record are provably uncommitted: they are moved to `recovered/` and
    reported as a `health` event, and their capture is replayed whole.
  - A commit-log tail that is a complete, valid record missing only its newline is finished.
  - History shorter than its completion record, or uncommitted bytes the index already names, is damage, and
    commits are refused.
- **Completion records are validated before they are trusted:**
  - their exact event interval: ids, chain, sequence and terminal;
  - a source claim (identity, generation, range, digest) equal to that of the events they commit, or, for a
    replay that adds no event, named already-committed events (`known`);
  - raw evidence;
  - progress justified by the captured range and the identity's previous record.
- **Source progress:** an identity's progress is its latest completion record, however old. A lost or
  disagreeing cursor cache is rebuilt from that record, which is validated first. Generations are ordered
  by epoch: a stale retry of an earlier epoch never becomes current again, even from another inode, and a
  different file claiming the current epoch is refused. Every capture must carry at least one event; a
  repeated capture, even in the same invocation, names its already-committed events as evidence. The writer
  never acknowledges a completion record that fails the rules recovery applies.
- **Index:** a torn index fragment is trimmed, and every completion record beyond the progress marker is
  re-indexed. Dedup is store-wide, through the index.
- **Seal authority:** a sealed archive recorded in the inventory is never replaced or deleted; a conflicting
  leftover is kept in `recovered/` and reported as `unhealthy`.
- **I/O:** the store root is held open for the whole operation, and everything, the lock included, is
  resolved from it: no-follow opens, checked through the opened handle. A capture file is resolved against
  the caller's directory. Every file must be a regular file, owned by this account, mode 0600, with
  **one link**. Directories are 0700. An unsafe store is refused and never repaired.
- **Durability:** every file and directory sync is checked, and a failure stops before acknowledgement.
- **Decoding:** every JSON input is decoded exactly (`decode_exact`), and identities are hashed as UTF-8
  bytes.
- **`verify`** checks:
  - permissions and links;
  - inventory against disk;
  - line framing;
  - every line (canonical, contract, chain);
  - each completion record against its exact event interval and source progress;
  - `seq` across segments;
  - sealed counts and terminals;
  - raw evidence and blobs, including that each preview equals its blob's cut;
  - **event-id link targets anywhere in the store**;
  - **no duplicate event ids** (bucketed);
  - the id index against the events, and the source index against the completion records.

  This is self-consistency. A consistent rewrite of a whole capture still verifies, as documented and
  tested.

Coverage in `tests/mercury-audit-store.test.sh` (161 checks, with test hooks `MERCURY_AUDIT_NOW` and
`MERCURY_AUDIT_FAULT`): every case above, including codex's AS1–AS11, WR1–WR8 and r2 source-progress reproductions:
- partial multi-part captures;
- an out-of-range cursor;
- a replay three days later;
- recovery under 8 hash seeds;
- seal conflicts;
- rollback after an explicit seal;
- an injected sync failure;
- nested-symlink and hard-link aliases;
- a fractional number in a capture;
- broken framing;
- missing link targets and mismatched previews;
- Unicode source identities;
- a seal after an interrupted capture or index update;
- a torn index append;
- contradictory or newline-less completion records;
- a root swapped mid-transaction;
- an out-of-order replay;
- a relative capture file;
- forged source ranges and bases, with and without new events;
- an inactive source's lost cursor;
- stale retries across inode replacement and truncation, and an epoch clash;
- captures repeated within one invocation;
- a writer and a verify paused mid-inspection while another writer replaces the inventory.

### Audit store: the producer journal and switches (phase 1c-i)

<!-- 2026-10-03 — protocol_version: 1 -->
Mercury records its own transitions at the moment they happen. Each is one canonical JSON record
(`mjournal-v1`) appended to `<collab>/state/audit/journal.ndjson`. The phase 1c-ii collector commits the
journal into the store. Nothing is ever uploaded.
- **Library:** `bin/mercury-audit-journal.sh` (sourced, stub-guarded like `mercury-emit.sh`):
  `audit_journal COLLAB KIND [--content TEXT | --content-file FILE] [key=value ...]`.
  - Kinds: `mercury-wake`, `mercury-dispatch`, `queue`, `baton`, `presence`, `lock`, `launch`, `resume`.
  - Context comes from `MERCURY_LAUNCH_ID`, `MERCURY_SESSION_ID`, `MERCURY_TASK_ID` and `MERCURY_AGENT`.
  - Content is kept byte for byte (`--content-file` reads a file exactly): UTF-8 text inline, other bytes as
    base64.
- **Never affects the caller:**
  - The call runs in one isolating subshell with all output discarded.
  - The writer is bounded as a whole: on a 5 s alarm it exits at once, failure reporting included. Every
    open is non-blocking.
  - Any refusal leaves the caller's output and status unchanged.
- **Private I/O:** below the project directory, `state/`, `audit/` and `journal-content/` are entered one at
  a time, never through a link. `audit/` and `journal-content/` must be 0700. The journal, the failure
  counter and the sidecars are checked through their handles: regular, owned, 0600, one link. A failure
  appends one byte to `journal-failures` only where that is safe.
- **Records and framing:**
  - Every journal line is at most 64 KiB.
  - Larger content goes to a verified sidecar, `journal-content/<sha256>.bin`. A record that is still too
    large is kept whole in `<sha256>.record.json`, and its line names it by digest.
  - An existing sidecar is reused only if its bytes match; a mismatching one is kept aside.
  - Producers serialize the line-boundary check and the append with a short `flock`. Its wait is bounded at
    3 s, well inside the deadline, and a producer that cannot get it counts a failure. A record after a torn
    tail starts on its own line, and torn bytes stay as evidence.
  - A directory another producer has just created is reopened and checked, not treated as a failure.
- **Write sites** (`bin/mercury-live`):
  - inbox wake files and pane deliveries (`mercury-wake`);
  - **every queue mutation**: `queued`; `dropped` with reason `replaced` for coalesced entries; and each
    removal from the queue as `drained` or `dropped`, with its reason (`delivered`, `recorded-in-inbox`,
    `at-cap`, `stale-handoff`, `superseded-by-handoff`, `workflow-suppressed`, `assignment-suppressed`) and
    the whole queue line;
  - every `dispatch_log` decision;
  - baton-ledger writes and clears (the prior and the new row);
  - presence briefs (byte for byte);
  - the coordinator instance lock;
  - launch and per-agent resume intervals.

  The per-tick queue and plan locks are not journaled: every action under them is.
- **Switches:** `mercury audit status`, `enable` and `disable`, plus `MERCURY_AUDIT=0`.
  - They run through the pinned store root under the store lock. A symlinked or non-private store, or a
    linked marker, is refused.
  - The history line in `<store>/switches.ndjson` is written durably **before** the state changes. Only
    complete, valid lines count as transitions. A torn or malformed line is kept, terminated, reported by
    `status` as damaged, and never extended.
  - New and recovered history alike is synced, file and then store folder (through the pinned root), under
    the lock and before the state changes. If either sync fails, the switch stops with the state unchanged.
  - A later `enable` or `disable` reconciles history and state after any failure; `status` reports a
    disagreement.
  - The default store `${MERCURY_AUDIT_STORE:-$HOME/.local/share/mercury/audit}` is created with private
    parent folders on first use.
- **Legacy capture is unchanged in 1c-i:** `mercury forensics` and `m_emit` behave as before. The cut-over
  (A5) comes with the collector in 1c-ii.

Coverage in `tests/mercury-audit-journal.test.sh` (116 checks):
- the record's shape and canonical form, exact bytes, sidecars, the 64 KiB line bound;
- a strict caller unaffected by every unsafe or blocking state: links at any level, modes, hard links,
  read-only, FIFOs for both the journal and the counter, no library, no Perl;
- short and crash-torn appends, an append in progress, concurrent writers, first-use directory races, and a
  held journal lock;
- switch failures, torn history in both directions, failed history file and folder syncs (transient and persistent, ordering traced) and retries,
  reconciliation, refused aliases, default
  first use;
- each write site, including every queue removal path and coalescing (with empty fields), through the
  coordinator's own
  function region.

### Audit store: the collector (phase 1c-ii-a)

<!-- 2026-10-04 — protocol_version: 1 -->
`packaging/audit/collect.pl`, run as `mercury audit collect --project COLLAB`, makes one bounded pass over
one bound project and hands its captures to the store's single writer. The coordinator runs it every 15 s
(`MERCURY_AUDIT_COLLECT_SECONDS`) as the supervised `audit-collector` entry, and once more, detached, at exit.
Nothing is ever uploaded.
- **Private I/O:** the project directory and an explicitly configured `MERCURY_INBOX_DIR` are the authorized
  roots. Below them, every component is entered one at a time, never through a link, and must belong to
  this account. A linked or foreign component is reported as `unsafe` health and is neither read nor
  written through.
- **One pass per project:** `<store>/.collect-<project hash>.lock` is held across progress, reading and
  commit. A second pass of the same project exits at once, and different projects run concurrently.
- **Progress:** `store.pl progress STORE` is the only cursor source. It reads identities on stdin and, under
  the store lock and after recovery, reports each source's latest completion record, validated as for a
  receipt (generation, offset, range, digest) or nulls.
- **Hints:** the collector's state file holds hints only, bound to the store's id and to the digest the
  store holds. A version that changes while it is read stays eligible for the next pass.
- **Sources:**
  - **append streams:**
    - `state/audit/journal.ndjson`: each record as its own kind, with its registry labels, context and
      content, sidecars resolved and verified. A whole-record sidecar is retained as raw evidence (its own
      capture), and the event links to it. A malformed or unsupported record becomes `unclassified`, with
      the reason in its summary, and never blocks the records after it;
    - `state/live/dispatch.log`;
    - `state/live/panes.log`: `pane-raw`, kept exactly;
    - `state/plans/*.events.log`;
    - `log/handoff.*.md`;
    - `state/audit/journal-failures`: a `store-unwritable` gap and a health event;
    - `state/audit/off.ndjson`;
    - the store's `switches.ndjson`: `audit-off` gaps;
  - **inbox files** (`MERCURY_INBOX_DIR` or `state/inbox/<agent>/`): captured once whole; a later change is a
    `file-snapshot`;
  - **observed snapshots** of `HANDOFF.md` (a `baton`, with status/to/from), `project.md`, `reviews/`, `notes/`,
    `state/presence/` and `locks/`, each version once.
- **Streams:**
  - A partial last line waits.
  - A truncation, or a truncation regrown beyond the cursor (the last captured bytes no longer match), is a
    `truncated` gap and the next epoch.
  - A replaced file is a `rotated` gap and the next epoch.
  - An in-place rewrite of any size, noticed by re-hashing the last capture whenever the file's ctime or
    size changes, is a gap and the next epoch.
  - A committed stream that disappears is one `disappeared` gap. The streams a project has committed are
    kept in the store, so this also holds after the collector state is lost. A stream that returns starts a
    new epoch.
- **Torn or unreadable** journal and switch lines are kept verbatim as `unclassified`.
- **Health** is committed once per distinct condition and day, each condition with its own identity:
  - an unsafe journal folder (not collected);
  - a snapshot too large to collect yet;
  - recovery after failed passes (the failure streak and the last error).

  A failed or busy commit advances nothing and is retried at the next pass.
- **Budget:** a byte budget (`--budget`, default 8 MiB, which bounds each chunk too) and a time budget
  (`--seconds`, default 10) for reading sources after authoritative metadata is ready. Metadata
  validation and commit time are additional; a slow metadata read cannot consume every pass before it
  reaches any source. Work is round robin, resumed at the next pass. A budget smaller than one line
  still takes one line.
- **Audit off means never collected** (Operator decision), under a boundary contract.
  - **Known projects:** `<store>/projects/` is a persistent registry of every known project, written by
    the coordinator's registration and the collector's first pass.
  - **Previously unknown projects:** an absent project at a global disable has no proven pre-disable
    backlog. Existing content is excluded through its first recorded enable snapshot, or through a
    durable first observation if it was also unknown at enable. This includes projects created or imported
    while off, and a start mark made after the global disable does not legitimize earlier bytes. It can
    also exclude legitimate older content of a project first registered later; privacy takes precedence
    when its age cannot be proven. Absence from the snapshots does not prove creation after enable:
    snapshots enumerate known projects only. The same conservative rule applies to an unregistered
    project first observed after enable, even if it was in fact created later. Gaps describe an audit-off
    policy exclusion, not a proven creation time. Later appends/new versions resume normally, including
    after collector hints are lost.
  - **Registration boundary:** a successful on-period `audit register` performs a metadata-only observation
    before returning, using the collector's project lock and the writer's switch guard. Any missing end
    boundary is saved in the store then, without capturing project content. Content written afterward is
    eligible normally; existing unknown-age content stays excluded. Register before writing a new
    project's content to retain it after a historical off interval. Registration reports a busy project
    boundary or failed commit rather than claiming the observation succeeded. The launcher observes
    before clearing exported audit settings and before starting either agent; failure produces a notice
    and work continues. Environment-off launches record an early start boundary there too, so transcript
    turns preceding the coordinator's later start cannot escape the exclusion.
  - Project transcript roots resolve the record's `$HOME/...` and `~/...` repository locators to this
    account's home, consistently for boundary snapshots and collection; no shell expansion is executed.
  - **Mercury creation and import:** `add-project`, new-project allocation, dossier import and archive/SSH
    import capture the current store id and audit policy before constructing/copying the new project.
    After atomic publication, a metadata-only observation can use the empty construction boundary only
    when the same store and enabled policy remain in force; the writer checks the policy again at commit.
    This proof covers only the constructed project tree and its internal inbox. Native transcript roots
    (including the repo and collab transcript folders) and an external inbox get a real snapshot at
    publication: their existing content keeps the strict unknown-age exclusion. Directory membership
    uses opened directory identities, so an inbox alias cannot bypass it. Initial HANDOFF/project brief
    and subsequent transcript appends or new sessions are then eligible. A disabled
    or changed policy, an environment-off creation, or a failed observation records a conservative
    `created` boundary (empty start, fingerprinted completed tree) instead. Construction stays atomic and
    audit errors do not abort it. The construction token is an internal producer attestation, not a
    general API for declaring arbitrary existing content on-period. Older unscoped creation receipts
    retain their project-tree proof, but a durable companion observation excludes existing independent
    content before it is collected. This does not remove content already committed by an older version.
    Provisional finalization observes before changing the record. Read-only import previews never capture
    a construction token.
  - **Observation order:** a durable first observation records the writer-guarded switch policy.
    When a later global disable is processed, an observation proven to precede that record closes the
    earlier interval first. The new disable then keeps its actual opening snapshot, preserving any
    on-period backlog not yet collected. Ordering uses complete switch-history prefixes, not timestamps.
    Older observations without ordering evidence remain conservative.
  - **Snapshots:** every `disable` and `enable` records a boundary snapshot of **every known project**,
    running or not (`packaging/audit/boundary.pl`, read-only). It holds each content stream's
    `dev:ino:size:full-<SHA256>` (the SHA-256 of every byte before `size`) and each whole file's SHA-256. It also names the bound inbox and transcript roots, including empty roots.
    A repository or inbox first attached later gets its own durable observation: existing content has
    unknown age and is excluded, while subsequent appends and new records remain eligible. The saved
    cutoff is bound to the closing boundary and its record position as well as the source root; a later
    off interval cannot reuse an earlier observation, even when timestamps coincide. This also
    applies to a repository attached when a provisional project is finalized. Older snapshots without
    root evidence are handled conservatively at first observation.
    A coordinator running while audit is off records the same at its start and stop
    (`mercury audit offmark`). Marks identify their scope: global-off coordinator activity, or a
    `MERCURY_AUDIT=0` launch. Global switch intervals and each launch's intervals are paired independently
    in record order and their exclusions combined. A stop never ends the global off period, and a global
    enable never closes a launch interval. Older unscoped marks are treated as independent launch marks;
    they cannot shorten a global interval. If their end is missing this may conservatively exclude more
    content until the first on-period observation.
  - **Streams:** the entire pre-disable prefix must match its recorded fingerprint before that backlog
    can be collected. Changed prefixes are excluded. If the start has no source, the gap instead says
    "unknown age at first observation"; it does not claim a pre-disable prefix existed. A changed or missing end boundary is closed
    conservatively at its first observation, with the resolution committed to the store. Lost local
    hints cannot expose the excluded bytes or extend the gap over later appends. Old tail-only boundaries
    are treated as uncertain evidence. Fingerprinting costs one streaming read of the protected prefix.
  - **Enable transition:** the enable action is made durable before removing `DISABLED`. The closing
    snapshots are taken afterward and atomically published in `enable-boundaries/<switch SHA256>.json`.
    `ENABLING` pauses collection and rejects collector commits until publication finishes. Thus writes
    while `DISABLED` still existed are included in the exclusion. On-period writes racing the closing
    scan may also be excluded conservatively. Failed enables remain paused and can be retried; a retry
    reuses an already published closure rather than extending it. A lost or damaged published closure
    stops collection visibly: the failure streak records it, `audit status` warns even without an
    `ENABLING` marker, and a successful later pass commits recovery health. Missing latest closure
    metadata can be repaired with `audit enable`; damaged metadata is retained and refused.
  - A disable after an interrupted enable cancels that incomplete transition. Its off interval stays
    open until a later valid enable boundary; the conservative gap and damaged evidence are retained.
  - **Whole files:** a version whose digest appears at an end boundary and differs from its start
    boundary is excluded permanently, recorded in the store. Neither a metadata change nor lost collector
    state brings it back, and a later version with new content is collected. If a known file was missing
    at enable, its first changed version on return is excluded durably; later versions can be collected.
  - **Unended intervals:** an interval without a recorded end is closed at its first on-period observation
    (registration or collection), with one full snapshot kept in the store. Observation means collection
    is resuming after an unended launch; it does not authorize concurrent off and on collectors of the
    same project. Multiple unresolved intervals retain separate evidence.
  - **One validation rule:** switch records and off marks count only as complete lines of their exact form;
    torn tails are damaged evidence.
  - **No commit across a switch:** the collector passes `--policy` (the SHA-256 of the complete switch
    history, plus whether audit is enabled and its enable transition complete) to `store.pl commit`. Under its exclusive lock, which switches
    also take, the writer refuses with exit 8 if the policy changed. Nothing is committed, and the pass is
    retried.
  - **While off:** the collector does nothing.
  - **Never skipped:** the store's switch history and Mercury's own audit files.
  - **Not covered:** versions created and replaced entirely within an off interval were never observed.
- **Exclusions:** any path inside the store is never a source, except the store's own `switches.ndjson`.
- **The A5 cut-over (1c-ii-b, with the Operator's decision that off captures nothing new):**
  - With the audit module installed, the legacy `forensics` entry is never registered and `m_emit` never
    writes the legacy spool. While audit is on, `m_emit` events go to the bound project's journal
    (`launch`, `session-start`, `check`), and only into a project that already has its `state` folder.
    While audit is off, they go nowhere.
  - Dispatch and plan events are not doubled.
  - The historical spool is left byte-identical. It is drained only by an explicit `mercury forensics`
    command. The legacy path applies only in an install without the audit module.
- **Not yet:** home-level sources (`update.log`, the home lock, `m_emit` without a bound project), and
  per-pane splitting of `panes.log`.

Coverage in `tests/mercury-audit-collect.test.sh` (121 original checks, 46 boundary regressions, and 73 creation/launch checks):
- every source class;
- idempotent passes and lost hints;
- growth, partial lines, truncation in place and regrown, rotation;
- torn journal lines, sidecars, failure counts;
- snapshot versions, including a same-size, same-mtime rewrite;
- switch history, environment-off intervals and disabled collection;
- unsafe folders, oversized snapshots, a held lock, a refused commit and recovery;
- byte budgets, including a budget smaller than one line;
- a store inside the project, and two projects in one store;
- the coordinator's entry, final pass and off mark;
- codex's C1–C6 reproductions: a fresh store, a read race, linked roots, sidecar retention after the project
  is gone, malformed records, overlapping passes, a same-size rewrite, and disappearance;
- the exact off policy: a backlog before the disable, bytes while off, a quick disable and enable with no
  pass between, a file replaced while off, a coordinator started while off, restarts without collector
  state, snapshots written while off, environment-off launches with and without a stop, and a project not
  running while off;
- codex's r1 findings: store exclusion from any inbox root, unsafe leaves reported (links, FIFOs,
  unreadable), impossible switch dates, malformed collector state;
- coordinator registration and unregistration;
- codex's B1–B6: a pass across a disable (and a rapid disable and enable), rewrites while off (shorter,
  equal, longer, replaced) next to a genuine backlog, known projects without a coordinator and a late
  start, excluded versions after a metadata change and state loss, recovery of an unended launch, and a
  torn switch record;
- the A5 cut-over: the legacy entry, the `m_emit` routes (on, off, and no module), the spool left
  untouched, no double dispatch, and no state created in an unbound folder.

The writer suite adds the `progress` cases.


### Audit store: index, read commands and streaming verify (phase 1d)

<!-- 2026-10-04 — protocol_version: 1 -->
- **Read commands:**
  - `mercury audit timeline [--project P] [--task T] [--kind K] [--since TIME] [--limit N]`;
  - `mercury audit show EVENT_ID`: the event, its content (from its blob when long) and its verified raw
    evidence;
  - `mercury audit query [--kind K] [--label NAME=VALUE]… [--json]`;
  - `mercury audit index [--rebuild]`.

  They read the store through a derived SQLite index (`packaging/audit/index.py`), which needs Python 3.8
  or newer with its `sqlite3` module. Without either, they say so and exit 3, and collection, switches,
  `status` and `verify` keep working.
- **The index:**
  - **Derived:** it is built only from committed events, each segment up to its last completion record. It
    is never an input to the writer, the collector or `verify`.
  - **Validated:** each command checks complete completion-record shapes, source progress and known
    evidence, event sequences and chain hashes, and sealed-file inventory hashes. Invalid completion
    records cannot expose an uncommitted tail. It also calls the writer verifier through the held root
    descriptor (`store.pl verify-committed-fd`), sharing event-contract/registry, raw evidence, blob,
    link-target and id/source-index validation. The internal reader check alone ignores an uncommitted
    open-segment tail or incomplete final completion line. With a torn completion, derivative indexes may
    be ahead of the committed view: extra ids and new sources starting after its last complete record
    confer no visibility; every committed id/source and link target is still required. The public
    `verify` still reports the unfinished tail.
    Damaged committed history is refused, including on rebuild.
  - **Bound:** the cache is tied to its store and fingerprints of the actual indexed prefixes. A cache
    mismatch rebuilds it from validated history; a corrupt segment is never legitimized by rebuilding.
  - **One builder at a time** (`index/.lock`); readers take the store's shared lock.
  - **Private:** a 0700 folder and 0600 files, with no WAL. SQLite operates only in memory; cache bytes
    are read and atomically published through checked directory descriptors, so SQLite never reopens
    a swapped filesystem path. With SQLite serialization support (normally Python 3.11+), the cache is
    persisted as `index/audit.sqlite`. Older Python versions still support the commands, rebuilding the
    memory index per invocation without a persistent cache. Index memory scales with index size.
  - **Exact representation:** ids and digests as text, numbers as 64-bit integers, label values as
    canonical JSON.
  - **Fresh reads:** each committed segment is copied once to a private temporary snapshot and validated.
    `show` and `--json` seek event slices in those snapshots; result count does not multiply whole-segment
    reads or decompression. Temporary disk space scales with committed history; snapshots are removed
    when the command exits. Shared verification and snapshot validation still scan committed history
    and hold the shared store lock during the command. Their I/O cost does not depend on result count;
    a raw object or blob cited by many events is checked once per verification invocation.
- **`mercury audit verify`** runs the store's verify. It now streams: each segment is read one completion
  record at a time (sealed archives through a gunzip stream), so memory is bounded by one record's slice
  plus object/source/id metadata. Verified object contents are discarded after retaining their checksum,
  length and (for blobs) preview, avoiding repeated reads for events sharing one object. The public checks
  are unchanged; the reader uses the same checks on its committed view.
- **`mercury audit status`** also reports store size (no limit, report only), and each
  registered project's collector state: running or not, its last pass, its failure streak and its journal
  write failures. Optional diagnostics use nonblocking regular-file reads through checked ancestors,
  capped at 1 MiB; unsafe or missing diagnostics are shown as unavailable. The store lock is released
  before reading project diagnostics. Growth rates, lagging-source summaries and open-health summaries
  are not implemented in this command yet.

Coverage in `tests/mercury-audit-index.test.sh` (22 original checks plus 22 failure regressions):
- an incremental index equals a rebuild;
- timeline, show (inline and blob content) and query `--json` (byte-equal to the stored lines);
- uncommitted events are never indexed;
- another store's index is rebuilt, and damaged segment content is refused;
- one builder at a time; private files;
- no Python, and no `sqlite3`;
- streaming verify memory: tripling a segment adds less than a third of that growth, open and sealed.

### Audit store: the Claude Code collector (phase 2)

<!-- 2026-10-05 — protocol_version: 1 -->
The collector also reads the project's Claude Code transcripts, and only those: `~/.claude/projects/<dir>`
(`CLAUDE_CONFIG_DIR` when set) for the folders that encode the project's collab or its `repo_dir`. They are
read-only and never written; no link is followed, and other projects' folders are never opened. Nothing is
ever uploaded.
- **Binding:**
  - `binding=exact`, with the launch id, when `state/conversations.tsv` records the session;
  - `binding=heuristic` when the session works in the project's repo or collab;
  - `binding=unmatched` otherwise. It is stored, never attached to a launch.
- **Mapping** (each line kept verbatim as raw evidence):
  - **Prompts:**
    - a typed human prompt is `operator-prompt`;
    - a prompt that is a Mercury delivery is `mercury-wake`. Deliveries are recognised by content digest:
      the journal lists each one in `state/audit/wake-digests`, and the launcher journals both launch
      prompts. The Mercury wake-line and launch-prompt forms are recognised too;
    - any other input is `agent-input`.
  - **Assistant output:** text is `agent-message`; reasoning is `agent-reasoning`, with
    `reasoning_exposure` plain, encrypted or redacted (nothing inferred).
  - **Tool use and results:**
    - each tool use is `tool-call` (`call=<id>`), with a derived `command`, `file-read`, `file-write`,
      `file-edit`, `search`, `web-fetch` or `subagent` (`links.derived_from`);
    - each tool result is `tool-result` (`result=<id>`), and a Bash result also gives a `command-output`
      with its exit code.
  - **Everything else** is `unclassified`, never dropped.
- **Off intervals** cover transcripts like any stream: the boundary snapshots include them.
- **Not yet:** `task_id` (the baton join is phase 4), secret flags (phase 4), and the source's format
  version as a label (it stays in the raw record).

Coverage in `tests/mercury-audit-claude.test.sh` (28 checks):
- every record and block type, with its labels and discriminators;
- derived links;
- provenance (Operator, Mercury by digest and by form, other input);
- exact, heuristic and unmatched binding;
- another project's folder, a linked transcript, and the agent folder left byte-identical;
- idempotency and a partial last line;
- the off policy;
- the launch-prompt journal records.


### Audit store: the Codex collector (phase 3)

<!-- 2026-10-06 — protocol_version: 1 -->
The existing supervised collector also reads native Codex rollouts under
`${CODEX_HOME:-$HOME/.codex}/sessions/YYYY/MM/DD/rollout-*.jsonl`. CODEX_HOME must be an absolute path.
These files are read-only. This does not launch Codex or upload data.

- **Project selection:** `packaging/audit/codex.pl` supplies one selector to collection and boundary
  snapshots. It reads at most 64 KiB of the opening header through the first complete user message.
  An explicit Mercury identity in developer context must name this exact project and collab; conflicting
  or foreign identities refuse even if cwd matches a shared repository. Without that identity, matching
  `session_meta.cwd` is labeled `heuristic`, with no claimed launch id. User/tool quotations do not bind a
  project. Heuristic matching uses the exact repo or collab path: subdirectories and trailing-slash aliases
  do not match, and two projects sharing that path may both bind the same heuristic rollout.
  Incomplete or oversized headers defer with health evidence. There is no inode-only binding cache.
  The opened source is checked again at use, and a source changed during reading is retried before commit.
- **Private paths:** only the dated session tree is enumerated. Directory/file links, foreign-owned entries
  and non-regular files below CODEX_HOME are not followed. Native source identity includes the project
  and Codex root, preventing cursor reuse between independently bound projects or configured homes.
- **Inputs and output:** user messages are `agent-input`, or `mercury-wake` when established by a journaled
  delivery digest or Mercury prompt form. They are never asserted to be human merely because their role
  is user. Developer/system messages are `startup-doc`; assistant text is `agent-message`, or
  `agent-reasoning` with `reasoning_exposure=plain` when explicitly in the analysis channel.
- **Reasoning records:** exposed summary/plain text is retained with its exposure label. An encrypted-only
  record has no readable text; its opaque native bytes remain raw evidence. Nothing is decrypted or inferred.
- **Tools:** function and custom calls/results retain their native payloads and namespaced `call_id` links,
  including when calls and results arrive in separate passes. Known shell calls derive `command` events;
  apply_patch derives `file-edit`. JavaScript orchestration is not presented as a shell command. A result
  derives `command-output` with a matching shell call and a recognized native exit-status envelope.
  A later pass obtains the tool and derived kind from validated committed call evidence through the internal
  `store.pl codex-calls` lookup, including sealed history; loss of collector or cursor hints does not change
  the mapping. Lookups require the same source, session and generation, before the result's capture range.
  Unknown, excluded or prior-generation calls cannot establish attribution. Damaged evidence pauses the
  pass for retry rather than storing an incomplete mapping. A cold lookup may walk older source captures
  under the store lock; it creates no new store format, persistent call index or Python dependency.
- **Unknown records:** metadata, context, compaction, mirror event_msg records, malformed/unsupported items
  and overlong record fragments remain `unclassified` with byte-exact raw evidence. Mirror messages do not
  double-count assistant output. Partial final lines wait for completion.
- **Audit off:** Codex rollouts participate in the same global/environment-off union and writer policy guard.
  A newly created Mercury project never attests that its independent Codex history began empty. Root
  observations include project selection, so a later repo attachment cannot inherit another repo's baseline.
  Registration records the configured Codex home for switch commands run from a different shell.
  Bound sources use full-prefix hashes; other candidates contribute only dev/inode/size metadata, never
  their bodies, to boundary snapshots. If such a header becomes eligible later, its unknown-age prefix is
  conservatively skipped at first observation with a durable gap; later on-period activity resumes.
  Loss of local hints does not remove those exclusions.
- **Scope:** active dated rollouts only, not archived_sessions. As with the Claude transcript collector,
  deletion of a native file does not yet produce a disappeared event. A previously committed copy remains
  in the store. Task/baton joins and secret flags remain phase 4 work.

`tests/mercury-audit-codex.test.sh` exercises native mappings, source isolation, idempotency, partial and
oversized records, source races, custom homes, strict off boundaries, unknown projects, real project
creation and repository rebinding. It is included in the package's release gates.


### Audit store: task attribution (phase 4A)

<!-- 2026-10-06 — protocol_version: 1 -->
The read/index layer derives versioned task associations from **verified committed evidence**. It never
opens a live transcript or inbox to establish a task, re-collects audit-off data, edits a canonical event,
or changes its hash. The collector and writer retain their existing Perl-only dependencies. Attribution
uses the existing Python 3.8+ read/index requirement and is rebuilt from the committed snapshot on every
read; its SQLite cache is not authority. This includes older committed events and sealed history.

- `mercury audit timeline --task TASK` and `query --task TASK` filter by the derived association. A
  known inferred association can match, but an ambiguous or unknown one does not. Human rows display
  the task and confidence, including `unknown` and `ambiguous` when no task is established.
- `mercury audit attribution EVENT_ID` explains one association as JSON: algorithm `version`, `task_id`
  or null, `confidence`, `method`, candidate task ids, immediate evidence event ids, and `reason`.
- `mercury audit query --json --attribution` returns wrappers with separate `event` and `attribution`
  objects. Ordinary `query --json` remains the exact original canonical event. Its original `task_id`
  may therefore be null even when a task filter matched the derived view. `show` presents both separately.
- `--task-confidence explicit|linked|inferred|ambiguous|unknown` filters timeline/query by confidence.
  For example, `mercury audit query --task-confidence ambiguous --json --attribution` lists conflicts.

Evidence and uncertainty:
- `explicit`: the event's recorded task, supported document-header metadata, or a Mercury journal/inbox
  fingerprint declares the task. Arbitrary native prompt text, quoted examples, commands and review body
  prose are not parsed for task-looking strings. Conflicting declarations remain ambiguous.
- `linked`: native parent or call relationships, derived-event links, or an exact match to a committed
  delivery/inbox reference carry an established task. Matching is scoped to home/project/recipient;
  native relationships also require the same source identity, session and generation. Repeated delivery
  content for different tasks is ambiguous; timestamps do not choose a convenient match.
- `inferred`: weaker context such as a review folder, preceding input in the same uninterrupted native
  source, or a producer-journal baton interval. Inference remains inferred when followed through a call
  or parent. A new unbound input, native turn boundary or damaged context clears prior source context.
- `ambiguous`: supported alternatives disagree, or a required set of linked evidence cannot establish
  one task. Candidate ids and evidence remain visible. `unknown` means there is no usable task evidence.

Results follow the original call rather than a newer prompt or baton, including across collection passes
and lost hints. Missing or conflicting call/parent evidence is never repaired by attaching the result to
the current task. Baton fallback requires a source timestamp, the same launch and recipient, and an
active producer-journal record; closed/cleared batons and observed HANDOFF snapshots do not prove an
active interval. Recorded audit-off gaps also end this inference; a later explicit task can establish
new context. No role is inferred from the current team assignment.

Later committed evidence can improve the derived view without altering the old event; the evidence links
explain the new interpretation. Algorithm changes are versioned. These are rebuildable interpretations,
not new canonical correction events. Source-order attribution is not proof of causation; unsupported or
missing native context can leave records unknown. Task-attribution queries reprocess committed metadata;
no incremental or constant-time performance claim is made. Historical capture limits remain unchanged.

`tests/mercury-audit-tasks.test.sh` covers real collector-to-reader behavior using synthetic sources:
late results for both agents, native branches, mixed/text-block inputs, uncertain/conflicting evidence,
source/generation/project/home/recipient isolation, source framing and damaged context, baton limits,
late evidence, index-cache tampering/rebuild, sealed history, preserved originals and strict audit-off.
The suite is a package release gate. Check/review verdict recognition, secret flags and export are later
slices and are not added here.


### Audit store: checks and reviews (phase 4B)

<!-- 2026-10-06 — protocol_version: 1 -->
`mercury audit checks` and `mercury audit reviews` derive searchable results from the verified committed
snapshot. They never open live logs, recover audit-off bytes, or edit original events/raw/blob evidence.
The existing Python 3.8+ read dependency applies. Version `check-review-v1` and its SQLite tables are
rebuildable interpretations, not authority; every read rechecks evidence and rebuilds the view. Existing
whole-history verification/read cost still applies. Ordinary `query --json` remains the original event.

Examples:

```sh
mercury audit checks --task TASK --status verified --failed-at-least 1 --json
mercury audit checks --status claimed --json
mercury audit checks --summary
mercury audit reviews --task TASK --finding F1 --json
mercury audit reviews --author claude-code --verdict needs-revision
mercury audit reviews --state ambiguous --json
mercury audit show EVENT_ID
```

Both commands support `--project`, `--task`, `--task-confidence`, `--since`, `--limit` (default 1000),
`--text` (case-insensitive search of the interpreted row), `--json` (one object per line) and `--summary`.
Summary output is JSON and counts **records by status/outcome**, not assertion totals. It applies all
filters before counting; `--limit` limits listed rows, not the summary. Checks additionally support
`--status`, `--outcome`, `--family` and `--failed-at-least N`. The last matches a reported failure count
in any individual summary, without adding nested totals. Reviews additionally support `--finding`,
`--review`, `--author`, `--disposition`, `--verdict`, `--record` and `--state`. Unsupported combinations
are refused. Task filters use phase 4A's association and retain its confidence, including uncertainty.

Check status and evidence:

- `attempted`: a recognized native check command without a result; outcome is unknown.
- `observed`: output exists but complete supported execution evidence is absent. Generic patterns,
  opaque code wrappers and commands that print/read an old log cannot become verified checks.
- `verified`: a supported direct invocation, complete recognized output and native exit agree. This
  means consistency of recorded execution evidence, **not authentication of the runner, independent
  review, or proof that the code is correct**. A verified run can fail.
- `claimed`: supported count lines or constrained success/failure statements in an agent message or
  review. Quoted/code examples are ignored. Claims never turn into execution evidence.
- `conflicting`: exits, counts or call identities disagree. Actual outcome remains unknown.

Outcomes are `passed`, `failed`, `warnings`, `unknown`, or `incomplete`. Actual `outcome` and the footer's
`reported_outcome` are separate; a footer without an exit cannot establish success. `counts_basis` is
`runner-reported` or `agent-reported`. No missing count is invented. Multiple/nested summaries stay in
`summaries` with top-level `counts: null`; they are not added together. Numeric counts longer than 18
digits are unsupported and retained only in the original output. Mutation counts use `caught` and
`escaped`, audit verification uses `events` and `segments`, and memory verification uses `facts`.

Supported direct commands/formats are Mercury `mercury-*.test.sh` suite footers, package build's unique
matching `SMOKE_START`/`SMOKE_DONE` gates plus terminal `BUILD PASS|FAIL`, doctor lines plus reconciled
`SUMMARY doctor`, Mercury verification footers, audit-store verification and memory verification.
Simple `bash`/`sh`, `env -u` and environment assignments are supported; shell evaluation, pipelines,
compound commands and opaque `functions.exec` code are not verified. Pytest summaries and mutation
runner JSON lines `{name, rc, caught}` are pattern observations only. Other frameworks remain original
evidence; this is not an exhaustive natural-language or test-runner parser.

Native calls/results must share home/project/source identity/generation/session and an earlier unique
call id. Async `write_stdin` output joins a unique active recorded process in the same scope. Injected
input, colliding process ids, reused calls, known truncation or interruption cannot verify a completion.
Duplicate native results and derived command/output mirrors do not add runs. Late results retain the
originating call's task. Each row retains original evidence event ids for `audit show`/`query`.

Review records are `review`, `finding`, `disposition`, or `invalid-review`; states are `recorded`,
`superseded`, `ambiguous`, or `invalid`. Every decision has `verification: reported`: accepting or resolving
an issue is a recorded decision, not proof that a fix works. The view preserves author and author basis;
a declared author is not authenticated identity. Top-level document headers and exact existing headings
are supported: `status: needs-revision`, `task_id: TASK · status: **needs-revision**`,
`### F1 — P1: title`, and `## F1 disposition: accepted and implemented`. A legacy disposition without a
qualified review target remains unresolved. Arbitrary prose never silently approves or closes a finding.

For explicit qualified references, place a top-level fenced JSON block in a collected review document.
Keep the document's `task_id` in its header; the block does not invent task attribution:

````markdown
task_id: TASK

```mercury-review
{"schema":"mercury-review-v1","review_id":"review-B","author":"claude-code","verdict":"needs-revision","findings":[{"id":"F1","severity":"P1","title":"Missing completion"}],"dispositions":[{"review_id":"review-A","finding_id":"F2","action":"resolved","reason":"Rechecked the corrected output"}],"supersedes":["review-A"]}
```
````

Required fields are `schema`, `review_id`, `author`, `verdict`. Optional lists are `findings`,
`dispositions`, `supersedes`; absent lists are empty. IDs use the same bounded identifier grammar as task
ids. Verdicts: `accepted`, `needs-revision`, `rejected`, `needs-validation`, `comment`, `in-progress`.
Findings require unique `id`, `severity` (`P0`–`P3` or `note`) and nonempty `title`. Dispositions require
`review_id`, `finding_id`, `action` (`open`, `accepted`, `rejected`, `deferred`, `resolved`) and `reason`.
No other fields are accepted; duplicate keys, malformed/unfinished blocks and author/path conflicts
produce diagnostics rather than approval. Blocks inside quoted/code examples are ignored.

References must resolve uniquely within the same home/project/established task. Missing or duplicate
targets stay unresolved/ambiguous. Supersession must name a unique review by the same author explicitly;
it never follows timestamps or the latest file automatically. Cyclic references remain ambiguous.
Superseded findings stay searchable. Multiple versions reusing one review id can be ambiguous: use a new
review id per revision with explicit `supersedes`. No global “fixed” conclusion is inferred.

`tests/mercury-audit-results.test.sh` is a package release gate. It exercises real collector/writer/reader
behavior with synthetic native logs and review files: execution vs claims, conflicting/missing evidence,
native polling and isolation, recorded counts, review references, malformed/quoted inputs, audit-off,
cache tampering and unchanged originals. Secret flags, export/doctor integration and later roadmap work
are separate slices.


### Pure history index proof primitive (not activated)

`packaging/history-index.pl` verifies one supplied immutable-index proof. It has
no file reader, callbacks, timers, durable state or action authority. No canonical
team schema, migration/archive command or worker uses it yet. `verify` accepts
exact fields `binding`, `root`, `key` and `proof`; the binding contains numeric
`schema: 1`, `project_id`, `domain` and `collaboration_sha256`. The digest identifies
the canonical serialization of the collaboration's physical path/device/inode
identity. Its future caller must obtain both binding and root from fresh canonical
state under the required locks; a proof cannot supply its own authority. Copying
objects does not establish another collaboration's binding.

Pages have exact `binding`, `height`, `items` fields; descriptors have `hash`,
`height`, `count`, `first`, `last`. Leaf items have `key`, `value` (SHA-256) and
`bytes`. Keys are1–151 printable ASCII characters. There are at most32 items per
page and at least16 in a non-root page; internal roots have at least2 children.
Height is0–8; empty roots are real empty leaves with null bounds. Each supplied
page/value is at most16384 octets. Internal ranges must be ordered/disjoint with
exact heights/counts/bounds. Format fields have strict JSON scalar types.

`proof.pages` contains the root-to-leaf/gap raw octets; `proof.values` contains
exactly one raw value for membership and none for absence. For each visited page
the order is byte bound, hash of the original bytes, shared JSON grammar/depth/
duplicate-key validation, then structure and binding. Whitespace or key-order
changes require a different committed hash. A missing, short, malformed, extra,
wrong-bound or corrupt proof is an error, never absence. Values are opaque bytes
and may be empty; verified absence alone returns `found: false`. The result
contains `found`, `value` (undef for absence), and successful-proof consumption
`stats: {pages, page_bytes, value_bytes}`. At most9 pages/147456 page bytes and
one16384-byte value are checked. Exceptions from the shared decoder, including
objects from an owning deadline, are not caught/relabelled by this module.

These are per-proof format bounds, not an episode budget or a process memory
ceiling. Before storage integration, choose tail bounds and a per-operation
page/byte budget together, count repeated validation, and check their combined
cost against the existing1s runtime/3s boundary. Reducing the exact query demand
precedes optional shared-page or batched verification. The pure
module retains no proof or semantic verdict across calls. A root must be fully
audited against source coverage before publication: one verified path does not
audit all siblings or guarantee cold-object availability. Full frontier-model
equivalence, writer fences, quiescence, durable archival/recovery and the aggregate
capacity policy remain activation requirements.

### Pure roster frontier read model (not activated)

`packaging/roster-frontier.pl` supplies pure `summarize` and `verify` functions.
No live reader/writer, team schema, archive command or worker uses this model.
Existing schema1 validation and transitions remain unchanged. The functions
perform no filesystem access, publication, timer management or action admission.
An owning deadline exception propagates unchanged.

`summarize({roster,kinds,launch_cut,receipt_cut})` fully validates a private copy
of a strict legacy roster and derives an eligible prefix. It returns `summary`,
sorted exact `launch_keys` and `change_keys`. Cuts are strict integers within the
source arrays. Prefix receipts must refer to prefix allocations; remaining
receipts may refer only to the fixed last prefix launch or a tail allocation.
An incompatible cut is refused without dropping rows. The derived projection
is neither a durable archive nor a source-coverage audit receipt.

The summary has exact fields `schema`, `launch_count`, `receipt_count`,
`change_count`, `binding`, `since_in_prefix`, `boundary_launch`, `active`, `burned`,
`previous`, `last_change`, `first_last_change`, `last_receipt`, `obligations`.
Its canonical UTF-8 JSON encoding is at most65536 bytes, inclusively. Schema is
the integer1; counts, burns and previous revision are strict nonnegative integers
at most9999999999999999. `since_in_prefix` is a JSON boolean. `active` and `burned`
have exactly left/right entries. Empty prefix cases have explicit null boundary/
receipt/tuple fields and zero counts. The strict source binding and retained
receipt/tuple scalar types are copied without rewriting legacy digit strings or
numeric launch identity. Original source whitespace/raw snapshots remain a
separate preservation obligation.

The summary retains the last receipt-derived active tuple for each seat on the
fixed boundary launch, per-seat maximum receipt burn, previous receipt result,
last change ID, that run's original first reservation, and the exact final receipt.
When the final receipt belongs to the boundary launch, its seat's retained active
tuple must match the reservation's base tuple or the publication's target tuple.
Retained tuples and receipts are validated on private copies so numeric coercion
cannot change their scalar types before comparison. This local consistency check
does not replace source-derived summary audit.
An obligation is exactly `{participant,kind,candidate}` with a JSON boolean;
stronger known-membership requirements dominate reservation-only compatibility
requirements. Duplicate obligations are refused. Current registry/known/counter
constraints still apply to the prefix facts. Summary size is a format bound,
not a worker memory ceiling or a selected operating profile.

`verify` accepts exact fields `head`, `summary`, `tail`, `roots`, `binding`,
`proofs`, `limits`, `kinds`. Head has exactly `roster_revision`, `seats`, `known`,
`next_incarnation`, `launch_id`, `binding`; it retains the legacy head grammar.
Tail has `launches` and `receipts` arrays. The common proof binding has integer
schema1, project_id and collaboration_sha256. Roots/proofs have exactly `launches`
and `changes`; their page domains are `launches` and `first-changes`, respectively.
Root counts must match the summary. Future callers must read the expected roots,
summary and physical binding from fresh canonical authority, after complete
source/summary/index audit at publication. Supplied model arguments are not proof
that such publication or audit occurred.

Every tail launch ID must prove absence from prefix launches. Each distinct tail
reservation change ID, except the retained last prefix change, must prove absence
from prefix first-changes. This is exactly L+C queries. `proofs` maps each demanded
key to an accepted single-index `proof` object; extra/missing keys are refused.
Every read re-verifies its proofs. A verified present key is nonreuse failure;
missing/corrupt proof is never absence. No proof or verdict survives a call.

The seeded fold retains exact reservation/publication, original recovery target,
closed-run, revision, incarnation burn and launch/seat continuity rules, followed
by the current-seat check. Receipt and tuple comparisons apply legacy numeric
and identifier reads to private comparison copies, preserving each JSON mode's scalar
equality semantics across copied records. Stored summary/source scalar types
remain intact. Only the final prefix reservation can publish across
a cut. All other reservations/publications in the tail are resolved locally.
The stronger launch grammar is an explicit subset of legacy accepted history;
schema1 continues to use the full legacy model. Arbitrary cold attempt lookup
and transition emitters are not part of this first read-model component.

Limits have exact keys `queries`, `pages`, `bytes`, `launches`, `receipts`,
`tail_bytes`, each a strict integer0..2147483647. The owner supplies its remaining
allowance; this representation ceiling is not an acceptable operating policy.
Supplied proof count/bytes, tail counts/canonical bytes and summary size are
checked before deep copying the request or decoding proof pages. Caller I/O and
raw decode bounds must operate before supplying these objects. Success returns
`demand`, `stats` (queries, pages, page_bytes, value_bytes, launches, receipts,
tail_bytes) and the resulting scalar `frontier` (burned, previous, last_change).
Counts charge repeated single-proof paths; they do not claim to measure I/O.
Failure returns no partial result.

An eventual operation account spans all nested request/runtime rechecks and must
never reset or refund a failed/uncertain attempt. An L+C capacity refusal needs
the supported quiescent full-cut remedy, distinct from a large current-document
or registry remedy. No such command is enabled by this module. Complete transition
and cold-lookup integration, source coverage, version/writer fences, quiescence,
durable restoration, whole-worker memory and measured aggregate capacity remain
required before live activation.

### Canonical roster projection and strict read entry (not activated)

`project_legacy({roster,kinds,launch_cut,receipt_cut})` and
`verify_canonical({head,summary,tail,roots,binding,proofs,limits,kinds})` add pure
canonical entry points to `packaging/roster-frontier.pl`. They share the existing
fold and constraints; callers cannot select a comparison or supply a validation
flag. Existing `summarize`/`verify` retain schema1 and legacy comparison behavior.
Neither entry activates a live team/roster format or writes an archive.

The projector first fully validates a private copy with the legacy model and
requires strict binding. It converts only validated fields, using local scalar
copies: integer fields become JSON numbers; IDs/enums/participant/kind fields
become strings. Conversion must preserve the exact integer value. IDs retain the
legacy logical string identity: numeric1.0 becomes `"1"`, while text`"1.0"` stays
distinct. Invalid source, including zero-padded integer strings and duplicate
logical IDs, is refused before conversion. Nonfinite numeric IDs are refused;
literal text`"Inf"` is still an ordinary grammar-valid ID. Source objects remain
unchanged. Original raw bytes and runtime/dependency evidence are separate caller
preservation obligations, not something a decoded object can recover.

The result has exactly `head`, `summary`, `tail`, `launch_keys`, `change_keys`.
Head and tail use the existing field sets; summary has integer schema2. All
incarnations/revisions/counters/counts/burns are JSON integer numbers in the
existing ranges, IDs and enums are strings, flags are JSON booleans, and absent
optional fields are null. The eligible cut, both-seat continuity, pending/first-run
receipt, obligations, known/registry checks, exact demand and source coverage
requirements remain. Integer counters and logical revisions do not advance.
No normalized full schema1 roster is emitted as a live record.

The65536-byte inclusive canonical summary bound is applied after projection;
the old schema1 summary encoding is not a required intermediate. A source whose
old summary exceeds that bound can have a canonical projection which fits, and
conversion can also grow a previously fitting summary beyond the target bound.
No rows or obligations are discarded to meet the bound. Offline projection still
requires full source validation/materialization; this format bound is not a
worker, streaming-builder, disk or operation resource allowance.

The strict reader refuses schema1 and every noncanonical retained/head/tail type.
It checks supplied work before copying or proof decoding, then checks types on
the private copy before using the common fold with strict comparisons. It never runs the legacy scalar
comparison helpers or normalizes new rows. The legacy reader refuses schema2.
Proofs are freshly verified per call; missing/corrupt evidence is never absence.
The same result/stats shape and unchanged deadline exception propagation apply.

Both canonical public APIs require Perl5.36 or newer and refuse an older runtime
as `canonical-runtime: Perl 5.36 or newer required` before inspecting arguments,
encoding caller data, copying or decoding proof pages. No public caller flag can
override this check. This profile floor covers numeric-flag semantics used during
preflight encoding; it does not qualify every newer Perl/JSON::PP combination.
Preserve the actual interpreter/library versions with validation evidence. The
schema1 public entries and ordinary live paths do not acquire this new guard.

A successful pure projection is not migration eligibility. Initial migration must
require source acceptance in both isolated JSON modes and byte-identical canonical
projections; a disagreement is profile-dependent and must be refused. Keep decoder,
validator, registry and runtime hash/version pins as evidence. It must also refuse
any current unpublished legacy reservation, independently of a terminal plan label,
and establish all writer quiescence/no-open-change/no-unresolved-input conditions.
In JSON mode1, a legacy-valid current reservation with digit-string receipt
revisions can fail publication with `change publication differs from reservation`.
Normal writers emit numeric revisions. Diagnostics/recovery must identify this
legacy condition and use the authorized controller recovery path, not retry or
fabricated publication/launch/revision changes. No migration eligibility command
or new status/doctor path is supplied by these pure functions.

The future builder must re-derive canonical head/summary/tail and all five index
domains from validated original source, audit complete coverage, preserve raw
snapshots and verify exact canonical bytes before publication. Versioned canonical
receipt exports preserve logical contents/classification, not legacy JSON spelling.
The schema fences, durable publication/restore, whole-operation accounting and
memory/capacity prerequisites above remain mandatory; swaps remain unactivated.

### Pure team source evidence and roster archive indexes

`packaging/roster-archive.pl` provides `MercuryRosterArchive::profile`, `build` and
`audit`. These are pure functions with the canonical Perl 5.36 floor checked before
input access. They perform no filesystem I/O, locks, helpers, timers, publication,
migration eligibility decision or restoration of current authority. No command or
live consumer uses this representation yet.

`build({binding,raw,kinds,cut,limits})` accepts the exact original `team.json` octets,
an independently supplied expected project/collaboration binding, registry and
launch/receipt prefix cut. Its source ceiling is the existing 2 MiB team input
ceiling. The shared decoder rejects malformed/deep/duplicate-key JSON. An explicit
strict roster is required. The existing team normalizer and view validate the
whole legacy source, including assignment history; the accepted canonical projector
validates and projects the embedded original roster. No broader team/history scalar
grammar is rewritten. Raw unknown/human fields and whitespace remain byte-exact.

The result has `manifest`, `snapshot`, `objects`, `stats`, `team_view` and `latest`.
The view/classification are diagnostics derived from that source, not current
authority. The manifest has exact fields `schema` (1), `binding`, `source`, `cut`,
`projection`, `canonical_source_sha256` and `roots`. The source descriptor contains
`kind: team-json-v1`, raw SHA256 and byte length. The snapshot is the original raw
team byte string, never a re-encoded roster extraction. The projection contains
canonical roster head/summary/tail. The canonical digest covers complete cut-zero
`{head,tail}`; the compact selected projection alone omits earlier receipt details.
The digest is not a canonical projection of the whole team document.

All five domains use the accepted immutable index format and source-order fold:

| Domain | Key | Canonical value |
| --- | --- | --- |
| launches | Logical launch ID | `{ordinal: N}`, one-based allocation position |
| reservations | Attempt ID | Complete reservation receipt |
| publications | Attempt ID | Complete publication receipt |
| first-changes | Change ID | First reservation, retaining cross-launch retry identity |
| active-tuples | `launch_id/seat` | Last receipt-derived base (reservation) or target (publication) tuple |

Each source key/value is preserved, with no invented tuple for a launch lacking
receipts. Values are canonical UTF-8 bytes. Equal value blobs can be shared across
domains. Pages are domain-bound, at most 16 KiB, fanout at most 32, height at most
8, and obey the existing occupancy rules. At each construction level N items are
partitioned into ceil(N/32) balanced groups, earlier groups receiving the remainder.
An empty domain has an empty leaf root. A bottom-up merge sort produces stable
lexical key order; its checked `N*ceil(log2 N)+N` allowance is charged before key
and scratch arrays are allocated. The N term also charges initialization.

`audit({binding,raw,kinds,manifest,snapshot,objects,limits})` independently validates
and re-derives the source and selected projection. It compares exact expected
binding, raw hash/length/snapshot bytes, full canonical digest and selected canonical
bytes. It visits every page/value, validates global parent/range/count/height/order
relationships and exact source key/value coverage in all domains, and rejects any
unreferenced supplied object. A valid path, locally valid frontier or structurally
valid omitted/substituted tree is insufficient. A different legal tree partition
may pass audit if its complete contents and format agree. Its result has `counts`,
`stats`, `canonical_source_sha256`, `team_view` and `latest`.

The `objects` map is a detached generation witness, not the entire retained store.
Rejecting extra witness objects grants no GC or deletion of previous generations.
Successful audit does not change logical team/roster/assignment revisions, counters,
current/superseded classification or assignment epoch, and grants no action authority.

The exact limit record has `schema: 1` and twelve nonnegative integer fields,
each at most 2,147,483,647: `source_bytes`, `source_rows`, `entries`, `key_bytes`,
`value_bytes`, `comparisons`, `pages`, `objects`, `store_bytes`, `emit_bytes`,
`value_reads`, `read_bytes`. Unsupported/missing/extra fields refuse. Source bytes,
distinct objects and retained blob bytes are capacity ceilings/high-water values;
the other fields are cumulative work allowances. `stats` has the same twelve
fields without `schema`. Audit preflights raw/snapshot and supplied object count/
bytes before decoding or cloning. Construction checks retained capacity before
adding a blob. No partial candidate is returned on any failure.

`profile({source_bytes,source_rows})` is the one documented component allowance
helper. Its source-row argument bounds launches + receipts + known identities +
team history rows. It derives all fields with checked arithmetic; oversized bounds
refuse `profile-range`, with no suggestion that retrying identical input will help.
It supplies a conservative component work envelope, not a qualified runtime,
memory or disk operating profile. The caller may reduce fields to the enclosing
operation's remaining allowance. It must not refresh allowances after failure or
at a domain/phase/nested reread; a failed call terminates that enclosing attempt.
The implementation also refuses nested archive operations within a metered call.

Accounting includes a source-model traversal envelope, including history-by-known
membership work, and metered cloning/encoding/decoding inside the accepted model.
Before encoding or cloning, a bounded recursive walk charges nodes and hash sorts
and reserves a conservative byte envelope (up to 24 bytes per character plus JSON
structure). `emit_bytes` is this reserved upper bound, not an observed output size;
`read_bytes` includes clone envelopes as well as each actual parse/hash/value
comparison input. These reservations are never refunded. The registry is also
measured before validators traverse it. Source-derived map entries and every leaf
entry are charged, including replacements/deduplicated values. Page totals span
all five domains; audit value reads count every reference. Decoder/deadline exception
identity propagates and dynamically scoped meters are restored even on failure.
Inputs remain unchanged; no cache or candidate validity survives between calls.

Archive decoding explicitly uses `MercuryChange::decode_uncached(RAW)`, which
requires exactly one argument and calls the same shared grammar/duplicate/depth
parser without consulting or modifying an ambient decode cache. Both the source
and every index page are freshly parsed even inside an existing or nested
`decode_scope`. Archive calls cannot trigger hidden cache hashing, freeze/thaw or
retention outside their accounting. Ordinary `decode`, `decode_scope` and
`fresh_decode_scope` retain their existing behavior. The caller's cache remains
intact after archive success or failure; original decoder exceptions propagate.

The archive test wrapper also runs `roster-archive-meter.py`. Its reviewed surface
catalog covers the seven source modules loaded at the pure boundary: archive,
frontier, roster, index, team model, shared decoder and input transport. It checks
imports, requires, constructors, captured function references, qualified calls,
the explicit uncached route and five exact existing eval exceptions. Alternate
JSON function APIs/dynamic encoder capture, new dependencies or calls, and new or
changed eval blocks require renewed review. Token counting precedes whitespace
normalization, so `return eval` and string eval cannot disappear from the check.
The existing registry loader and non-archive transport evals remain explicit
exceptions; their presence does not authorize calling them inside archive work.

This is a conservative maintenance barrier, not a full Perl parser or a proof of
every possible dynamic call path. Update the catalog only after reviewing the new
path's metering/exception behavior, with a failing control; do not regenerate it
blindly to clear a test. Fourteen source fault controls exercise the guard, while
executable tests check fresh parsing, zero hidden serialization, unchanged results
and accounting, and preservation of prewarmed caller caches across ordinary/nested
scopes and budget failure. Explicit shared meter hooks remain a possible future
refactor; no broader backend compatibility is implied by the catalog.

This materializing component bounds its admitted work/allocation envelopes; it is
not a streaming builder or whole-process memory enforcer. The owner still needs
qualified aggregate time/memory limits for itself and helpers, finite storage and
temporary-file bounds, and executable lossless recovery. Initial migration still
requires both-mode source acceptance and complete interpretation agreement,
no current unpublished legacy reservation, and every quiescence/fence/publication
gate. Whole-team history projection/compaction, bounded transitions and arbitrary
cold lookup differentials remain separate prerequisites before storage activation.
All earlier S4/S5 and aggregate admission-budget carries remain; swaps stay disabled.
# Project format preparation guards

The shared `MercuryProjectFormat::assert_legacy` guard refuses legacy authority
access when `state/authority-format.json`, `state/authority/`, or the project
record header `authority_format:` is present. Any declaration reserves the format;
unknown, empty, linked or incomplete markers do not permit legacy fallback. No
root format, migration or swap activation is implemented by this guard.

The central bound-exec, team-lock-exec, team and workflow helpers check before
default creation or early return and recheck under the authority lock before
effects, including inherited descriptors and newly created state directories.
`bound-exec --try` remains a nonblocking refusal when the lock is busy. A refusal
does not authorize a fallback that skips the guard. Legacy projects without
format declarations retain their existing authority representation.

Each helper and the shell collaboration resolver bind the selected directory to
its physical path once at entry. Linked homes, home roots and collaboration
aliases remain usable; an ordinary missing suffix is resolved without creation.
Dangling links, loops and inspection errors refuse. The shared directory resolver
also binds the record CLI's parent directory, never the record file itself.
The guard receives that physical context unchanged for the locked recheck, so
retargeting the original alias cannot redirect authority and a link substituted
into the physical path refuses. Links inside the project (state, project.md or
format anchors) remain refusals. All four helpers report format refusals as exit
2; inherited-lock exit 1 still means only that the descriptor cannot be reused.
Exec helpers do not rewrite arbitrary child arguments or explicit environment
bindings; cooperating shell writers use the resolved COLLAB and reentry checks.

Selected project identity is an explicit check, separate from neutral directory
resolution. `assert_project` shares a fresh bounded header between format and
identity checks. The physical leaf supplies the ID; any explicit argument,
nonempty MERCURY_PROJECT_ID or declared record project_id must agree. A modern
project/mercury-project record must declare its ID. Legacy headers without an ID
and missing new-project records add no assertion; other semantic, layout, actor
and bootstrap checks still apply. Conflicts return exit 2 without relabelling
bindings or stored records. The finite live-input leaf uses its existing
not-delivered exit 5 for identity/format refusal; mercury-live maps that to 6.
These refusals do not send a key or imply publication/uncertain delivery.
Stale environment refusals name the disagreeing IDs
and direct the session to restart Mercury to rebind.

The four central helpers use this check before defaults and again under their
authority lock. Each such check reads the header once; the precheck is not cached
across lock acquisition. The selected shell bridge and public team/workflow/agent
wrappers use the same rule. Neutral resolver use and legacy whoami retain their
existing behavior. A fresh launch selects its context independently: activation
calls clear inherited project/actor bindings, and team calls pass the selected ID
explicitly. Bound commands never clear a conflicting ID.

The eight live/input/plan/history shell adapters pass the empty optional expected
ID to their existing helper. Each helper derives and checks the physical ID with
the same predicate, including the original environment before canonical-child
sanitization. These direct CLIs require physical COLLAB; shell resolution binds
aliases once, and no helper resolves a substituted path beneath an inherited
lock. Delivery and key entry check before store/default creation and freshly under
their team lock. Delivery preserves a verified inherited EX description rather
than reopening SH against it. Key input and archive still refuse inherited locks.
History checks before reading and never acquires a team lock beneath a plan lock;
its unlocked diagnostic result is not admission. Archive checks even an empty
bulk enumeration, and each plan checks before opening a store and again under EX
inside the existing admission deadline, before component work.

Automatic callers report identity/format refusal after the child releases its
team lock. A caller with an inherited team descriptor leaves reporting to the
outer watcher. Advisory status lives outside project authority under
`$HOME/.cache/mercury/project-notices/`, keyed by the physical collaboration path.
One bounded JSON notice replaces the prior notice: identical reason/launch is
deduplicated, and changed reasons in the same launch are recorded at most once
per minute. The record is at most 4096 bytes; the message is at most 500 ASCII
characters. No append-only notice history grows. The panel and doctor read it
without creating state, label it as the last automatic refusal, and show the
restart remedy. A different explicit launch hides the old launch's notice.
Missing/unsafe/unwritable diagnostic storage never changes a refusal into success.
Diagnostic content is not project authority, a retry grant, or input publication.

Other direct leaves and the remaining input storage/runtime paths still require
explicit qualification. The additional store/reader checks below do not certify the complete
aggregate work profile. In particular, the legacy lock wait, canonical inspection
and finite key-client limits are not one end-to-end input deadline. No fresh timer,
production timeout increase or historical ID migration is introduced.

Identity resolution and the guard share `packaging/project-record.pl` for lexical
header interpretation: first C-whitespace-only line ends the header, keys are
unique lowercase letters/digits/underscores, control bytes in header lines are
refused, and the header is limited to 65,536 bytes. CRLF and BOM are not normalized.
The human brief is not parsed or subject to that header bound. A missing record
may be a new project; a malformed existing header is an error, never an absent
declaration. Semantic identity and action admission remain separate checks.
Malformed records retain a validation reason on standard output for diagnostic
callers. Doctor reports the invalid record and continues inspecting other records
and registry warnings; it does not use partial fields from a malformed header.

This is a minimum-generation guard for cooperative callers. Root activation still
requires complete reader/writer qualification and exclusion of incompatible older
executables; an older executable cannot be made aware by adding a marker. These
central integrations do not qualify every lifecycle, input, archive or launcher
path. No installed update or project conversion happens automatically.

### Filesystem stores and observational readers

Change-store constructors validate the physical selected project and original
`MERCURY_PROJECT_ID` before default creation and after their existing team-lock
acquisition. Borrowed contexts must retain the real team SH/EX lock, which excludes
a conforming converter taking team EX. A component-only descriptor is not such a
context. The check never reacquires or upgrades a lock and starts no new deadline.
Pure model validation, decoding and provenance construction remain filesystem-free.

Agent status/list use the validated store identity. History inspection reports
project identity/format refusal as unavailable, never as empty history or start
permission. Panel snapshots discard all partially collected state on a late
refusal. Input observation performs its project checks inside its existing
one-second/inherited deadline and returns unavailable, observation-only and
nondurable on refusal. These unlocked diagnostics are not authority snapshots.
The roster-ID wrapper delegates optional ID selection to the canonical team
reader; an alias basename is not an expected project identity.

### Input storage team ownership

The internal file-store boundary checks project identity/format before component
effects. A standalone queue with no declared team context opens existing
state/team.lock, takes SH before queue EX, and checks the project again under SH.
It never creates or repairs state/team.lock. SH stays private through publication,
durability and component cleanup. Creating entry may create its persistent queue
lock only after admission; existing-only entry never initializes missing state.

Owned queue entry requires that the trusted caller hold no workflow, plan or
component lock. The storage registry detects its own opening/active frames, not
arbitrary process-wide flock ownership. There is no shipped owned-mode producer;
the source tripwire prevents new literal imports/callers without review. A future
caller must prove that entry precedes every inner lock. Holding workflow and then
requesting team can cycle with a team-EX finalizer waiting for workflow; a deadline
limits this misuse but does not make the order valid.

A caller already holding team EX must offer that verified borrowed context. An
undisclosed EX on another description in the same process makes an owned queue's
SH wait on its own caller. This misuse expires with the generic storage-deadline
reason and no component effects; the boundary cannot distinguish it from external
contention without known-lock provenance. Correct the caller instead of retrying
the same self-exclusion. No global lock detector is supplied.

Ledger and explicitly borrowed queue contexts require verified team EX. A nested
queue reuses its registered ledger's exact retained handle, physical binding and
minimum deadline. No lock upgrade, downgrade or separate SH acquisition occurs.
Each borrowed common boundary performs one fresh locked project check: a nested
queue retains its parent's check and adds only its own borrowed-EX check, without
the standalone owned precheck. Existing outer checks are retained. No header read
is added to low-level context/path validation.

Raw borrowed SH and missing/invalid declared descriptors refuse without falling
back to owned mode. A nonempty MERCURY_TEAM_LOCK_FD must name the exact offered EX
descriptor; a bare owned entry refuses it. Retained maintenance/recovery/execution
own team acquisition and reject inherited team descriptors before waiting. Their
precheck runs within the current retained deadline, followed by existing locked
checks. Opening registration rejects raw open_locked calls, recursion, forked
contexts, queue-to-ledger order and two simultaneous queues. Closed/escaped or
changed contexts cannot be used as authority. These are trusted in-process helper
contracts, not capabilities against arbitrary Perl descriptor manipulation.

Callbacks and codecs must not fork a child that continues without exec while a
storage context is live. PID checks reject use of inherited contexts; they do not
close inherited file descriptions. A non-exec child can retain team and component
locks after the parent's boundary returns and after its deadline expires. This
boundary provides no atfork cleanup or descendant-lifetime budget. A future
reviewed child integration must close every inherited storage/team description
in the child before other work, without unlocking the shared descriptions still
owned by the parent, and must own and reap descendants within the enclosing
episode budget. Successful exec closes the current helper's close-on-exec
descriptions, but does not bound time before exec or authorize child/helper work
under these locks. The fork/exec fixture records this lifetime restriction; it
does not claim automatic cleanup of unsupported children.

The absolute storage deadline is the minimum of requested, entry plus three
seconds, enclosing alarm and registered parent. Project/header reads and team
waits consume that budget. Busy-team refusal occurs before component effects and
is non-published; a later retry can succeed after the holder releases. No new
retry loop or timeout is added to a caller. Publication uncertainty, ancestor
poisoning, CAS/stage ownership and durability handling remain in the same boundary.
Errors after a possible rename stay uncertain, including cleanup errors. A later
failure of an admitted creating operation can leave its legitimate persistent
lock; this is not the read-only agent-change admission's no-effects guarantee.

Flock supplies no fairness guarantee. Continuous overlapping SH holders can delay
team EX beyond its caller's deadline. Conversion rollout must provide and qualify
a bounded admission/drain policy before enabling owned producers; the three-second
operation cap alone does not prove bounded converter latency. No conversion intent
format, root publication or live producer is introduced by this storage boundary.
The queue writers remain disconnected. Root conversion, full caller/cost
qualification and swap activation remain pending.

### Daemon plan-check outcomes

`phase_walker_tick` returns zero to keep the long-lived watcher running. That
return value is not a receipt that reconciliation ran, changed state, or
completed successfully. Disabled automation, absent or terminal plans and other
preflight gates can return without invoking the mutation child. The actual
`plan-tick` child propagates admission refusal as status 2; a busy plan lock
returns 75. Neither is converted into successful reconciliation by the wrapper.

For ordinary child failures the wrapper emits `walker-refused`, including the
plan, child status and a bounded, sanitized reason, after its child exits and
releases its team/plan locks. The tested daemon has no inherited team descriptor;
a separately retained ancestor description is not qualified by this check.
The dispatch outcome is `blocked`. Identical observed
failures coalesce for up to a minute; changed observations report immediately,
and a zero child exit clears the previous coalescing key. This reporting does
not authorize a retry or attest to plan progress. Successful plan transitions
have their own state and event records. Project identity/format refusals use the
separate project notice path. Logging and notices are advisory and best effort;
their absence is not evidence of successful work or permission to proceed.

A refusal also is not a rollback receipt. Outer or inherited admission refusal
occurs before the tested child's plan writes, but once admission succeeds,
roster refresh precedes acquisition of the plan lock. A busy plan lock can
therefore leave an updated roster cache. Earlier successful ticks retain their
published state when a later tick is refused. Consumers must preserve those
effects and distinguish admission refusal from a later failure; the wrapper's
zero result cannot establish an untouched compound operation.

`mercury-walker-outcome.test.sh` exercises the actual wrapper and watch loop with
active plans, both admission entries, idle paths, plan contention and unavailable
diagnostic storage, in both JSON modes. Disposable fault hooks run after real
admission and SH acquisition; they qualify result handling, not a production
denial writer. Suppressed-diagnostic and success-label mutations are rejected.
The tests retain normal helper checks and inspect lock release before logging,
coalescing, recovery and earlier plan effects. They establish no retained
admission epoch, whole-command lifetime bound, whole-family quiescence or
controller recovery authority. These remain activation prerequisites.

### Optional recall in task briefs

Task recording continues when optional memory recall fails. Both the current
brief and its archived copy include `recall_status` and `recall_exit_status`:

| Status | Meaning | Exit status |
| --- | --- | --- |
| `ready` | The helper completed and its final output line names a readable regular packet. | `0` |
| `disabled` | Recall is disabled by configuration. | empty |
| `summary-pending` | There is no substantive summary to query. | empty |
| `unavailable` | The executable is absent, or the helper returned no readable regular packet. | empty when skipped, otherwise `0` |
| `failed` | The recall helper or its output pipeline failed. | nonzero |

Only `ready` supplies `recall_packet` and adds that path to Required Reads.
Failure and unavailability also produce a plain-language note in the brief.
Helper stderr is not copied into task context. Both pipeline statuses are
preserved even if a sourcing caller disabled pipefail; the helper's failure
takes precedence over an output-filter failure. This retains the streaming
last-line interface and the explicit home and collaboration bindings.

The status describes preparation of optional context, not admission to write
the task or permission to retry. A helper may have created files before it
failed; those files remain, but its output is not promoted to a required-read
reference. Task directories created earlier and previously published briefs
also remain. The caller must satisfy its own applicable admission rules; this
degradation path supplies no exception to a future denial gate. A readable
packet is not a credential, a durable publication proof or a guarantee that it
will still exist when read. No cleanup, rollback or new retry loop is added.


## Retained-lifetime shell boundary (inactive)

A future retained-admission lifetime writer and its descriptor pair must never
be owned or forwarded by shell orchestration. An external helper changing
FD_CLOEXEC changes only its own descriptor flags; it cannot repair the flags in
a Bash parent. The existing legacy `MERCURY_TEAM_LOCK_FD` alone is not a retained
admission capability. Its current runtime behavior is unchanged.

`MERCURY_TEAM_LIFETIME_FD` is reserved only as a source-review tripwire for a future
writer marker. No runtime reader, writer, environment API or retention service is
implemented by this reservation. `project-boundaries.py` rejects that literal
marker in shell sources under `bin/`, `packaging/` and `templates/`, and root `.sh`
files. It recognizes shell shebangs and `.sh` files, conservatively including
literal mentions in comments. It does not interpret shell syntax, detect computed
names, prove numeric descriptor custody, or qualify a caller that avoids the
marker. Native source and documentation mentions do not enable a service.

A retained native helper must keep lifetime custody in a reviewed native entry,
set close-on-exec defaults before uncontrolled code or spawns, and transfer the
validated pair only to an intended native receiver. That receiver must restore
those defaults before further spawns. Perl normally marks new descriptors above
`$^F` (default 2) close-on-exec; inherited descriptors and an intentional exec
transfer still require explicit flag handling. Do not rely on a child helper to
change a shell parent's flags or on a copied environment marker as live authority.

Shell orchestration must use independently admitted native operation boundaries
or stay outside supported retained admission. A whole-shell supervisor is not
qualified by waiting only for the shell parent: descendants, descriptor custody,
partial effects, uncertain outcomes and their original budgets need separate
proof. A later helper refusal does not roll back an earlier completed step.
Non-exec forks, pre-exec windows, unknown descendants and newly opened team locks
remain outside any inference based solely on close-on-exec or lifetime EOF.
Actual controller EX, live registration and exact authority checks remain required.

`mercury-retention-shell-boundary.test.sh` checks the literal guard and runs actual
bound-exec/Bash/Perl controls in disposable projects. It demonstrates inherited and
shell-opened descriptors surviving an external child's fcntl changes, Perl's new
pipe defaults, explicit close-on-exec before an unrelated shell, and intentional
transfer to a native receiver. It does not implement production lifetime custody,
whole-family drainage, singleton ownership, RPC/receipt reconciliation or a
stuck-holder recovery endpoint. All retention, caller, root/C2 and resource gates
remain prerequisites; swaps and persistent denial writers stay disabled.

## Disconnected static retention client

The native development sources under `packaging/native/` provide a freestanding
Linux x86-64 executable and an in-memory validation-frame/deadline core. They
introduce no launcher, live-service or swap-controller route. The normal native
entry reads no input or environment and silently exits2 (unavailable); there is
no argument or test flag that grants admission. Matching decoded replies remain
data until actual live owner/channel/receiver custody is implemented and reviewed.

`build-retention-client.py` is an explicit development tool. It uses an existing
GNU toolchain, links no libc/startup/interpreter, rejects runtime ELF dependencies
and undefined symbols, and requires two byte-identical builds from independent
frozen source copies. Output is new and outside the source/installed tree, with
source/toolchain/recipe/target/hash evidence. It never installs tools or runs from
launch/update/status/swap paths. Native payload selection, inventory and consumer
delivery require later integration; the current exporter still copies classified
files. Source presence and a development build are not native capability claims.

The fixed256-byte profile checks seven opaque context identifiers, exact reply
echoes and min(original end, requested end, entry+1second), with saturating
arithmetic and clock-regression/expiry refusal. It has no implicit admission,
registration, lock, reserve/release, child, command, filesystem or publication
operation. The1s/10s/3s runtime budgets and truthful uncertain-effect rules remain.

`mercury-retention-native.test.sh` tests the compiled disconnected body, framing,
memory primitives, artifact refusals, source copies/reproducibility and actual
post-exec syscall behavior on its Linux x86-64 development profile. Other targets
are reported unqualified, not validated through an emulator or dynamic fallback.
This does not qualify service/preparer/keeper runtimes, descriptor custody,
partial I/O, code approval/root/C2, funded resources or native installation.
Swaps and persistent denial writers remain disabled.

## Disconnected native clock and exchange

The native helper now links a raw Linux x86-64 CLOCK_MONOTONIC read and a bounded
one-shot byte exchange over a caller-owned nonblocking, close-on-exec AF_UNIX
stream. Its normal entry still exits2 without calling either helper. No socket
discovery/connect, live custody, authority or installed capability is introduced.
Shape checks are not proof of exclusive ownership or grant provenance.

The exchange copies the validated request, sends with DONTWAIT/NOSIGNAL, shuts
down its write half, and requires exactly256 reply bytes followed by EOF before
the existing min(original end, requested end, entry+1second). It checks direct
kernel time at loops and completion and recomputes only the remaining ppoll wait.
Truncation/ancillary data, extra/short replies, wrong echoes/status, clock failures
and expiry refuse. The caller retains final close and uncertain-effect recovery.
Attempted sends and actual byte counts remain recorded on all later failures;
completion is a framed exchange, never admission. No channel reuse or new grant
is inferred from a timeout. Kernel scheduling/stalls are not bounded by this loop.

`packaging/native/README.md` specifies stable, nonoverlapping output storage and
the asymmetric version fields: request offset12 is version1 for fixed validation;
reply offset12 is status, with version in MRCR0001. These clarify unchanged bytes.
The native I/O suite exercises real owned fixture channels, direct syscall clock
tracing, denied clocks, backpressure, partial replies, EOF/deadline rules and
ancillary rejection without descriptor leaks. It does not establish every partial
send/interruption schedule or qualify a live receiver. Owner/service/resource,
controller/root/C2, recovery, payload delivery and activation gates remain open;
swaps and persistent denial writers stay disabled.

## Native broker inheritance fixtures

The broker-fork development suite compiles a separate syscall-only test body;
the normal native client still has no broker, child or live channel route. The
fixture compares queued descriptor cleanup with and without retaining another
job's receiving endpoint across a fork. It observes actual pipe EOF, SH release,
stopped-child descriptor inventories, control-rights disposal/truncation and
exec-by-descriptor of the unavailable image with unchanged shared offset.

Byte-only control is a sender contract, not a kernel ban on queued SCM_RIGHTS.
Every received control descriptor must be closed before refusal. An unread queue
can remain alive through a stopped inheritor even after the broker closes its
copy. A shared immutable image must not become a flock/OFD-lock or offset carrier.
The fixture uses one thread and close-once bookkeeping; CLOEXEC cannot prevent
fork inheritance. Fixture command/schema inputs and bounded descriptor masks
remain test oracles. Real startup/custody, resource/accounting, original launch
deadline, wire/recovery adapters and full native trace qualification remain
required. No installed payload, runtime route or swap activation is added.

## Disconnected broker FD inventory

A broker-only native primitive now enumerates the complete current-process FD
set through fixed `/proc/self/fd`, with procfs-type and bounded record checks.
It accepts exactly two or four expected descriptors, accounts its temporary
scanner separately and refuses unexpected high FDs even when a lowered process
limit leaves them open. No limit-based sweep, path override or fallback is used.
The fork fixture calls it before startup/A/B forks, except its explicit weak B
control. Low64 masks remain diagnostics, not acceptance. Independent observations
now cover both stopped children before scrubbing.

A trusted correct proc view and exclusive single-thread FD table remain caller
prerequisites; filesystem magic and numeric equality cannot prove custody, role
identity or authority. Explicit role slots may be0/1/2, so later code must not
write diagnostics to assumed stdio. All checks retain the original operation's
min(end,start+1second), use raw clocks and at most eight directory-read attempts,
and check time after scanner cleanup before success. A close failure records
uncertainty and refuses; unexpected descriptors are never repaired or closed.
This work bound cannot bound kernel/scheduler stalls.

The helper is excluded from the normal client build. The installed runtime is
unchanged; no native payload, broker service or agent-swap route is activated.
Tests use isolated native fixtures and owned-child fault/trace schedules. Real
proc-view/startup/custody, fixed accounting, wire and recovery adapters, the whole
original launch deadline and controller/root/C2 gates remain open. Swaps and
persistent denial writers stay disabled.

## Disconnected per-job launch timing

The launch-timing development suite builds separate native broker/stub/client
entries and a codec probe; the normal client recipe/image stays unavailable and
unchanged. A fixture-only384-byte immutable job envelope and448-byte packet profile
carry original clocks and bounded phase records. The accepted helper exchange
receives the original job start after exec, so a new process or an older broker
cannot reset that job's one-second cap.

The fixture observes real fork, scrub/copy barriers, typed four-role transfer,
cycle-safe descriptor normalization, exec, request/reply/EOF and final collection.
It retains partial effects on expiry, forbids attachments before all barriers,
and gives exact-job COLLECT a cleanup-only post-expiry path. Unresolved cleanup
stops further receive/dispatch rather than consuming a queued next sequence.
Known rights close once; uninterpretable control data and uncertain closes end
that owned fixture process. No diagnostic stdout/stderr assumption is permitted.

Independent trace schedules and untraced timings are distinct evidence. Synthetic
short packet-send results and malformed kernel control buffers are fault injection;
first execution is not a universal cold-cache guarantee, and clock/syscall pairs
are not atomic. Python identity/registration/funding inputs remain test oracles.
No installed command, native payload or live service/authority route is added.
Production startup/custody/resource/wire/recovery/root/controller/entry audit,
full live launch timing and activation remain gates; swaps and persistent denial
writers stay disabled.

The separate launch-timing test entry now audits its own exact four-descriptor
set under the original job deadline before changing descriptor flags or sending
a validation request. Direct-entry extra-descriptor and inspection-failure tests
cover this check; its proc view/table prerequisites and lack of custody authority
remain explicit. The normal native client/installed route is unchanged. Fixture
exit codes do not identify a unique failure stage. COLLECT is forced kill/reap;
self-exit evidence must precede it, and does not follow merely from collection.

## Disconnected initial native startup

The startup development suite adds separate test-only owner/broker entries with
a fixed initial-stack ABI, bounded public argv context and a byte-only startup
profile. A clean owner consumes one startup entitlement, audits two then four
descriptors, forks once, closes its parent copies and retains one control role.
The child normalizes three roles before exec; the broker audits the two survivors
before READY. Post-keeper reentry and broker death never authorize replacement.
Original startup/cleanup ends survive exec; faults retain actual partial effects,
including an already-created child when exec is denied and unresolved collection.

The harness provides clean origin, selected image identity and funding as explicit
test oracles. The512-character context is public and forgeable, not an admission
credential. Zero-rights control discipline does not prevent an erroneous sender
from retaining resources in a stopped receiver's queue. Tests separately observe
queued holds, installed-rights disposal, native exit and outer harness cleanup.
No installed route, service connection, native job dispatch, grant settlement or
production origin/custody guarantee follows from these results. The normal client
image/recipe remain unavailable and unchanged. Live integration and activation
gates remain open; swaps and persistent denial writers stay disabled.

The startup fixture requires the terminal control tail to be EOF after collecting
its sole peer, so duplicate REPORT packets cannot pass as clean completion. This
is a closed-fixture invariant, not an EOF-based grant or quiescence rule.

## Disconnected native startup-to-job composition

The integration development suite shares the accepted native startup/job bodies
and runs a fixed two-job owner/broker program. Post-READY directory acquisition,
relative keeper/worker opens, immutable inputs, direct four-role attachments,
native validation peer decisions and original per-job clocks are now exercised
together. A separate joined CHILD_HANDLE receipt carries a pidfd for the
broker's own unreaped child. Closing that local handle and the OFFER reference,
then auditing the exact two-role broker table, precedes CLOSED. The owner polls
the received handle for exit; only the broker performs child collection.

Native SIGCHLD disposition checks, PIDFS shape and receipt-time signal-zero are
prerequisite checks, not peer/job authority. Unknown control layout, missing
barriers or unresolved cleanup stop dispatch. Lifetime EOF, matching replies,
exit readability and actual wait collection remain distinct observations.
Cleanup never renews action time; late status0 is preserved beside timeout.
The harness separately records orphan recovery and uses a disposable directory,
selected images and fixture registration as explicit oracles. The old entries
and packet kinds retain their contracts.

This adds no installed route or payload, live origin/service/registration/root
adapter, durable capacity or activation. The normal native image and recipe
remain unchanged and unavailable. The qualified set is empty; agent swaps and
persistent denial writers stay disabled.


The disconnected native concurrency test adds no installed command. Its fixed
three attempt records and two child slots exercise overlapping jobs and slot
reuse while retaining consumed history. Shared helpers preserve the older
sequential launch/receipt contracts. Every job keeps its original deadline;
capacity refusal creates no child or owner attachment resources. Registration
is a fixture oracle. The scheduler removes observed level-triggered roles and
records no-action turns separately, with measured descriptor ceilings.

A post-TERMINAL lifetime read returning EAGAIN remains unresolved outcome4;
collection, EOF and private keeper retention do not establish grant settlement.
The finite test does not qualify production concurrency or durable authority,
and does not provide a history-retention policy or runtime adapter. The normal
native entry remains unchanged and unavailable; no installation, swap activation
or persistent denial writer is added.

### Registration fixture boundary

The disconnected registration fixture under `tests/` is a development-only
single-writer native registry experiment. Its one-use MRTC/MRTD closing listener,
fixture grants, schedule gates and Python controller are not installed command
entry points or authority adapters. The normal native client remains unavailable.
The fixture demonstrates closing versus registration and existing validation while
an owned controller waits for actual EX; it performs no root publication or swap.
Retirement of known runtime handles is not durable settlement or an attempt refund.
A first interloper can consume the one-use connection, yielding unavailable rather
than a retry. No ready switch, direct invocation, matching public context or test
success enables live admission, denial writers or the agent-change start command.

### Native controller fixture boundary

The separate controller development fixture adds a fixed native child and private
descriptor transfer under its already selected broker image. It adds no command
entry, listener, service discovery or installed payload. MRCB bootstrap records,
native MRTC/MRTD closing exchange and exact-PID collection are test construction
contracts. Public context, equal inodes and matching replies do not establish
initial authority, an independently opened lock description or durable settlement.
The fixture checks actual EX and records late effects and unknown cleanup without
performing any root operation. Its original action and enclosing ends never renew.
The normal native entry remains unavailable. Production custody, history retention,
root/C2 qualification, installation and swap activation remain separate gates.
