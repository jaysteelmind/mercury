# Mercury Remote 0.3.16 review

Reviewed December 10, 2026, across the full companion app: Swift scenes and native bridge; Mac windows; iPhone and iPad layouts; Vision Pro windows and immersion; shared JavaScript, HTML, and CSS; relay authentication and requests; terminal input and capture; conversations and usage; cutoff enforcement; assets and Git comparisons; the VS Code extension; and Xcode/installer configuration. Mercury's wider collaboration engine was consulted for launch and audit contracts, but was not subject to a full independent review here.

## Findings addressed

- **0.3.21 — review scopes.** Added This task / Whole branch / Uncommitted controls to the shared review window. The relay follows matching task handoff worktrees within the same Git repository, resolves a recorded or branch-creation baseline, and pins the comparison identity between file listing, diffs, and VS Code. Missing task baselines fail clearly; obsolete responses and previous file lists cannot overwrite a newer scope. Existing dirty edits at task start are not isolated without a clean task worktree.

- **0.3.20 — terminal scrollback.** Removed the relay's fixed 300-line capture cutoff, including input echo, so available tmux history is retained. Fullscreen wheel/swipe navigation requests immediate screen echo; scrollbar edge drags send one bounded navigation batch per edge, and Older / Newer controls expose the agent-owned history. Regression checks cover history beyond 300 lines, cursor placement, wheel forwarding, and preventing repaint-driven scroll loops across all four layouts.

- **0.3.19 — Mac launch window.** Code Review was a restorable SwiftUI scene and could return as the only window at launch. On Mac it is now an explicitly opened, nonrestorable auxiliary window, leaving the main workspace as the only app scene. Existing review windows are reused, minimized reviews are restored when requested, and closed reviews release their controller. iPhone/iPad sheets and Vision Pro scenes retain their existing behavior.

- **0.3.18 — output links.** Conversation and terminal output previously rendered addresses as inert text, while native navigation was blocked. Web addresses now become selectable links, including URLs split across ANSI color runs, and a validated HTTP/HTTPS native action opens the default browser. Keyboard activation does not send Enter to the terminal. WebKit coverage checks both agents, punctuation, balanced parentheses, unsafe schemes, literal HTML, copying, text selection, and all four platform layouts.

- **0.3.17 — rolling usage.** Toolbar totals now cover the last six hours, with no lifetime counter duplicated in the dialog. Codex reads cumulative-counter deltas incrementally; all agents expire old usage while idle. Resume cannot erase the window or bypass its limit. Regression coverage includes six-hour boundaries, duplicate counts, partial records, file truncation, relay restart, and legacy resume baselines.

- **Follow-up — Codex after moving a project.** The process working directory changes when a folder moves, while Codex's index retains the old name. Resolution now recognizes old paths that still resolve through symlinks to the same directory, while retaining the unique visible-reply check. Regression coverage verifies renamed paths and rejects ambiguous conversations.
- **Follow-up — Claude appeared behind the terminal.** Mid-turn human corrections are stored as `queued_command` attachments and were omitted. They now appear as user messages, without their internal system-reminder wrappers. Claude's active question chooser can precede its saved transcript; it is now shown as a temporary waiting-for-answer entry using only the currently visible chooser. Tests cover human/agent separation, prompt deduplication, and appearance/removal in relay snapshots.
- **High priority — visionOS compilation.** Importing RealityKit made the unqualified `Scene` return type ambiguous. The app now explicitly uses `SwiftUI.Scene`; the release checks compile the visionOS and iOS targets as well as macOS.
- **High priority — cutoff enforcement.** Sending Escape and disabling tmux input did not stop an agent that ignored keyboard input. The Linux relay now suspends the agent's local process tree under Mercury's waiting shell. It records process identities in tmux before signaling, so Resume survives a relay restart and avoids signaling a reused PID. Processes already suspended elsewhere are not claimed by the relay. A failure in one pane does not skip the other panes.
- **Medium priority — false frozen confirmation.** If suspension is unavailable, the toolbar and banner now say **Input locked**, with an explicit error. The input lock remains engaged. The relay retries suspension while the cutoff is latched.
- **Medium priority — Codex discovery.** Usage discovery previously searched only children of the pane process. A directly launched Codex process could therefore be missed. Discovery now includes the pane process itself and still rejects ambiguous multiple rollouts.
- **Medium priority — Symi accounting.** Native millisecond timestamps were ignored, and overlapping captures could count the same request again. The reader now understands native timestamps and deduplicates identical records across captures. Tests use the compressed native format.
- **High priority — input after a failed request.** Queued characters and Enter could still be delivered after an earlier part of the command failed. A failed request now cancels the remaining queued command input. Stop, Escape, and Ctrl+C remain available, and a fresh attempt can be entered after the failed queue clears.

The relay now defaults to 50 million tokens over six hours for both Claude Code and Codex, including cache reads. Claude retains its separate minute limits of 750,000 excluding cache reads and 3 million including them. Saved user overrides retain their original values and counting method. The toolbar and watchdog use the same live Claude and audit records, deduplicated by provider request. Codex reads current deltas on every poll.

## Validation

The relay integration suite covers isolated tmux sessions, authentication, project/launch attribution, input ordering and real terminal echo, usage, independent host enforcement, resume after relay restart, PID identity mismatch, suspension failure, file scope, Git comparisons, and dashboard changes. Run it on Linux with tmux, Git, Python, and zstd installed:

```sh
python3 -B dist/packaging/remote/test_relay.py -v
```

The reproducible WebKit smoke test covers all four platform layouts, Enter versus Shift–Enter, preservation of drafts through hide/detach/redock, iPad layout switching, spatial window requests, terminal width, and global display settings. Install Playwright in a separate test directory and pass its installed module path:

```sh
node dist/packaging/remote/test_workspace.cjs /path/to/node_modules/playwright
```

Additional WebKit regression checks exercised conversation scroll stability and historical agent roles, typing batches and delayed snapshots, approval visibility and colors, code comparison sizing and scrollbars, theme switching, session discovery, and Freeze/Resume/error controls on Mac, iPhone, iPad, and spatial layouts. The VS Code extension was exercised against a temporary Git repository for editable diffs, opt-in automatic opening, and suppression after local saves.

Release validation includes Xcode compilation for universal macOS, iOS Simulator (shared iPhone/iPad target), and visionOS Simulator; package payload/version inspection; source inventory verification; and installer checksums. The release workflow is linked from the GitHub release. Browser simulations and compilation do not substitute for physical-device testing.

## Remaining limits

- Vision Pro projects WebKit snapshots onto curved reading surfaces. Native interaction temporarily uses a flat surface to preserve WebKit hit testing. Verify text orientation, drag tracking, focus transitions and the frame on a headset.
- Codex uses an open rollout when available. The follow-up relay fix supports shared-server terminals by consulting the read-only native index and requiring a unique substantial public reply currently visible in the pane. It reads public assistant messages directly from the matched rollout. Missing or ambiguous matches remain unavailable; an automatic numeric cutoff cannot operate without usage telemetry. This fallback depends on visible reply content, so it may be unavailable while a pane shows only a menu or tool output.
- A shared-server Codex terminal cannot be fully stopped by suspending its local TUI. The follow-up fix detects that connection and reports **Input locked**, without suspending the shared daemon or claiming that inference is frozen. A guaranteed thread-level cutoff for that configuration remains outstanding.
- The cutoff requires a modern Linux kernel with process handles and Mercury's normal waiting-shell launcher. [tmux automatically continues a stopped direct child](https://github.com/tmux/tmux/blob/master/server.c), so an agent that replaces that shell cannot be certified as suspended by this mechanism. The app reports that failure. Privileged or detached external jobs are outside the guaranteed process tree; provider requests already in flight cannot be canceled by suspending local processes.
- Git comparison uses locally available parent/default branch references. It does not fetch GitHub or infer a pull request's nondefault base branch.
- The testing Mac installer is unsigned; physical Apple hardware, notarization, and App Store/TestFlight deployment are separate validations.
