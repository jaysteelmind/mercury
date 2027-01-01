<!-- 2026-10-14 — protocol_version: 1: updates never execute development suites. -->
<!-- 2026-09-24 — protocol_version: 1: returning-project task authorization and receipts -->
<!-- 2026-09-23 — protocol_version: 1: single-agent operational assignment -->
<!-- 2026-09-23 — protocol_version: 1: dashboard repository release status -->
<!-- 2026-09-23 — protocol_version: 1: shutdown fallback and confirmed interruption -->
<!-- 2026-09-21 — protocol_version: 1: verified update session shutdown -->
<!-- 2026-09-21 — protocol_version: 1: competition and persistent team roles -->
<!-- 2026-09-21 — protocol_version: 1: free-form optional onboarding context -->
<!-- 2026-09-21 — protocol_version: 1: creation wording and investigation files -->
<!-- 2026-09-21 — protocol_version: 1: registration form -->
<!-- 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric project menu. -->
<!-- 2026-09-19 — protocol_version: 1: canonical state docs and portable upgrade checks -->
<!-- 2026-09-19 — protocol_version: 1: update alias -->
<!-- 2026-09-18 — protocol_version: 1: migration size accounting -->
<!-- 2026-09-18 — protocol_version: 1: default-v2 initialization and home targeting -->
<!-- 2026-09-18T21:22:00-05:00 — protocol_version: 1: operational v2 home requirement -->
<!-- 2026-09-18T20:26:51-05:00 — protocol_version: 1: new-project legacy retirement -->
<!-- 2026-09-18T19:13:35-05:00 — protocol_version: 1: canonical repository binding -->
<!-- 2026-09-18T18:20:56-05:00 — protocol_version: 1: F1 export-compatible wording -->
<!-- 2026-09-18 — protocol_version: 1: one default home -->
<!-- 2026-09-18 — protocol_version: 1: S6a source-home update and refresh -->
<!-- 2026-09-18 — protocol_version: 1: S5 review F-A/F-B and N1/N2/N3/N6 -->
<!-- 2026-09-18T14:40:50-05:00 — protocol_version: 1: S5 portability workflow -->
<!-- 2026-09-18T14:26:56-05:00 — protocol_version: 1: Operator-directed Mercury engineering roles -->
<!-- 2026-09-09T19:03:27-05:00 — protocol_version: 1 -->
<!-- Revised at 2026-09-09T19:30:55-05:00; protocol_version: 1 -->
<!-- 2026-09-11T14:14:18-0500 — protocol_version: 1: S2 project identity + location legend -->
# Mercury Workspace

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


Generic local workspace for Mercury collaboration tooling.

Locations (the binding every launch exports into the agent panes and the coordinator): REPO = `$MERCURY_REPO`
(the project repository), COLLAB = `$MERCURY_COLLAB` (the collaboration
workspace: HANDOFF.md, logs, notes, memory, locks, state), APP = `$MERCURY_APP` (the Mercury application tree
the session runs from). `MERCURY_HOME` is a legacy alias — of COLLAB in a legacy home, of the home ROOT in a v2
home; docs and tools anchor paths on the three names above, never on it.

When you reopen a project, both agents first read its saved context and current roles. The lead then
asks what to do next, or whether to finish the pending task; the reviewer waits. Once you give a task,
review handoffs run automatically and missed deliveries retry until the recipient acknowledges them.
Blank prompts and routine log updates do not wake the other agent. Tasks ask before resuming after a
restart by default; explicit permission to continue a particular task across restarts can be saved.

## Optional cloud archive

An administrator can enroll this machine's existing audit and legacy telemetry stores for
automatic cloud backup. `mercury cloud status` shows the destination and upload progress;
`mercury cloud pause` and `mercury cloud resume` control the background worker. Enrolled Linux
machines keep their worker current when a Mercury update activates. Enrollment, credentials
and upload checkpoints survive updates. Ordinary updates do not enroll machines. See the
application's `packaging/cloud/README.md` for setup, data scope and verified restore.

## Skills

Press **s** in the management pane with no row selected (Esc clears selection).
Use **p** for project skills, **g** for global skills and **q** to return. Browse includes
pending proposals. Review shows the draft before approval. Create and Edit accept full
Markdown ending with a single dot on its own line. Skills require Python 3 and a ready v2 project.

In a terminal, `mercury skills manage` opens the same menu. Outside a session, commands
default to the Mercury project. Choose another with `mercury skills --project-id orchard list`.
Within a session the active binding is fixed. Writes default to project scope. For example,

```sh
printf '%s\n' 'Run the build before a release' 'Use make check.' | mercury skills propose release-check
mercury skills review release-check
mercury skills approve release-check CODE
mercury skills index
mercury skills show release-check
mercury skills promote release-check
mercury skills disable release-check --global
mercury skills history release-check
mercury skills rollback release-check 1
```

Replace CODE with the code displayed by review. Reject a proposal with
`mercury skills reject NAME`. Stale proposals must be rejected and resubmitted.
Operators may also create and edit directly using `create NAME` or `edit NAME` with Markdown
on standard input (up to 64 KiB UTF-8). Use lowercase letters, digits and hyphens for names,
begin with a letter, and keep to 48 characters. The first line summarizes the skill.
Use `enable` to reactivate a disabled entry. Promotion copies to a new global name matching
the project skill and keeps the original project override. It cannot overwrite global history.

Global skills live under `$MERCURY_HOME/skills/NAME/SKILL.md` and project skills under
`$MERCURY_COLLAB/skills/NAME/SKILL.md`. The index shows enabled skills and favors the
project on name conflicts. Disabling or deleting the override reveals any enabled global.
Use an explicit scope for inspecting an inactive entry. Delete retires a skill and retains
its history for rollback. Never include secrets. Use the commands to preserve revision
metadata. Agent approval restrictions use the Mercury session identity and rely on
cooperative agents sharing your account. Review proposals for sensitive project information
before making them global. Skills are local to this home and excluded from application exports.

## Human-only credit

Mercury serves human authors. Both agents receive a human-only credit rule on each launch:
no AI authorship, contributor credit, bylines, coauthor trailers or generated-with credit footers
in project deliverables. Legitimate human credit is preserved. Agent identifiers stay in private
collaboration records for routing, review and audit.

This changes attribution only. Authorized tasks, review handoffs and autonomous continuation keep
working; no new approval, Git identity setup or publication gate is introduced. Native Claude launches
disable commit/PR attribution, while Codex receives the rule in its composed instructions. Startup
prompts also carry it for resumed sessions and older project documents. Personal settings are preserved.

## Development ownership of the Mercury application
As directed by the Operator on 2026-09-18, **Codex is Mercury's main engineer** and owns development,
improvements, fixes and technical delivery. **Claude Code is the independent reviewer.** Codex has the
final decision on review findings and technical acceptance, records the rationale and verification,
and implements the resulting changes. Claude reviews rather than taking the implementation baton
unless explicitly assigned a bounded change. The Operator retains scope and permission decisions.
These roles govern development of Mercury itself; other projects using Mercury retain their own roles.
See the Mercury application role section in the resolved `$MERCURY_PROTOCOL_DOC` for the review workflow.

## Where things resolve (S3a: one shared resolver)
Every Mercury tool sources the sibling library `bin/mercury-resolve.sh` (located through its own path, symlinks
resolved) and gets the same three anchors: APP = the tree the tool runs from (`MERCURY_SOURCE_ROOT` overrides
it; never the cwd or the collab), ROOT = the Mercury home (`MERCURY_HOME` — the legacy alias — else `MERCURY_COLLAB`, else the
default), COLLAB = the selected collaboration workspace (`MERCURY_COLLAB`, else the legacy alias `MERCURY_HOME`, else the default). The one default is `$HOME/.mercury` for source and installed apps — the same rule for the launcher, the coordinator, doctor, memory, session,
plan, package, verify, init and `mercurynew`. Resolving never writes. An older legacy `collab` workspace under the home directory is left untouched; use explicit bindings to inspect or migrate it.
Running a source command uses the same home as the installed command. Engineering tests must use a disposable `HOME`. An explicit COLLAB routes a bound command
even when an inherited HOME is stale; inherited values never choose a NEW launch's project (the menu does). Every
internal delegation passes both names explicitly (the legacy alias `MERCURY_HOME=<root>` beside `MERCURY_COLLAB=<collab>`); a
launch exports HOME=<root> and COLLAB=<project collab>. The flight recorder stays unbound without an explicit
binding. Source-home operations (`mercury release`, the installer's and updater's workspace) use the explicit
HOME root, never the collab; `mercury doctor --project <name>` selects that project's collab and runtime while
the supplied root stays. Where a coordinator or plan function region is extracted and sourced without the library (the FSM
test harnesses), only an explicit binding is accepted — nothing guesses a workspace.

`mercury package compare` enumerates both trees before filtering their package payloads, so a home
with extensive retained history can take time to compare. It uses the same file selection as export:
a Git checkout includes tracked and unignored files, while a plain directory includes its present files.
For example, an ignored untracked `bin/helper` is absent from a checkout's package but present in an
ordinary filesystem copy, so comparing those trees reports a difference. This does not establish which
version is newer and never authorizes overwriting either tree.

New agent commands export `MERCURY_REPO` for the repository and `MERCURY_COLLAB` for coordination.
The former `MERCURY_PROJECT` and `MERCURY_PROJECT_BRIEF` values are no longer forwarded. Use
`mercury whoami` for the current repository and brief; the brief is the project record at
`$MERCURY_COLLAB/project.md`. Stale values inherited from a shell or tmux server are cleared.

## Projects and homes at a glance
A Mercury **home** is the root that holds Mercury's own state and every project's coordination workspace (its
collab). A fresh install creates a **v2 home** (`~/.mercury` for source and installed apps): it carries the `.mercury-home` marker, a `projects/` record tree with one directory per project
(`projects/<id>/` holds the record `project.md` plus HANDOFF.md, logs, memory, notes, state — never an app or
doc clone) and the self record `projects/mercury`. A home without the marker is a **legacy home** (the registry
file `~/.config/mercury/projects.tsv`, brief files, one collab directory per project that you name); its files are retained, but launch, registration and import require migration. Convert it only with
the explicit, journaled, reversible `mercury migrate layout`
(`--dry-run` first). Every project has an immutable **id** (a name slug for direct registration/import or named creation;
`p-<YYYYMMDD-HHMMSS>` for an unnamed creation or menu 1 import, with a collision suffix when needed).
Registration/import within a preallocated session keeps that id unchanged. Each project has its collab
`<home>/projects/<id>`, a tmux session `mercury-<id>` and a runtime `<collab>/state/live`; the display name
(`project_name`) and the repository (`repo_dir`) live in the record and are read at use time.

What a launch does in a v2 home:
- `mercury` shows the menu: `0. Register a new project`, `1. Import a project`, `2. Mercury` (the application
  itself), then the ready projects in creation order; records the menu cannot launch (provisional, needs-repo,
  archived, invalid) are listed unnumbered with the way forward.
- `0`, `1` and `mercury new [label]` allocate the new project's permanent id, record (`state: provisional`)
  and collab BEFORE the agents start (a label reserves `slug(label)`), then launch both agents and the
  coordinator bound to that collab. In that session `mercury add-project "<name>" "<repo_dir>"` (first contact)
  or `mercury import <dossier.md>` (import) finalizes THAT record in place — name, repo and state are written
  into it; nothing moves, no restart, the coordination files stay where they are. Either agent may run it; a
  second attempt is refused as already finalized. A native `--resume`/`--fork-session` is refused for such a
  launch (a new project has no prior conversation).
- `3..N+2` launch an existing project; inside a pane `mercury whoami` prints the binding, the record and its
  `record_state`.
- From any shell: `mercury add-project "<name>" "<repo_dir>"` registers a new project; `mercury add-project
  --finalize <id> "<name>" "<repo_dir>"` and `mercury import --finalize <id> <dossier.md>` complete a provisional
  record; `mercury import --dry-run <dossier.md>` prints the plan and writes nothing; `mercury doctor
  [--project <id>|mercury]` checks the home, every record and a project's runtime.
Launch, registration and import require a complete v2 home. Missing homes name the explicit
`mercury init <home>` command; legacy homes name `mercury migrate layout --dry-run`;
incomplete v2 homes name repair. These refusals write nothing and never launch child tools.
Nothing happens implicitly: no migration, id rename, install or push. `mercury new` never archives or
resets session state. Diagnostics, update/package and explicit migration/archive recovery remain available.

## Several Mercury projects in one repository
<!-- 2026-09-22 — protocol_version: 1 -->
Project identity is independent of the repository path. Register several projects against the same
checkout, either through menu **0** or directly:

```sh
mercury add-project "sample-ui" "$HOME/projects/sample"
mercury add-project "sample-mcp" "$HOME/projects/sample"
mercury add-project "sample memory" "$HOME/projects/sample"
```

Each has its own project id, brief, history, memory, team roles, native-conversation ledger and tmux
session. The projects can run together. Their repository files and Git checkout are shared; Mercury
does not create separate working copies or branches. Renaming or deleting one project's Mercury
history leaves the repository and the other projects' histories intact.

Registration, INJECT finalization, import and `mercury project set <id> repo <path>` all accept shared
paths, including symlink aliases. Doctor and migration do not warn about sharing. Project ids still
must be unique, and repositories must exist outside Mercury's collaboration tree.

## Project records and the layout boundary (S3b)
A home that carries the `.mercury-home` marker is a **v2 home**: its projects are directories `projects/<id>/`
each holding ONE record, `project.md` — a strict header (`protocol_version`, `record`, `project_id` = the
directory name, `project_name`, `state`, `repo_dir`, `created`, ...) read by one parser that never looks past
the first blank line, followed by the editable brief. The menu lists the valid active records in `created`
order (3..N+2; ties by id); directories without a record (session archives, interrupted claims) are skipped,
invalid records and legacy registry rows are shown unnumbered and are never selectable; menu 1 (Mercury)
binds the self record `projects/mercury`; first contact and import bind a permanent provisional record (S4, below). Registration is
`mercury add-project "<name>" "<repo>"` (two arguments; the collab is Mercury's decision): under the home lock
the repository location is validated, the unique project id is claimed atomically
(`mkdir projects/<slug>`), a hidden staging directory receives the project-collab baseline (HANDOFF, logs,
memory, state — never an app or doc clone) and is renamed onto the claim, so a record is visible only when
complete. `mercury import` behaves the same and reports that the dossier's `collab_dir` is ignored. Create a
v2 home with `mercury init <dir>` (complete source-home scaffold + marker + self record);
`mercury init --refresh` on a v2 home validates the whole boundary (marker content, `projects/`, the required self
record, every record) and writes nothing — an incomplete home FAILS and names the repair, `mercury init <dir>
--layout v2` on the existing home, which writes only the missing self record.
If the home carries application files, refresh also compares their shipped content with the invoking app
and refuses different or unverifiable source. This conservatively protects potentially unshipped work;
it does not claim which copy is newer. State-only homes skip that comparison. No home files are changed.
The shared record validator requires no control bytes in the header, every key once, `created`/`finalized` ISO-8601 UTC stamps, `created_by` in
{init, add-project, import, migrate}, an existing repository for active/ready records; `repo_dir` locators
`$HOME/`, `~/` (the user's home) and, spelled after the legacy alias, `$MERCURY_HOME/` (the home the record lives in, never the environment) are
literal prefixes. `mercury whoami` and `mercury doctor` (both modes, once) use the same validator: an invalid
record fails closed. Registration and `mercury import --dry-run` share one read-only preflight (control bytes,
absolute existing repo, slug truncated to 40, reserved ids, repo outside the record tree,
id claim), so a dry-run plan and the registration agree; only a staged record that passes the
validator for its intended id is published. Valid records the menu cannot launch (`needs-repo`, `provisional`,
`archived`) are listed unnumbered with their state and the way forward. Every pane and the tmux session carry
`MERCURY_STARTUP_DOC` / `MERCURY_PROTOCOL_DOC`, the resolved operating documents (a project collab holds state
only); both are binding names — set per launch, scrubbed like every other binding, never inherited or forwarded as
settings. The marker has ONE interpretation: exactly the two lines `protocol_version: 1` and `layout: 2`, each once and nothing
else; a duplicate, conflicting or unknown line makes the home unsupported, never current v2:
the menu, registration, import and `mercury whoami` refuse it, and only the explicit self-record repair of a
supported home writes. Registration and import require the complete boundary first (an incomplete home names the
repair; nothing is written). In a v2 home `mercury whoami` needs a present, valid record, including first-contact/import sessions; diagnostics for an older
bound project session can still read its legacy brief or launch-time values. The repair runs under the home lock, preserves any
existing path at the record location (file, directory or link), claims an absent self collab with `mkdir`, commits
the validated record with `link(2)` (a destination created meanwhile is refused atomically) and scaffolds the
baseline with lstat semantics: an existing baseline path of any type, links and their targets included, is left
alone and never written through, only absent files are created (staged, then `link(2)`, so a late arrival is never
overwritten), and a failed repair removes only the objects it created that are still unchanged, reporting anything
it retained. Rollback rechecks a file after moving it into private staging; if changed content cannot be restored
because another writer claimed the original name, both versions are kept and the recovery path is reported.
A fresh `mercury init <dir> --layout v2` refuses a path that cannot be recorded and
validates the staged self record for its intended home before publishing anything. A home without the marker
is **legacy** and requires explicit migration before launch, registration or import. Its files are retained;
nothing is migrated implicitly. Session archives now live under
`<collab>/sessions/`; archives parked under the old `projects/` namespace stay listed and restorable.

## Layout migration and the fresh-install default (S3c)
A fresh install creates a **v2 home** (`WORKSPACE init=... layout=v2`: marker, `projects/`, self record named by the
home's final path). An existing home is never converted implicitly: the installer preserves a legacy home
byte-for-byte (`WORKSPACE legacy-preserved=1`), validates a v2 home read-only (`v2-validated=1`, or
`v2-incomplete=1` with the repair route), and `mercury doctor` reports a legacy home as `WARN records.layout`.
The explicit route is `mercury migrate layout`: `--dry-run` is read-only (no lock, no journal, no scratch) and prints
the whole plan — one `PROJECT` line per registry row (id preserved from the brief, else the slug; `created`
preserved when monotonic in registry order, else synthesized; `ready` or `needs-repo`), `RETAIN` lines for every
original that is kept as `<path>.migrated-<ts>`, `SELF`/`ARCHIVE`/`UNKNOWN`/`LEDGER`/`MARKER` lines for the root, and
`WARN` lines (shared repositories are accepted without a warning). `SIZE` lines separately count full external copy
inputs (including temporarily copied app clones), the retained subset, and self state moved by rename. Counts are
logical regular-file bytes and objects, with symlinks counted but never followed. They are not allocated disk space
or a reservation: allow additional space for generated baselines, records, metadata and the journal. The plan refuses
unreadable size inputs and cross-filesystem self/staging/publication renames before writing. Check free space on the
actual destination filesystem; self artifacts moved within it do not require another full artifact copy.
`--confirm` re-derives the plan under the home lock
(`<home>/.mercury-home.lock`), holds every collab's runtime lock (a launch starting meanwhile is refused by its own
claim step), refuses live coordinators and reservations, then runs ONE journaled transaction under
`<home>/.migrate/<ts>/`: each collab is COPIED as objects (hidden files, symlinks, empty directories, unknown content;
old app/doc clones excluded and reported as `DRIFT` when they differ from the app) and VERIFIED against a manifest
before publication, its legacy `projects/` archives move to `sessions/`, the record is validated for its intended id
and home, the root's collaboration state moves into `projects/mercury/` (root archives into its `sessions/`, unknown
root entries stay in place, the root keeps a neutral baseline), the native ledger moves byte-for-byte (ids recorded at
the old path are refused by the resume guard at the new location; launch fresh), the originals are renamed
`*.migrated-<ts>` (collabs, the registry, the brief directory), and the marker is committed LAST. A v2 home with
leftover registry rows migrates only the rows. Ambiguity refuses before any write: duplicate ids, a collab that is
the home, nested or symlinked collabs, stray entries under the root's `projects/`, an unsupported marker, a partial
journal. Every mutation is preceded by a durable
intent row in the journal and followed by a completion row, so a crash between a filesystem move and its record is
reconciled from the filesystem; the journal is validated data (format, roots, operation kinds, path roles) and never
a command list. `--rollback` reverses the latest journal (committed or interrupted; restartable): originals renamed
back without overwriting a newer arrival, directories the migration created removed only while empty, copied trees
and generated files removed only while they still match their recorded manifest or checksum — anything changed since
(a self record edit, a note added to the neutral root baseline, an edited marker, a type replacement, a later file
in an interrupted copy) is retained and reported at its recovery path - each candidate is first parked under a private
journal name and verified as that object, per object for copied trees, no path component is ever followed through a
link, every restoration is atomic and never replaces an object that appeared at the destination (both are kept and
reported), and a directory is removed only when the transaction or the copy inventory owns it and it is empty, so a
later empty folder survives too; the marker is removed; `migrate status` prints the layout and journal state.
Launches share the transaction boundary: a launch's claim step probes the home lock and refuses while a migration,
rollback, registration or repair holds it. `mercury init --refresh` on a legacy workspace is zero-write (the route
is the migration); the installer invokes the initializer by its actual capability (staged v2 with `--final-home`,
direct v2 for an S3b-era initializer, a reported legacy workspace for older ones). Not a host operation: the real
home migrates in S6's no-live window.

## Upgrading existing installations
<!-- 2026-09-20 — protocol_version: 1: portable manual upgrade entry -->
For the first upgrade to the new project layout, close Mercury's agents and tmux sessions, then
run these commands in your distribution checkout from a separate terminal:

```bash
git pull --ff-only
./install.sh --upgrade
```

The downloaded wrapper verifies the release before running the shipped `bin/mercury-upgrade`
script. It checks the migration plan, installs the application, migrates legacy project state
when needed, repairs references in current documents, and runs doctor. Repeating it skips an already
matching application and a completed layout migration; reference maintenance also covers already-migrated homes. Preview with `./install.sh --upgrade --dry-run` (no writes). Custom installations
use `--home DIR --current-link PATH --bin-dir DIR`; keep the same values on every run. Run from a
distribution checkout outside the Mercury home. The application source is preserved; current project
README links to relocated evidence can be repaired, with originals retained.

The script prints a recovery directory under the installation prefix. Keep it, the previous app,
all `.migrated-*` originals and migration journals until fresh-project checks pass. Its `RECOVERY.txt`
contains commands using this machine's actual paths. On interruption, rerun the same command;
a partial layout migration requires layout recovery. An interrupted reference repair requires
`mercury migrate references --rollback` instead. A doctor failure after committed migration calls
for resolving its diagnostic and rerunning, not automatically rolling back the layout. No agents are killed and no project handoff is rewritten. Keep independent backups before migration.
After success, reopen Mercury with fresh conversations and verify each project's identity, saved
checkpoint and handoff/reply. Native conversations bound to the old collaboration path stay historical.

<!-- 2026-09-20 — protocol_version: 1: migrated evidence discovery and reversible reference repair -->
`mercury migrate references --dry-run|--confirm|--rollback` uses retained committed layout journals
as its relocation map. It repairs exact known references in project brief bodies, memory indexes,
task boards and top-level repository READMEs. Historical facts, raw logs, artifacts, native-session
bindings and retained originals keep their original bytes. Repair never follows linked documents;
missing targets and linked documents are reported for review. It retains before/after images under
`.migrate/references-*`; rollback refuses to replace subsequent edits. Do not remove these journals
while reference or layout recovery may still be needed. Run repair with every Mercury session closed.

Old home-root indexes may be neutral scaffolding from earlier releases. They are not evidence that
historical memory is empty. Reference repair replaces untouched neutral root indexes with relocation
notices. Memory commands refuse a layout-2 root or a missing memory scope; select the intended
collaboration explicitly, for example `MERCURY_COLLAB=/path/to/home/projects/mercury mercury memory recall "camera"`
for former root history. Recall output identifies the actual collaboration searched. For a project's
own memory, use that project's collaboration directory. Existing inherited collaboration bindings
remain authoritative until explicitly overridden.

Normal `mercury --update` replaces the installed application and preserves existing project workspaces.
The number of registered projects does not change that boundary. Layout migration is a separate,
explicit operation for legacy homes; it must run after every Mercury session on that home has closed.

For each machine, keep an independent backup of its Mercury home, legacy project collaboration
folders, project registry/briefs and repository checkouts before its first layout migration. Keep
that machine's previous installed version and migration journal until restart checks pass. Do not
copy another machine's recovery bundle or run a host-specific one-time upgrade script there.

1. Close all Mercury agents and sessions. In a separate terminal, record the physical path of the
   current installed application (`cd "$HOME/.local/share/mercury/current" && pwd -P`) for recovery.
2. Obtain the corrected release from your configured distribution channel, then run `mercury --update`.
   A source installation instead uses `mercury update --confirm --source /absolute/path/to/source`.
   Do not proceed if updating fails or leaves a pending version; inspect the result first.
3. Run `mercury migrate status`. For a legacy home, run `mercury migrate layout --dry-run`, verify
   that every registered project appears and that the reported copy input fits on the destination,
   then run `mercury migrate layout --confirm`. A v2 home without leftover registry rows needs no
   migration. The dry-run and confirm must use the same home and registry bindings.
4. Preview `mercury migrate references --dry-run`, then apply with `mercury migrate references --confirm`.
   Inspect any `UNRESOLVED` entries; only references with known relocation targets are repaired.
5. Run `mercury doctor --all`. Check every project record and repository path, then reopen Mercury
   with fresh conversations. In both agent panes check `mercury whoami`: project, repository,
   collaboration directory, application and STARTUP/PROTOCOL paths must agree. Confirm that each
   project's saved checkpoint is available and that a real review handoff reaches the other agent.
   A generic doctor pass alone does not prove live handoff delivery.

If migration fails, keep the reported journal and originals; do not prune or rerun initialization.
With all sessions closed, first undo any applied reference repairs with `mercury migrate references --rollback`
(newest first, repeating if needed), then use the new application's `mercury migrate layout --rollback`. Only after
layout recovery succeeds should you roll the application back with `mercury update --rollback --to`
and the physical old-version path saved in step 1. Stop on a rollback error; `PASS-RETAINED` means
newer work was preserved at the reported recovery paths and needs inspection. A failed ordinary
application update does not require layout rollback when no migration was attempted.

Application copies of the task/lock instructions live in `templates/workspace/generic/`. Workspace
`$MERCURY_COLLAB/tasks/README.md` and `$MERCURY_COLLAB/locks/README.md` belong to collaboration state and may move during migration
or contain local edits; packaging excludes them. Their canonical templates remain shipped and are
used to initialize new projects. Do not restore duplicate source-root copies to silence an update
comparison. Local restart receipts and validation notes stay in the collaboration workspace.

## Move Mercury context to another computer (S5)
Finish the source computer's Mercury sessions before copying, and use a fresh destination directory.
Keep repository checkouts outside the Mercury home and copy/clone them separately. On the destination:

```bash
test ! -e "$HOME/.mercury" &&
rsync -a --exclude 'projects/*/state/live/' --exclude '.migrate/' --exclude 'local-profile/' \
  old-host:.mercury/ "$HOME/.mercury/"
bash "$HOME/.mercury/install.sh" --from-home "$HOME/.mercury" --dry-run
bash "$HOME/.mercury/install.sh" --from-home "$HOME/.mercury" --install --confirm
mercury doctor --all
mercury project set <id> repo /path/to/the/repository
```
Replace `old-host` and the final command's project id/path. Do not merge into an existing home with rsync:
the destination must be the installed launcher's `$HOME/.mercury`. `--from-home` refuses a different
location before writes. Inspect or move an existing destination yourself before transferring; the installer
does not merge homes. The commands above require Mercury's application files in the copied home.
For a state-only home, use a current generic export's installer and explicitly select that export.
Create one from a chosen source with `mercury package build --source /path/to/source --output /path/to/export`
(the output must be new or empty), then run:

```bash
bash /path/to/export/install.sh --from-home "$HOME/.mercury" --source /path/to/export --dry-run
bash /path/to/export/install.sh --from-home "$HOME/.mercury" --source /path/to/export --install --confirm
```

`--source` names a generic application export, not another home to merge. Without it, the copied home's
application clone is installed. That clone may lag the source computer's installed version: `init --refresh`
does not refresh a v2 home's application files. Confirmation selects this application even when the
destination already has an installation; there is no release/version comparison in this installer path,
so an older clone can replace a newer installed application. The plan names the application source and
reports any existing installation. Select a known current export with `--source` when appropriate.

`--from-home` validates the copied v2 home and builds a verified generic application package through the
normal immutable installer. Dry-run validates the records and application-file prerequisites, lists each
project's destination state, and writes nothing; it does not build or verify a package. Confirmation builds
the copied application's package in temporary scratch (removed on exit), then verifies it before install.
With an explicit `--source`, confirmation verifies that export directly. Confirmation
keeps all project context in the copied home, normalizes the self record's repository locator, and parks
active/ready projects whose repositories are missing as `needs-repo`. Literal home-relative locators
continue resolving on the new computer without rewriting briefs or history. Preparation is atomic per
record and restartable: completed record changes are retained if a later preparation or app-install step
fails. Fix the reported issue and retry; an existing version label is never overwritten.

`mercury doctor --all` inventories and validates all records independently, read-only, and
continues past missing repositories. Missing paths and `needs-repo` produce warnings naming
`mercury project set <id> repo <path>`. That command updates the existing record and changes `needs-repo`
to `ready`, preserving its id, collab, creation metadata and brief. Archived projects remain archived;
provisional projects use `add-project` or `import` to finish setup. Missing paths,
collab-nested repositories and changes to the target project while it is live are refused.
The destination repository may also be used by other projects, including live projects. A `needs-repo` record stays parked even if its path exists on the new computer; use the same
`project set` command with that path to make it ready explicitly. Supported literal locator prefixes
can be quoted in place of an absolute path. A repeated repair to the same path changes nothing.

The copy excludes project runtime, migration journals and local profiles; the installer refuses these
excluded paths if they are present. V1 transfers Mercury context. Repository checkouts, provider credentials
and native conversation transcripts need their own transfer; files deliberately stored inside the copied
home are copied by rsync, so keep those outside it. Historical native ledger/archive bindings are preserved,
not rebound to the new computer: launch fresh native conversations after a move.

## Permanent project binding before launch (S4)
In a v2 home a new project is bound to its permanent location from the first moment. Menu `0`, `1` and
`mercury new [label]` allocate the project's immutable id, its record and its state-only collab
`<home>/projects/<id>` BEFORE the tmux session, the agents or the coordinator exist: a named creation
(`mercury new "<label>"`) reserves `slug(label)` as the id (refused before launch when that id is registered,
claimed or reserved), a bare `0` / `1` mints `p-<YYYYMMDD-HHMMSS>` (a same-second collision takes `-2` ..
`-9`). The allocation is `mercury add-project --provisional [label]` in a child under the home lock (a short
critical section; the launcher never holds the home lock across tmux work), after every side-effect-free
refusal (flag parse, native-resume guard) and before the conversation ledger row, the identity line and any
tmux call; it publishes a record with `state: provisional` (no name needed, no repo) plus the state-only
baseline through the same staged claim-and-rename path as registration. Both panes, the tmux session
environment, the runtime (`<collab>/state/live`), the coordinator, the ledger and the identity line bind to
that collab and id (`MERCURY_PROJECT_ID=<id>`, `MERCURY_COLLAB=<home>/projects/<id>`, session
`mercury-<id>`, `MERCURY_FIRST_CONTACT=1` / `MERCURY_IMPORT_MODE=1` still mark the mode); `--dry-run`
reports the plan (`binding=provisional`, the planned id) and writes nothing. Inside that session `mercury
add-project "<name>" "<repo>"` and `mercury import <dossier>` FINALIZE the same record in place: under the
home lock, after the shared preflight in finalize mode (the target must be a valid provisional record;
the repository location is rechecked), the new record - same id, same `created`, name, repo, `state:
ready`, `finalized`, the dossier's UNVERIFIED context and its provenance copy under `imports/` for an import -
is staged hidden, validated for its id and home, and replaces the provisional record with one rename; the
directory, runtime, logs, memory, notes and ledger are untouched, nothing is moved or re-pointed, and the
session continues without a restart (`mercury whoami` prints `record_state` and resolves the name and repo
from the record). Two competing finalizers (one per agent) see one consistent result: the second is refused
"already finalized as '<name>'"; an invalid dossier and `import --dry-run` leave the
record byte-for-byte unchanged. The bound session is recognised only through the launcher's pane binding
(`MERCURY_AGENT` + the mode flag + a project id that is a record + the collab equal to `projects/<id>`);
stale or inherited exports never finalize anything - they register an ordinary new project, as does an
unbound `add-project`. From any shell `mercury add-project --finalize <id> "<name>" "<repo>"` and `mercury
import --finalize <id> <dossier>` complete a provisional record (an abandoned one is listed unnumbered in the
menu with that route); a ready record is never re-finalized. Two simultaneous new-project launches get
independent ids, collabs, sessions and runtimes: registration, allocation, finalization and the launch's
own admission probe wait a bounded time (`MERCURY_LOCK_WAIT_SECONDS`, default 15; 0 = refuse at once)
for a SHORT home transaction instead of refusing immediately; a long one (migration, rollback) still
refuses. A launch that fails after the allocation (tmux) leaves the provisional record in place and
understandable. A new project has no prior native conversation: a native `--resume`/`--fork-session` in
`MERCURY_CLAUDE_FLAGS` is refused for menu `0` / `1` / `mercury new` before the allocation and before any tmux call (a
returning project's same-record resume is unchanged). An import's provenance copy `imports/<id>-dossier.md` is
checked read-only by the plan and the confirm alike (absent: placed; identical: reused; different: a conflict, never
overwritten); a record publication that fails after the copy was placed leaves that copy in place (the cleanup never
touches a public name, so a late edit or replacement is never lost) and the retry reuses it while it is identical
or reports it as a conflict once it differs. Ids are
immutable: no rename verb, `project_name` is the display name. The reserved ids are
`mercury`, `bootstrap` and the `p-<stamp>` form. Legacy bootstrap launch and three-argument registration
are retired; migrate the home explicitly before starting another session.

## Project identity (S2)
Every launch composes ONE identity line from its binding — `MERCURY identity: project_id=<id>
mode=<self|project|first-contact|import> collab=<COLLAB> app=<APP> session=<session> launch_id=<id>
record=<COLLAB>/project.md|(none) launch_name=<name> launch_repo=<repo> - project name and repo come from the
record at use time (mercury whoami); ...` — immutable anchors plus the record locator; the launch-time name and
repo are labelled as such because the project RECORD is the source of truth for those mutable fields.
Both agents receive it every turn, after the Operator's own instructions: Claude Code as the LAST
`--append-system-prompt` (an `--append-system-prompt` of your own in `MERCURY_CLAUDE_FLAGS` is kept as the
first part), Codex as the LAST `-c developer_instructions=` whose TOML string is
`<effective developer_instructions>\n<identity line>\n<human-only credit policy>`. The effective value is what codex itself renders for
the pane: `codex <the pane's exact argument vector> debug prompt-input`, run from the pane's working
directory (so global, profile, project-local `.codex/config.toml` and your own `-c` overrides all count),
bounded by `MERCURY_IDENTITY_RENDER_TIMEOUT` seconds (default 15), and run before the launcher reserves the
runtime or touches tmux. If the renderer is unavailable, fails or times out, the codex flag is omitted with a
notice — your configuration is never replaced silently. `MERCURY_IDENTITY_FLAGS=0` removes project identity text while retaining human-only credit
instructions; `MERCURY_CLAUDE_FLAGS` / `MERCURY_CODEX_FLAGS` replace only the autonomy
flags.

Launch flags have ONE interpretation. `MERCURY_CLAUDE_FLAGS` / `MERCURY_CODEX_FLAGS` are split once by the
launcher under POSIX quoting rules (single quotes literal; double quotes and backslashes honoured, a backslash-newline outside single
quotes is a removed line continuation and a trailing backslash is kept, as bash does; a quoted value may
contain newlines) and the resulting words are what the pane command, the codex renderer and the
native-resume guard all see — the panes receive the words quoted, never the raw string, so no shell
re-interprets them. Nothing is expanded: a `$`, a backtick or a leading `~` outside single quotes is REFUSED
before any side effect (expand it in your own shell before exporting, or single-quote it to keep it
literal); an unbalanced quote is refused too. The line is exported as `MERCURY_IDENTITY_LINE` into the panes and the coordinator,
printed by `mercury whoami` (which reads `project_name`/`repo_dir` from the record and fails closed on a record
of another project id or collab; `record_source` says whether the record, a legacy record or the launch
environment answered), and written as an `identity:` header into wake files, `state/current-task.md` and
recall packet files.

Native conversations (provenance + resume guard). A Claude conversation reuses its ORIGINAL system prompt on
a native resume, so every generic launch mints Claude's conversation id (`--session-id <uuid>`) and records
`native_id agent project_id collab launch_id created` in `<COLLAB>/state/conversations.tsv`. The guard walks
the parsed flags with a finite supported option contract that mirrors Claude Code 2.1.x: a mandatory value
is always the next word even when it looks like a flag (`--append-system-prompt "--continue"` is data), an
optional value is taken only when it does not start with `-`, a short cluster is read like the native
parser (`-pr<id>` is `-p` then `-r<id>`; the supported short letters are c p v h r d w n, any other short
letter is refused — use the long form), and a verb that is merely an option value is not an entry. A native
`--resume <id>` / `--resume=<id>` / `-r <id>` / `-r<id>` in `MERCURY_CLAUDE_FLAGS` is allowed only when the
ledger records that id for the selected project AND this collab; a same-binding fork (`--resume <recorded>
--fork-session`) mints a NEW conversation id (or honours your `--session-id`), records it, and passes it
so the fork can be resumed later; `--session-id` with `--resume` but without `--fork-session` is refused
(Claude's own rule). An id recorded for another project or collab, conflicting ledger rows, an unknown or
pre-S2 id, the interactive picker (`--resume`/`-r` without an id), `--continue`/`-c`, `--from-pr`,
`--teleport`, `--cloud`, and codex's native `resume` or `fork` subcommands are refused before any tmux
work. An Operator-supplied `--session-id` on a fresh launch is honoured and recorded. This is distinct from `mercury resume <archive-id>`, which restores a
parked Mercury archive (Tier A) and refuses an archive parked under another project id or collab unless
`--rebind` is given.

Native trust dialogs. The codex CLI asks once per repository ("Do you trust the contents of this directory?",
observed on codex-cli 0.153.4) and Claude Code asks once per working directory; the Operator answers in the
pane and the CLI persists its own decision — Mercury never writes either configuration. The coordinator's
readiness gate does not type into those dialogs: with the captured 0.153.4 dialog screen every dispatch
transport returns without sending (regression fixture tests/fixtures/codex-trust-dialog-0.153.4.ansi), and a
ready prompt dispatches normally. Dialog detection for other CLI versions is not guaranteed by that fixture.

## Launcher project menu
<!-- 2026-09-21 — protocol_version: 1: arrow and numeric menu selection -->
The interactive menu has a compact three-line Mercury wordmark in burnt orange and the tagline
“For real engineers that code without limits”. Registration/import and existing projects have separate
headings with no blank spacer rows. Use Up/Down to move the highlight and Enter to open that choice. You can also type a number and
press Enter; Backspace corrects it. Home/End and Page Up/Down navigate longer lists, which scroll
to keep the selection visible. Escape or Ctrl+C exits and restores the terminal.

Highlight one of your projects and press **R** to rename its display label, or **D** to delete it.
A typed project number also selects the target for R/D. Rename keeps the project id, repository,
team roles and existing history. Ctrl+U clears the name field; Enter saves and Escape cancels.
Delete shows the project and repository, then requires typing `DELETE`. It permanently removes that
project's Mercury record, logs, memory, notes, saved checkpoints and collaboration history under
`~/.mercury/projects/<id>`. Repository files stay untouched. Mercury itself cannot be renamed or deleted.
Finish the project's running sessions before either action. The menu refreshes after an action;
if the project changed while the dialog was open, Mercury refuses the stale action and reloads it.
Release builds run the menu, project-action, free-form registration, agent-startup and team regression
tests against the exported application before publication. Verified channel updates keep their fast
verification path.
The same operations are available without the TUI:

```sh
mercury project rename <id> "New display name"
mercury project delete <id> --confirm
```

Truecolor terminals use #CC5500; 256-colour terminals use the nearest orange palette colour.
`NO_COLOR` disables colour. Narrow or non-Unicode terminals use a plain Mercury heading; redirected
output keeps the plain menu format. Numeric choices and project ordering are unchanged.


Running `mercury` with no arguments shows the project menu (inherited `MERCURY_PROJECT`/`MERCURY_COLLAB`
values never pick a project; `--select <n>` and `MERCURY_PROJECT_SELECT=<n>` are the explicit selectors):

- `0. Register a new project` — opens a terminal form for project name, repository folder, and first job.
  The form matches the menu: burnt-orange Mercury wordmark, tagline, compact separators and a visible
  focus pointer. The default form fits a standard 24-row terminal; additional fields and smaller windows
  scroll while keeping INJECT/CANCEL and keyboard guidance visible. `NO_COLOR` is respected.
  Enter a repository path or describe what you want, such as `create a new project folder ~/projects/test`
  or `choose a suitable folder`. All text fields accept free-form requests. The registering agent
  interprets the name and folder, creates the directory if needed, and records the resolved identity.
  Optional context includes investigation notes,
  files or folders to find, one or more links, descriptions, and special instructions saved as hard
  project rules. Their formatting or availability does not block registration. The agents interpret
  the information and preserve the original text in the project brief. Choose Claude Code or Codex
  as lead; the other agent is the reviewer. Or choose **Competition** to leave both roles unassigned
  while they independently tackle and evaluate the first real task.
  **Cybersecurity project** defaults to **No**, which explicitly records that the project is not
  cybersecurity-related. Select **Yes** to enter the required **Company / project name** and
  **Project intention**. Both agents receive this declaration as context, and **Project Purpose**
  in the project brief retains it for later sessions. Later clarifications in the brief supersede
  the original form. Existing projects without a declaration remain unspecified. The choice records
  the actual purpose; it does not grant permissions or change provider safeguards.
  Tab/Shift-Tab moves between fields and buttons; Space/arrows switch choices, Ctrl-J adds a
  newline in any text field, and Enter activates **INJECT** or **CANCEL**.
  INJECT launches both agents with matching instructions: with fixed roles the lead registers and the
  reviewer checks it; in Competition Claude only registers, then both perform independent blind passes. The submitted details, roles, and rules are saved in the project brief for future
  sessions. Escape or CANCEL returns to the menu without creating a project. Default on a fresh install.
  Scripted `--select 0`, `MERCURY_PROJECT_SELECT=0`, `mercury new`, and dry runs keep their existing
  conversation-first behavior and do not open the form. v2 home: the project's permanent id,
  record and collab are allocated before the agents start (`mercury new "<label>"` reserves the id
  `slug(label)`; a bare `0` gets `p-<stamp>`), the session is bound to that collab, and the registration the
  agents run finalizes the same record in place.
- `1. Import a project` — transfer a project from an external Claude session. The agents launch with
  `MERCURY_IMPORT_MODE=1`, offer you the transfer sheet (`templates/transfer/TRANSFER-SHEET.md`)
  if you still need to produce the dossier, then wait — drag-and-drop your completed
  `MERCURY-DOSSIER.md` into either agent pane and that agent validates and runs `mercury import`,
  then continues the work in-session (v2 home: the import finalizes the session's own record in place).
  Never the default — always an explicit choice.
- `2. Mercury` — STATIC self mode, backed by `projects/mercury/project.md` in a v2 home and
  never an ordinary project menu row or legacy registry entry: work on the Mercury application
  itself. Both agents launch knowing the Operator intends to modify or learn about Mercury, with
  `MERCURY_SELF=1` exported. Never the default — always an explicit choice.
- `3..N+2` — your projects: the valid ready records in creation order. With any project registered, the default selection is `3` (the first).

The interactive menu supports arrows and numeric entry; plain terminals use numeric entry. Since v2026.9.20.4, import is `1`, Mercury is `2`, and saved
project numbers start at `3`; update scripts using older numeric selectors. The old `0a` and `0.a`
import tokens are rejected.

`MERCURY_PROJECT_SELECT=<n>` pre-answers the menu with the same numbering for scripting and `--dry-run`
(note: `1` selects import, `2` selects Mercury self mode, and `3` selects the first registered project; `--dry-run` also prints `binding=provisional|self|project`). The ids `mercury`,
`bootstrap` and the `p-<stamp>` form are reserved: `mercury add-project` refuses a name whose slug is one of
them, so a project can never shadow a static option. Create the repository directory before registering.
v2 home: `mercury add-project "<name>" "<repo_dir>"` — the collab is Mercury's decision
(`<home>/projects/<slug>`), multiple projects may share a repository, a refusal writes nothing, and the record becomes
visible only when complete. Repository paths equal to the home or inside its record tree are refused,
including aliases. A first-contact or import session already IS the project's own session, so its
coordination stays in place after registration. `mercury doctor` still reports problematic legacy registry
rows to support explicit migration.

## Transferring a project from another Claude session

To move work that lives in an external Claude session (claude.ai, another Claude Code instance, …)
into Mercury with its context intact:

1. Give that session the transfer sheet (`templates/transfer/TRANSFER-SHEET.md` — one file holding
   the instructions and the dossier skeleton). It produces a single `MERCURY-DOSSIER.md`: project
   name, repo path, a legacy collab-dir field (retained in dossier format 1 but ignored; Mercury keeps the
   record at `<home>/projects/<id>`), mission, a concrete First Job, repo state, completed and
   in-flight work, decisions with rejected alternatives, risks, verification commands, references.
   No secrets — the sheet forbids them.
2. Run `mercury`, choose `1. Import a project`, and drag-and-drop the dossier into either agent
   pane (the agents offer to copy the sheet out for you first if you still need it, then wait).
   The receiving agent runs `mercury import --dry-run` to show the plan, then `mercury import`, and
   continues the work in the same session (v2 home: the import finalizes the session's own record in
   place). Alternatively, run `mercury import <dossier.md> [--dry-run]` yourself and select the project
   from the menu.
3. Everything imported is treated as UNVERIFIED external claims: the record's brief labels it, the agents
   verify against the repository before acting on it, and the original dossier is kept at
   `<collab>/imports/<id>-dossier.md` for provenance (an identical existing copy is reused, a different one
   is a conflict and is never overwritten). A dossier that fails validation writes nothing.

## Copying a project between Mercury computers

<!-- 2026-09-27 — protocol_version: 1: project export/import (offline core) -->
`mercury project export <id> -o <file.tar>` writes one project's repository folder and Mercury history
into a standard tar file (`-o -` streams it). The source keeps running and is never changed; if it has an
open session the archive is marked as copied while active. Files Git ignores (for example `.env`,
`node_modules/`, `.venv/`) are not copied; outside Git, `.env`, `.venv`, `venv`, `node_modules` and
`__pycache__` are skipped. Machine runtime (live state, wake queues, locks, conversation ids, task
authorization) never travels; roles do.

`mercury project import <file.tar|-> [--id <id>] [--repo <path>] [--dry-run]` verifies every file against
the archive's manifest in a private staging folder, then installs the repository at
`~/projects/<folder>` and the history at `<home>/projects/<id>`. Nothing is merged or overwritten: if either
name is taken, both get `-from-<host>`, or you choose `--id`/`--repo`. The summary lists what was not
transferred, files that changed during the copy, Git history kept outside the folder, and any absolute links.
Only roles and registration come across from the project's runtime state, so imported work never resumes
by itself. If a failure happens after the repository was placed, that copy is kept and its path is shown. Agents start on the imported history and the lead asks what to do next.
Both computers need a Mercury version with this command.

To copy straight from another computer, run `mercury project import --from [user@]host[:port]`. Mercury
connects once over SSH (your key; if no key is accepted, it asks for the username and ssh asks that
account's password; Mercury never sees it), lists that computer's projects,
and lets you choose one by number. It copies the project into a private staging area and shows what will be
installed and what stays behind. It installs only after you answer `y`. Keys typed before a question are
discarded, so they cannot answer it. `--project <id>` chooses without the list, and `--yes` skips the question
(required without a terminal). `mercury project list` shows what a computer can share and how much each project would copy (ignored files
such as `.venv` or `node_modules` are not counted, because they stay behind). The other computer
needs the same Mercury version, reachable as `mercury` on PATH or at `~/.local/bin/mercury`.
Connecting back to this same Mercury is refused.

In the launcher menu, `1. Import a project` opens full-screen import screens in the menu's own design
(also opened by `mercury project import` with nothing else on a terminal). Arrows or numbers move; Enter
selects; Esc goes back one step. The steps are: where the project comes from, then the computer, then the
project, then copying, then review. `1. From another Mercury computer` shows computers as they answer. R
searches again, L switches to the local network, and m enters an address. If a password or a host-key
answer is needed, Mercury briefly leaves the screen so ssh asks it itself. The review lists what will be
installed and what stays behind. It opens on `[ CANCEL ]`; installing takes moving to `[ INSTALL ]` and
pressing Enter. Keys typed earlier, and pasted text, never install. `[ CHANGE NAME / FOLDER ]` edits the
destination. Importing a project that is already installed offers `[ REPLACE ]` with an orange warning:
replacing permanently deletes that project's Mercury history and (when the copy goes into its folder) its
repository folder, including work that exists only on this computer. It is refused while that project has
an open session or when another project uses the folder. Afterwards the menu returns focused on the new
project ("Imported … Enter opens it."), or a
note says nothing was installed; nothing launches by itself. `2. From a Claude session dossier` keeps the
dossier import described in "Transferring a project from another Claude session".
Copying needs no agent programs. Scripted selectors (`--select 1`, `MERCURY_PROJECT_SELECT=1`) keep the
dossier route. While the launcher menu is open it answers discovery too, handing over to the session once
a project opens.

Run `mercury project import` with nothing else to find other running Mercury computers. If Tailscale is
installed, Mercury defaults to it: `tailscale status --json` supplies peer addresses, then Mercury checks
which peers have an open Mercury session. Selecting a result uses its Tailscale address for SSH.
If Tailscale needs login, is stopped or cannot provide its status, Mercury explains the problem; it does
not silently switch to LAN discovery. You can still use `--from user@host` directly.

Without Tailscale, Mercury reads active LAN broadcast addresses from `ifconfig`, or `ip` if needed.
Use `mercury project import --network lan` to choose LAN explicitly, or `--network tailscale` to require
Tailscale. `--network auto` is the default; `MERCURY_DISCOVERY_NETWORK` sets the saved shell preference.
`mercury project discover [--network auto|tailscale|lan]` lists replies and the selected network without
copying anything. The picker labels the network and offers manual `user@host` entry.

Every open Mercury session answers discovery queries on UDP port 49733 with its account, computer name
and SSH port, never project names. Only a responding Mercury appears in the list; a Tailscale device
being online alone does not qualify. On a local network without Tailscale, Mercury also asks each address of your (small) subnet directly,
so the importing computer needs no firewall change; the source computer must allow UDP 49733 and SSH
from the local network. Discovery currently uses IPv4. LAN discovery stays within the
local network segment and needs UDP49733 permitted; copying also requires SSH access on that address.
Tailscale discovery needs the same services permitted by the tailnet policy. The discovery choice
controls where queries are sent; the responder still listens on available IPv4 interfaces. Set
`MERCURY_DISCOVERY=off` before starting Mercury to stop answering.

## Commands

- `mercury` — launch the two-agent session (shows the project menu when no binding is set).
- `mercury new [label]` — start a new project in the default v2 home (first contact). The label reserves
  its id (see S4). Missing/legacy/incomplete homes require explicit init/migration/repair first; no archive or reset.
- `mercury sessions` / `mercury resume <id> [--full]` — list archived sessions / archive current and
  restore a parked one.
- `mercury add-project "<name>" "<repo_dir>"` (v2 home) — register a project: its record and state-only
  collab at `<home>/projects/<slug>`. Inside a first-contact/import session it finalizes the session's own
  provisional record in place instead. `add-project --provisional [label]` allocates a provisional record
  (the launcher's own route for menu 0 / 1 / `mercury new`); `add-project --finalize <id> "<name>"
  "<repo_dir>"` completes one from any shell. Legacy homes require explicit migration first.
- `mercury import <dossier.md> [--dry-run] [--finalize <id>]` — register (or, inside a first-contact/import
  session, finalize in place) a project from a completed Mercury Transfer Dossier (an external Claude
  session fills in `templates/transfer/TRANSFER-SHEET.md`). Fail-closed: a strict parse plus the full
  `add-project` guard set run before any write; `--dry-run` prints the plan and writes nothing, and it
  agrees with the confirm about every conflict known beforehand. The record's brief carries the imported
  First Job and context marked UNVERIFIED (agents verify against the repo before trusting it), and the
  dossier is copied to `<collab>/imports/<id>-dossier.md` for provenance. Fresh collabs get a neutral
  startup baseline; imported claims never become active batons or memory facts.
- `mercury init [DIR] [--layout v2] [--dry-run]` — Plain init creates a v2 home, ready for launch.
  An explicit DIR wins; otherwise it targets the home root (`~/.mercury` unless a home binding is set).
  `MERCURY_HOME` is accepted as a legacy alias for that root; a collaboration-only binding never picks the home.
  `--layout v2` remains an explicit spelling for new homes and repairs only a missing self record on an
  existing v2 home. Plain init refuses existing homes; it never implicitly repairs or migrates them. `init --refresh` validates a v2 home read-only and
  preserves a legacy workspace byte-for-byte (it prints the migration route); it never overlays files.
  A v2 home's application files must match the invoking app's shipped source or refresh refuses with
  `drift=different|unverifiable` and keeps everything. Inspect using `mercury package compare --source
  /path/to/home --reference /path/to/app` (exit 0 same, 1 different, 3 unverifiable); this compares bytes,
  executable permissions and link targets under one manifest, without inferring version order.
- `mercury migrate layout --dry-run|--confirm|--rollback` / `mercury migrate status` — the explicit,
  journaled, reversible conversion of a legacy home into a v2 home (see "Layout migration" below).
- `mercury workflow status|ready|ask|start|pause|complete|ack|continue` — returning-project readiness,
  scoped task authorization and exact handoff receipts. Agents record real Operator instructions;
  `start TASK --operator-request TEXT [--resume-policy ask|automatic]` defaults to asking on restart.
- `mercury plan <command>` — plan instances + the autonomous phase walker (`init`/`list`/`show`/
  `validate`/`status`/`start`/`pause`/`resume`/`advance`/`abort`; run `mercury plan` for usage).
- `mercury --check [--profile generic]` / `mercury doctor [--project <id|name|mercury>]` — verify the install /
  run health checks (home boundary, every record, runtime); `--project` selects a project's collab by id or
  name — a provisional or needs-repo record too — so two projects on one host are checked independently.
- Session identity (S1): every launch is `mercury-<id>` (`mercury` for self mode; the immutable record id
  for a registered or provisional project), with coordinator runtime at `<collab>/state/live`.
  A live session is joined only under its own name; another live session on the same runtime or a
  coordinator from a pre-S1 layout is named and the launch refused. Inherited `MERCURY_HOME` (legacy alias), `MERCURY_PROJECT` and `MERCURY_SESSION` never choose a launch: the menu shows with a notice.
  `--select <0|1|2|N>` and `MERCURY_PROJECT_SELECT` are explicit selectors; `--session NAME` chooses
  the session name. Record ids are unique and permanent; a session is joined only when its binding
  equals the selection. The runtime is reserved
  atomically from the launch preflight until the coordinator owns it, so competing launches on one
  runtime cannot both start. Nothing exported by the launcher reaches the tmux server; the session carries
  the complete selected binding (`-e`, stale server bindings overridden empty), the coordinator and panes
  receive the binding explicitly with stale names scrubbed, and exported `MERCURY_*` settings are forwarded
  explicitly.
- `mercury whoami` — inside a Mercury session (an agent pane), print the binding: mode, project name and
  repo (read from the record), collab, app, app version, the STARTUP/PROTOCOL the agents were pointed at,
  the record, `record_source` and `record_state` (`provisional` while a new project is being configured,
  `ready` afterwards); exits 2 in a plain shell (it never guesses from the current directory or a default
  workspace).
- `mercury --version` — print the running application's version (`Mercury v5.6`, `Mercury build
  2026-11-22` for a snapshot installed from source, or `Mercury dev` for an uninstalled source tree),
  then its build label, installation time and application directory. Takes no arguments.
- `mercury --update` (also `mercury update`) — one command on a consumer host: fetch the configured channel into a private,
  push-disabled cache under the install root, verify the fetched commit's exact git objects with the
  INSTALLED tool (nothing fetched runs before that), install the release as `versions/<release>-<sha>`
  directly from the verified prebuilt package (no rebuild or repeat release test suite) and repoint `current`.
  Running agents keep their panes and conversations. Compatible dashboards automatically reload
  with their coordinators after a channel upgrade. Older sessions can stay open until you reopen
  Mercury to load the new version. A detached worker records details under `update-run-*/output.log`.
  A failed candidate check leaves sessions running. Inventory,
  source classification, installed checks and doctor still run locally before activation.
  Updates never run development test suites, including explicit-source and source-role updates.
  Source updates use `mercury package prepare` to export only product files after coverage, link and
  leak checks. Run `mercury package build` or `mercury release` explicitly for development tests.
  Terminal updates show concise stages; `--verbose` shows all details. Scripts retain the raw output.
  Each fetch, verification, comparison, preparation and installation has a 180-second deadline,
  adjustable with `--timeout SECONDS`. Timeout cleanup adds up to five seconds. Full diagnostics stay
  in the update log. A staged
  update is labelled staged; an installation failure reports where `current` actually points.
  Older updaters may still run the full suite once. To bypass that old updater, update the distribution
  clone (`git pull --ff-only origin main` there), then run its `./install.sh --upgrade`.
  Later channel updates use the faster verified-release path.
  `--defer` keeps sessions running and stages a pending release instead (`<install root>/pending`);
  `--activate-pending` activates only when idle. `--activate-now` publishes immediately while existing
  sessions keep their version. A normal update also verifies and activates an existing pending release
  before checking the channel. `--check` only reports:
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
  With no `update.conf` and no explicit channel, a publishing home is selected automatically: it must
  contain `bin/mercury`, `packaging/manifest.tsv` and the source-only `packaging/frozen-repo/install.sh`
  and `pre-push`. The command prints `SOURCE_DEFAULT home=... evidence=...`, uses the existing source
  update checks and session shutdown policy, and writes no configuration. Consumer copies lack those
  source-only tools and still need a channel. Any existing configuration (including empty/invalid
  configuration) or explicit channel prevents this fallback; a broken channel never selects local code.
  `--source` with `--from`/`--save` is refused. Existing workspaces and development source files are
  never touched (an inherited `MERCURY_HOME` — legacy alias of `MERCURY_COLLAB` — that is not a Mercury workspace never becomes one).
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
  Release numbering starts at **v2.0**, advances through **v2.9**, then **v3.0**, and continues
  with one minor digit. Automatic numbering uses the highest new-format release; historical date tags
  remain intact. `--version vN.D` selects an explicit id; legacy date-form overrides remain supported.
  Identical bytes are a no-op whatever the version; a version id is never re-bound to different bytes;
  the source must be up-to-date with the installed snapshot unless `--allow-stale`. It never pushes:
  it prints `git push origin main --follow-tags` for the Operator.
- `mercury package inventory DIR` / `mercury package hash DIR` — the canonical inventory of a tree and
  its `inventory_hash` (mode-aware) plus the legacy `tree_hash`; `package status` treats a differing
  exec bit as CHANGED.
- `mercury package export|build|prepare|classify|status` — packaging, export verification, and drift tooling.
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

## Session layout

<!-- 2026-09-22 — protocol_version: 1: read-only engineering dashboard -->
<!-- 2026-09-22T19:04:49-05:00 — protocol_version: 1: dashboard row navigation and role control -->
Claude Code and Codex occupy the top left and right panes. Below them, the dashboard sits on
the left and live coordination logs on the right. The dashboard uses the project name and
hostname as its headline, with burnt-orange **powered by MERCURY** branding. It shows the
repository and local Git status when space allows, current task and next actor, team roles,
handoff acknowledgement, evidence labels, and a highlighted attention row.

One input label follows the most recently addressed agent, after its process status:
**Prompt** means a submitted Operator prompt; **Handoff** means Mercury successfully
sent an automatic task handoff. The next prompt or handoff moves or replaces the label.
Queued wakes, role notices and startup prompts do not move it. It observes the current
launch's native submission records, so typing a draft or redrawing the terminal does not
count. If a native session cannot be bound to this launch, Mercury leaves its prompt
unlabelled. Only the agent, kind and event metadata are saved for this display.
On narrow panes, the optional label is omitted before agent status.

<!-- 2026-09-22 — protocol_version: 1: regular-weight typography -->
All dashboard text uses regular weight. The body uses a softer foreground, while the project
name has brighter contrast; status lights keep their meaning and warning colors. Mercury does
not change the terminal font or font size. The portable tmux display uses the terminal's fixed
character cells, so it does not offer separate percentage font sizes for the name and body.

Every coloured light has a label: green means a verified running process or a clean Git status;
cyan identifies the current recorded stage/owner; amber means pending work or attention;
red means a confirmed unavailable process or repository conflict; grey means unknown/not recorded.
A running process is not proof that an agent is making progress. Process checks use the launch's
explicit project/session/pane binding and verify coordinator PID/start identity. On platforms
where agent identity cannot be established, the status remains unknown.

Apart from explicit row controls, the dashboard is read-only. Project identity comes from its validated record; workflow state
comes from HANDOFF.md and the current Operator request. Team roles and competition progress use
the public `mercury team status` view, without exposing sealed submissions or scores. Existing
projects without structured roles display UNASSIGNED; Mercury does not guess roles from prose.
A new Operator request cannot inherit an old task's DONE state. Parked plans remain parked.

CHECKS says NOT RECORDED when evidence is absent. A handoff's free-text verification is labelled
REPORTED, never promoted to a verified green pass. REVIEW PENDING means review was requested;
DONE alone does not establish independent acceptance. This release does not execute tests,
produce evidence receipts, infer token/cost statistics, or infer results from agent output.

<!-- 2026-09-23 — protocol_version: 1: numbered dashboard lines -->
Row controls: each visible dashboard line is numbered from top to bottom, including the header and
footer. Select the dashboard pane, then use Up/Down to move one line at a time. The selected number
has a bright cyan background, and its line has a softer highlight. Brackets around the selected number
also identify it in terminals without colour. Left/Right steps through that line's options, and **y** applies. Esc leaves
without changing anything; moving to another row discards an unapplied choice. Rows without options
say so. The team row cycles Codex leads, Claude leads, and unassigned. Applying records your change
through `mercury team set` with an expected revision, so a change made elsewhere in the meantime is
refused rather than overwritten, and the history names the Operator. The coordinator then prompts
both agents with their new roles. Choosing the current assignment changes nothing.

<!-- 2026-09-23 — protocol_version: 1 -->
The footer shows the running release, for example **powered by MERCURY v2.0**. It reads the
physical application snapshot, so an open session keeps its version when another release is installed.
Uninstalled source shows `dev`; missing or invalid installed version data shows `unknown`.
<!-- 2026-11-22 — protocol_version: 1 -->
A snapshot installed from an editable source tree has no release tag, so it shows its build date,
for example **powered by MERCURY build 2026-11-22**. `mercury --version` prints the same label for
the application running the command, followed by its build label, installation time and location.
It exits 1 when the version data is missing or invalid.
Beside the version, the footer (line 8 in the full layout) shows **ok** when the running release is
current, or **update now** when the configured Mercury repository has a newer release. It checks in
the background on launch and every five minutes. **unknown** means it could not establish the current
release status, for example while offline or without a configured channel. Narrow panes shorten the
branding to keep the version and status visible; very small panes prioritize the version. This status
uses Mercury's update repository and branch, independently of the project you are working on.
The agent assignment line (line 5 in the full layout) also offers **Single: Codex**, **Single: Claude**
and **Dual agents**, alongside its lead/reviewer choices. Use Up/Down to highlight it, Left/Right to
select an option, and **y** to confirm. The first single choice uses the saved lead, or Claude when
unassigned. Single mode labels the selected agent **SOLO** and the other **STAND BY**. The active agent
handles tasks without peer review; automatic handoffs and review plans pause. Both agents receive the
assignment; busy agents receive it at their next safe empty prompt. Their panes stay open. Document
updates and shutdown saves use the active agent. **Dual agents** restores the saved lead/reviewer
roles and normal collaboration. The mode remains selected across launches until you change it.
The top identity line offers **Update project documents** (shortened to **Update documents** in narrow
panes). Highlight that line with Up/Down, select the option with Left/Right, and press **y**.
Mercury invokes the current project's lead to refresh its repository documentation and owned project
records. With no assigned lead, Claude handles the update; the team assignment stays unchanged.
Only that agent receives the request. The dashboard shows delivery, acceptance and saving progress,
then **Project documents updated** after the agent acknowledges its saved checkpoint. Esc returns to
the dashboard. Both agents and the session remain open. Esc also cancels while waiting or saving;
timeouts or changed roles show a paused update. Document requests allow ten minutes for delivery and
ten minutes after acceptance to save. Invalid project/team records refuse the request; an active
competition must finish team selection first. Peer-owned documents and in-progress file claims are
preserved; the saving agent records any outstanding updates in its checkpoint.

The last line offers **Exit MERCURY**. Select it with Left/Right and confirm with **y**.
The dashboard clears and shows “MERCURY is shutting down” while it contacts the lead. If no lead is
assigned, Claude saves the documents without changing team roles. Confirmation
explicitly submits the request even when background auto-input is disabled. It waits for an idle, empty
agent prompt and shows the delivery status; unsent text and permission prompts are preserved. Only
after the lead confirms receipt does it show “updating project documents” while the current lead saves project documentation and a resume checkpoint. The reviewer stands by and
makes no documentation updates. After the lead finishes, it shows “bye for now”, then “MERCURY”,
closes both agents and this project's tmux session, and clears its runtime PID records.
The tmux server exits when its last session closes; other sessions remain open. Esc cancels while
waiting or saving. If delivery, receipt or saving does not finish within its three-minute window, shutdown pauses and Esc returns to the
dashboard. If the updater is busy, the paused screen offers **Force shutdown**: select with Left/Right
and confirm with **y**. Mercury sends Esc to the updater, waits for an idle, empty prompt, and submits
a fresh document-save request. The same option is available after a save timeout. It still waits for
the documents to be saved before closing; drafts and permission dialogs remain protected. A role
change pauses shutdown so you can start it again under the new lead. Your documents and history remain
available on the next launch.

<!-- 2026-09-23 — protocol_version: 1: compact recovery and tmux input -->
Force shutdown remains visible in compact dashboards, down to four lines. Scrolling or selecting
text in an agent pane may open tmux copy mode; background messages wait until normal input resumes.
An explicit document update or exit closes that copy view before checking the updater's current
prompt. This does not interrupt the agent; interrupting busy work still requires force confirmation.

State collection runs separately with bounded probes; Git status is cached for ten seconds,
uses local refs, performs no network fetch and disables optional Git locks and filesystem-monitor
hooks. Collector failures show STATUS STALE and remove green health styling from old observations.
The displayed observation age refers to the snapshot, not to agent activity. Missing state remains
explicitly unknown. The panel never runs doctor, scans full logs or writes project state on refresh.

<!-- 2026-09-22 — protocol_version: 1: compact dashboard rows -->
Wide panes normally use eight rows: identity, repository, task, stage/handoff, team, checks/review,
attention, and Mercury signature. Related fields share a row only when both fit; narrower panes
split them. Extra room can show reported check evidence or a longer attention explanation, but
the frame never adds empty padding to fill a tall pane. Small panes prioritize task, next actor,
evidence labels and attention. Long text is clipped with an ellipsis. Select the panel and use
tmux's zoom key (normally prefix then z) to see more. Arrow keys drive the row controls; NO_COLOR,
basic colour, 256-colour, truecolour, Unicode and ASCII fallbacks are supported. Changes refresh
automatically; the layout of the surrounding tmux panes is unchanged.

New sessions give the bottom dashboard and log panes eight lines, leaving the remaining height
for Claude Code and Codex. Very short terminals use fewer bottom lines to keep the agent panes larger.
You can resize the panes at any time; attaching to an existing session preserves its layout.

## Requirements & sizing

- `tmux` on PATH; 3.0+ recommended. The default bottom row uses `split-window -l 8`.
  Explicit percentage overrides use `-l N%`, with `-p` as a fallback for pre-3.0 tmux.
  This avoids tmux 3.4's broken `-p` handler, which fails with `size missing`.
- `bash` 3.2+ — macOS stock `/bin/bash` 3.2.57 works (the launch path is verified under a real
  bash 3.2.57; pre-4.4 bash fatals on empty-array expansion under `set -u`, so launch-path scripts
  guard those expansions — see the T21 suite family).
- The two agent CLIs on PATH: `claude` and `codex` (override with `MERCURY_CLAUDE_BIN` /
  `MERCURY_CODEX_BIN`).
- Set `MERCURY_LIVE_PERCENT` to override the eight-line default with a percentage of the window.

## Troubleshooting

- `size missing` at launch: the install predates the tmux-3.4 split fix (2026-07-13). Update the
  install from a current source (`mercury update --confirm`) or reinstall from the repo.
- `names[@]: unbound variable` at menu render (macOS, fresh install): the install predates the
  bash-3.2 empty-array fix (2026-07-16). Update from a current source or reinstall from the repo.
- `mercury: session 'mercury' already running - attaching.` into an empty or broken layout: a stale or
  half-built tmux session is present — run `tmux kill-session -t mercury`, then launch again. Current
  versions remove half-built sessions automatically when session setup fails.

<!-- 2026-09-12T00:10:29-05:00 — protocol_version: 1: repair rollback recovery-path contract -->

## Competition and changing the team
Menu **0** offers Claude lead, Codex lead, or **Competition** in the agent selector (Space/arrows).
Competition leaves both roles unassigned. Mercury guides independent blind passes of the first real
task, holds both submissions until both are committed, and then guides independent scoring of both
solutions. The shared rubric covers understanding, correctness, completeness, verification and
maintainability. The same winner in both evaluations becomes lead; the other agent becomes reviewer.
For ties or disagreement, Mercury has the agents present their evaluations for you to choose.

After selection the competition ends. The team combines the strongest parts of both solutions and
works together. Tell either agent whenever you want to change roles, or change them on the dashboard's team row;
either way Mercury records it with `mercury team set` (or `set unassigned` to clear both roles),
prompts both agents with their new roles, and the agents coordinate the handoff. The durable authority is
`$MERCURY_COLLAB/state/team.json`, exposed through `mercury team status`; the initial registration
remains historical context. `mercury team guide` provides the exact submission, scoring and role-change
commands. Phase changes wake both panes using the existing handoff transport; disabling automatic
handoff leaves the workflow available through the commands. Same-account agents must honor the blind
pass rules: command gates are not filesystem isolation. No additional judge account or model is needed.
