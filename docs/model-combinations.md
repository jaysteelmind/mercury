# Model combinations and repository coordination

protocol_version: 1
author: codex
updated: 2026-09-17T16:42:08+00:00
status: proposed; independent design review pending; runtime support is not implemented

## Scope and current state

The Operator is hardening Mercury documentation and its dual-workspace rules on another machine. This machine owns planning and testing combinations of foundation-model and local-model participants using the forthcoming jAiHarness CLI. Work must converge through ordinary commits to Mercury main without overwriting the other machine's changes.

Here “foundation” means a remotely served foundation-model participant and “local” means a locally served model participant. Harness choice and model hosting are separate settings: jAiHarness is not inherently a local-only runtime.

The verified baseline on 2026-09-17 is Mercury main `0415ebad42c97b96cf4759a4338d211ee12a00b8`. Package status reports the installed payload matches all 34 shipped files. jAiHarness is a separate repository, `jaysteelmind/jAiHarness`, at `980607176dbd369a89c527a7d884af353d6adf1f`; it is not a directory inside this Mercury checkout. These are observed baselines, not promises that remote main remains unchanged.

Mercury currently launches Claude Code and Codex. `MERCURY_CLAUDE_BIN`, `MERCURY_CODEX_BIN`, and their flags can change executables, but the coordinator still embeds these agents' names, prompt glyphs, readiness checks, and submission behavior. Binary substitution alone does not establish support for jAiHarness or two instances of the same CLI.

The inspected jAiHarness CLI has web and headless profiles. Its headless profile submits one fresh task, prints a final answer, and exits; its own documentation explicitly excludes interactive follow-ups. A TUI profile shown as an example is conditional on that profile being installed. Mercury's required persistent CLI integration remains pending the Operator's forthcoming CLI.

## Repositories and installation

| Surface | This server | Ownership |
| --- | --- | --- |
| Versioned Mercury project | `/home/strix/mercury` | Git commits, project docs, installable `dist/` |
| Live collaboration | `/home/strix/.mercury` | Batons, locks, logs, memory; never push |
| Installed runtime | `/home/strix/.local/share/mercury/current` | Versioned snapshot; update/package only |
| jAiHarness checkout | `/home/strix/projects/jAiHarness` | Separate Git repository and CLI development |

Make product changes in the tracked Mercury checkout, under `dist/bin`, `dist/templates`, and `dist/tests` in the current distribution layout. Do not treat a change to the live workspace copy as a committed product change. Re-evaluate these paths after the other machine's workspace hardening lands. Keep all coordination state in the current session's collaboration directory until a controlled relaunch establishes a new binding.

## Synchronization workflow

The Operator authorizes commits and ordinary pushes to Mercury main for this work. Before each change batch, fetch main, inspect incoming commits and instructions, and fast-forward a clean checkout. Before publishing, fetch again; if main moved, reconcile local commits with the new base and repeat checks affected by that reconciliation. Never force-push shared main, auto-resolve substantive conflicts, or bundle the other machine's work into our commit. If GitHub rules require a reviewed PR, report the rejected push and follow that policy rather than bypassing it.

On this server GitHub CLI has a usable login, while plain Git HTTPS initially lacked a helper. The following uses that existing login without placing tokens in URLs or files:

```sh
cd /home/strix/mercury
git -c credential.helper= -c 'credential.helper=!gh auth git-credential' fetch origin main
git status --short --branch
git log --oneline HEAD..origin/main
# Only when clean and fast-forwardable:
git merge --ff-only origin/main
```

After review, use an explicit push refspec `HEAD:main` with the same credential helper. A rejected non-fast-forward push requires another fetch and reconciliation. Record the resulting commit hash in the local handoff. Check main at task start, before edits, before push, and when notified of upstream changes; no unattended updater is installed by this planning task.

For an incoming runtime change, inspect its new instructions, run relevant `dist/tests/*.test.sh` and the required package checks, then use the update path:

```sh
/home/strix/mercury/dist/bin/mercury update --dry-run \
  --source /home/strix/mercury/dist --workspace /home/strix/.mercury \
  --project /home/strix/mercury --profile generic
# After checks pass, apply the already-authorized update:
/home/strix/mercury/dist/bin/mercury update --confirm \
  --source /home/strix/mercury/dist --workspace /home/strix/.mercury \
  --project /home/strix/mercury --profile generic
```

Do not edit the installed snapshot directly. Record installed version and package status after updating. An already-running coordinator may retain old code; schedule a checkpoint and controlled relaunch before claiming that the live session exercises the new runtime. Do not terminate the active collaboration in the middle of a baton.

## Proposed participant configuration

Use exactly two independently identified participants. Each participant needs a stable identifier for batons and shards, a CLI adapter, an executable and argument vector, a model identifier and hosting mode, a working directory, and an isolated session/state namespace. Secrets remain outside checked-in configuration. Select a pair before launching; freeze the effective configuration for that session so a config edit cannot redirect an in-flight baton.

| Pair | First participant | Second participant | Required evidence |
| --- | --- | --- | --- |
| Foundation/local | Existing foundation CLI | jAiHarness with local endpoint | First integration target; swap implementer/validator roles |
| Foundation/foundation | Two foundation configurations | Distinct session for second participant | Existing Claude/Codex regression plus same-CLI identity isolation |
| Local/local | jAiHarness local configuration | Independently configured jAiHarness session | Two-session routing and shared-resource contention |

These are requirements, not a supported config syntax. Final file format and field names follow independent design review and the new upstream workspace rules. Both orientations of mixed pairs must work. Participants may use the same model, but must never share their session identity, baton destination, or mutable per-agent storage.

Keep role (implementer/validator), participant identity, CLI behavior, and model deployment separate. Adapters own startup arguments, readiness, submission, completion/error detection, interruption, resume, and shutdown. Common coordination owns baton validation and delivery bookkeeping. Preserve the existing pair through an explicit compatibility/migration decision; do not rename live logs or batons in place.

## jAiHarness integration gate

Confirm the executable/version, startup arguments, workspace/profile selection, model/endpoint selection, persistent follow-up interface, resume semantics, readiness/busy signals, approval requests, cancellation, error/exit reporting, and state-directory isolation with the CLI owner. Prefer documented machine-readable signals where available. Do not guess terminal prompt strings or send Claude/Codex permission flags to jAiHarness.

Decide how the adapter handles a crash between accepting a prompt and acknowledging it. Duplicate delivery must not execute a task twice; if the CLI cannot prove acceptance, park ambiguous work for reconciliation. A one-shot headless adapter would need an explicit persistence and delivery design and is not a substitute for proving the forthcoming interactive CLI works.

## Tests-first milestones

1. **Repository alignment and design:** land the synchronization/run plan; reconcile with upstream documentation/workspace changes; agree participant identities and CLI interface before runtime edits.
2. **Participant configuration:** add failing hermetic shell tests before implementation for all pair combinations, invalid or duplicate IDs, absent executable, unsupported adapter, invalid model configuration, literal arguments containing spaces/metacharacters, secret redaction, and isolated state. Invalid setup must fail before leaving partial tmux sessions.
3. **Adapter and routing:** use fake CLI fixtures to prove busy/readiness, submission, acknowledgment, retry after failure, crash recovery, pause/resume, approval pauses, and cleanup. Prove no cross-delivery or duplicate work with identical CLI executables. Exercise handoff, observer/presence routing, plan walker, doctor, session archive/restore, templates, and package export together where changed.
4. **Foundation/local live trial:** once the CLI gate passes, run the same small coding task with an intentional defect and independent validation; swap roles, interrupt/resume once, and confirm the validator can reject the implementation. Record exact commits, configs without secrets, transcript/log artifacts, model IDs, resource use, and failure outcomes.
5. **Foundation/foundation comparison:** run the same task and checks with two foundation participants; establish regressions against existing behavior and compare completion and validation quality.
6. **Local/local:** repeat with two isolated local sessions, including endpoint unavailability and resource contention. Define timeouts that surface failure rather than silently changing models.
7. **Release validation:** an independent validator tries to break the final behavior, package build/install checks pass, and a controlled relaunch proves the installed runtime. Only then document combinations as supported.

The current five shipped shell suites are first-contact, handoff, plan, plan-control, and walker. Extend behavior tests in that family; fake-CLI tests prove coordination, while real trials prove CLI/model interoperability. Passing one does not imply the other. Configuration, protocol compatibility, and local-model capacity remain open until tested.
