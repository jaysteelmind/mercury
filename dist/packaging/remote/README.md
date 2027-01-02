# Mercury Remote

A standalone app for macOS, iPhone, iPad, and Apple Vision Pro. Each Mercury host runs a small Python relay alongside tmux. The Apple apps connect to it over Tailscale HTTPS and list sessions from every saved host.

**Sessions** lists each project above its host. The relay checks the matching Mercury project record on refresh, so a name set or changed after launch appears without reconnecting. It falls back to the launch name, repository folder, then tmux name. The app displays generated timestamps as **Untitled session** and adds a short session number for duplicate names on one host. Routing uses the host and session ID. Update the relay to pick up names finalized after launch.

See the [0.3.16 code review](REVIEW.md) for reviewed areas, fixes, validation, and remaining limitations.

Web addresses in conversation and terminal output are clickable and open in the device’s default browser. HTTP/HTTPS links preserve terminal colors and remain selectable and copyable. Opening a link does not send input to an agent or replace the Mercury workspace.

Conversation mode shows Claude's replies, your messages and peer handoffs. It hides internal skill instructions and unattributed Claude input. Claude's structured questions and option labels stay in the history when recorded. A question available only from the terminal screen appears temporarily.

Typing or sending brings Conversation back to the latest message. Rotating the phone follows the bottom or keeps your place in earlier text. **New messages ↓** and **Question waiting ↓** appear only when new content arrives while you are reading earlier messages. The question button scrolls to the new question and briefly highlights it. Live Claude **Ask** menus appear with their choices and keys inside Conversation, even before the transcript catches up. You can scroll back to earlier messages without leaving the question.

### Attach a file to a conversation

Use the paperclip, drag files into the message box, or paste an image or file from the clipboard. The clipboard must provide a file or image, so export other objects to a file first. Plain text pastes into the draft as usual. You can remove individual attachments with the × beside the filename. The app holds your choices locally until you press **Send**, Enter, or the phone keyboard’s send key. Shift–Enter adds a line. Attachments do not transfer between windows.

Each message can carry up to eight nonempty files totaling 16 MiB, with or without a written question. On Send, the updated relay saves them in a new private folder under the selected Mercury project's `artifacts` directory. It sends the agent the paths and your message in one turn. Filenames are numbered and special characters are replaced. The agent needs a reader for the format. No file bytes go into the terminal. A network interruption can leave delivery uncertain, so check the conversation before retrying.

Update the relay on each host for this feature. Existing authorized relay users can upload files and access project artifacts. Uploads remain on the host until you delete them. Only attach content you intend to share with that project and its agents.

Type `/model` and press Enter in Conversation or Terminal. A recognized live menu temporarily takes over just that agent's pane. Use the arrows to move, Enter to confirm or Esc to cancel. Claude also offers **Session only** when supported. The app keeps your draft and returns to your previous view. If a prompt uses unfamiliar instructions, open Terminal to check it directly. The relay rejects chat submissions while it detects a pending Claude question.

Both agent panes show recent peer notes marked **Automatic delivery suppressed** when Mercury logged a note and withheld the automatic notification. The label describes the notification only. An agent may still read the log independently. Viewing a note never sends it, assigns work or wakes an agent. The relay matches the author's timestamped note to a suppression event for this launch within ten seconds. It omits ambiguous matches and presence updates. Each pane keeps the latest 24 peer messages separately from ordinary chat.

For Codex terminals connected to a shared app server, the relay checks Codex's read-only session index when the terminal holds no rollout file. It requires a unique match to a public reply or a long exact excerpt visible in the pane. The comparison treats Markdown list markers and their rendered bullets as equivalent, including in wrapped replies. It also allows for clipped replies and intervening tool output. It never selects a conversation merely because it is the newest one in the project. Missing or ambiguous matches remain unavailable. Public assistant replies are read directly from that rollout, excluding reasoning and tool activity. These relay changes work with existing Conversation clients.

For shared-server Codex, suspending the terminal does **not** suspend the shared inference server. The relay reports **Input locked** if it cannot enforce a full process freeze; it does not suspend the shared server, which could stop unrelated conversations. A thread-level server cutoff is still required for a guaranteed stop in this configuration.

## Install on a Mac

1. Download the `.pkg` and `SHA256SUMS.txt` from the [Mercury Remote GitHub release](https://github.com/jaysteelmind/mercury/releases/tag/mercury-remote-v0.3.34-build60).
2. Put both files in the same folder and run `shasum -a 256 -c SHA256SUMS.txt` there to verify the download.
3. Open the package to install **Mercury Remote** in **Applications**. The universal package supports Apple silicon and Intel Macs running macOS 13 or later. Xcode is only needed to build it from source.
4. Connect Tailscale, launch Mercury Remote, and choose **Hosts** to add the relay's Tailscale device name or its full HTTPS Serve address. Use the Tailscale account allowed by the relay. [Install the relay below](#install-the-linux-relay).

The GitHub prerelease package is unsigned and intended for testing. macOS may block it on first open. On a Mac where you trust the download and local policy permits it, see Apple's instructions for the per-item **Open Anyway** option. For routine distribution, build the signed and notarized package below. [Apple's Gatekeeper instructions](https://support.apple.com/en-us/102445)

### Build the distribution package

On a Mac with Xcode 16 or newer, install your organization's **Developer ID Application** and **Developer ID Installer** certificates with their private keys in your keychain. Store a notarization profile with `xcrun notarytool store-credentials mercury-remote` and follow Apple's prompts. Run these commands from the Mercury checkout, using the certificate names from your keychain. [Developer ID certificates](https://developer.apple.com/developer-id/) · [Apple's notarization workflow](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)

```sh
export MERCURY_APP_SIGN_IDENTITY='Developer ID Application: Your Organization (TEAMID)'
export MERCURY_PKG_SIGN_IDENTITY='Developer ID Installer: Your Organization (TEAMID)'
export MERCURY_NOTARY_PROFILE='mercury-remote'
bash dist/packaging/remote/build-macos-pkg.sh ~/Desktop
```

The script builds a universal app, signs the app and installer, submits the package to Apple for notarization, and attaches the ticket. `--unsigned` is available for build and install testing. Use the notarized package for normal installations by colleagues.

### Build on GitHub Actions

Keep all Mercury Remote work on `feature/mercury-remote`. After pushing the verified source commit, run the following from the repository root with Git and GitHub CLI authenticated for the same repository.

```sh
python3 dist/packaging/remote/build-github.py
```

The helper reads the published version and build number from `App.xcconfig`. It uses a temporary `ci-mercury-remote-*` tag to run the Mac installer and iOS and visionOS checks, then removes that tag. The workflow lives outside the verified source tree because Mercury allows only CODEOWNERS under `.github`. Download the unsigned installer and checksum from the linked run. Publish releases against the source commit using permanent `mercury-remote-v<version>-build<number>` tags.

## Install the Linux relay

Set up one relay per Linux host. Run it as the same OS user who owns Mercury's tmux server. The relay uses Python 3.9+ and the standard library, with Linux 5.3+ process handles for the cutoff. The same source runs directly on ARM64 (`aarch64`, including NVIDIA DGX Spark) and x86-64 (Intel and AMD), with no compiler, wheel, or `pip install` step.

Install `zstd` as well if using Symi, whose native usage logs are compressed.

You also need tmux, Git, and Tailscale 1.104.4 or newer for Serve with a Unix socket. Install those tools for your host architecture, join the host to your tailnet, and enable HTTPS certificates there. Start Mercury normally. [Tailscale Serve setup](https://tailscale.com/docs/features/tailscale-serve) · [Tailscale release requirement](https://tailscale.com/security-bulletins#ts-2026-016)

On a new host, check out the Mercury Remote branch as that user.

```sh
git clone --branch feature/mercury-remote --single-branch \
  https://github.com/jaysteelmind/mercury.git ~/mercury-remote
install -d -m 700 ~/.config/mercury-remote ~/.config/systemd/user
```

On a systemd host, save this as `~/.config/systemd/user/mercury-remote.service`. Replace `you@example.com` with the exact Tailscale login that should be allowed to connect. Add one `--tailscale-user` argument per allowed colleague. If you are switching an existing relay from tmux to systemd, stop the old relay first so systemd can take over the socket.

```ini
[Unit]
Description=Mercury Remote relay

[Service]
UMask=0077
UnsetEnvironment=TMUX TMUX_PANE
ExecStart=/usr/bin/python3 -B %h/mercury-remote/dist/packaging/remote/relay.py --listen-unix %h/.config/mercury-remote/relay.sock --tailscale-user you@example.com
Restart=on-failure
RestartSec=2s

[Install]
WantedBy=default.target
```

Enable the service and allow the user service manager to start at boot without waiting for a login. The latter command requires host administrator access.

```sh
systemctl --user daemon-reload
systemctl --user enable --now mercury-remote.service
sudo loginctl enable-linger "$(id -un)"
```

If the host lacks systemd, run the same Python command in a dedicated tmux session or use the host's service manager. For a custom Mercury tmux server, append `--socket /absolute/path/to/tmux.sock` to the relay command.

Check `tailscale serve status` for existing services, then point Serve at the private socket. Mercury Remote uses port 8444 by default for short device names.

```sh
sudo tailscale serve --bg --https=8444 "unix:$HOME/.config/mercury-remote/relay.sock"
tailscale serve status
```

Connect Tailscale on a client device. Open the HTTPS address printed by Serve with `/v1/sessions` appended. A JSON session list confirms that the relay accepted the connection, including when the list is empty. In **Hosts**, enter just the Tailscale device name. Mercury Remote uses MagicDNS for new devices and remembers a saved relay's port. For a new name it tries 8444 first, then 8443 if the connection or TLS check fails or the response is not a session list. Both ports require valid HTTPS. If 8444 is occupied, use 8443 in the Serve command above. To select a specific port, enter `name:port` or the full Serve URL. An explicit port or an access denial stops automatic discovery. For service logs, run `journalctl --user -u mercury-remote.service`. [MagicDNS documentation](https://tailscale.com/docs/features/magicdns)

An allowed account can read Mercury sessions and send terminal input. The tailnet's access rules must also allow that account to reach the Serve port. Tagged clients without a user identity cannot authenticate to the relay. In this setup, the app uses the account's existing Tailscale connection and needs no relay token. [Tailscale Serve identity headers](https://tailscale.com/docs/features/tailscale-serve#identity-headers) · [Tailnet access controls](https://tailscale.com/docs/features/access-control)

To update a systemd relay installed as above, run these commands as the relay user. The service reads the updated Python source on restart.

```sh
git -C ~/mercury-remote pull --ff-only
systemctl --user restart mercury-remote.service
systemctl --user status mercury-remote.service
```

If an older relay reports **tmux is unavailable** while `tmux list-sessions` still works, check the relay's file count and logs. Earlier Codex readers could leave SQLite connections open until the relay ran out of file handles. This also interrupted the host's usage cutoff checks. Update and restart the relay as above. The tmux sessions stay running and the Apple app needs no rebuild for this fix.

```sh
pid=$(systemctl --user show mercury-remote.service --property MainPID --value)
ls -1 "/proc/$pid/fd" | wc -l
grep 'Max open files' "/proc/$pid/limits"
journalctl --user -u mercury-remote.service -n 10
```

### Agent intervention requests

A shared marker lets agents choose urgency explicitly. [Claude hooks](https://code.claude.com/docs/en/hooks) and [Codex notifications](https://developers.openai.com/codex/config-advanced/) cover provider-specific events. Mercury needs the same operator decision signal from either agent.

| First line of a public agent reply | Meaning |
| --- | --- |
| `[[MERCURY:ALERT]] Choose the target branch before I continue.` | Amber. A decision is needed. |
| `[[MERCURY:ALARM]] Writes stopped after a failed integrity check. Review recovery.` | Red. Urgent intervention is needed. |
| `[[MERCURY:CLEAR]]` | The same agent has verified resolution. |

The [startup brief](../../templates/workspace/generic/STARTUP.md) teaches this convention. If an older installation or a project-specific STARTUP.md takes precedence, copy its **Operator intervention** paragraph into the brief the agents read. Running agents need that instruction once. Updating the relay alone does not change a pinned Mercury installation or send a prompt.

Keep the first line plain, with one space after the marker and up to 180 printable characters. Put details below it. Use no secrets. With transcript capture enabled, the relay samples launch-bound public replies independently of the token cutoff. It ignores user prompts, terminal contents and peer handoffs. Each agent has one active request until replaced or cleared. The relay holds it in memory and reconstructs it from recent messages on restart. A request outside that window may be lost. The optional `signals` array on session entries and snapshots contains the event ID, level, role and text. Earlier relays return no signals.

Tap the banner to open the agent. **Sessions** shows requests across hosts. On Mac, iPhone, iPad and Vision Pro use **Sessions → Notifications off** to opt in. The Watch uses **Enable alerts**. The CarPlay grid flags requests on the selected page. Tap **Sessions** for other hosts and **Read last reply** for voice playback. CarPlay notifications also depend on [Apple's notification settings](https://developer.apple.com/documentation/usernotifications/unauthorizationoptions/carplay).

Notifications omit the reason and project name. They require a connected or refreshing app and remain subject to Focus. These are advisory messages. A model can miss or misstate a problem. Receiving a marker never sends input, approves work, suspends a process or changes a cutoff.

### Apple Watch

1. Install watchOS support in Xcode. Set the same signing team on **Mercury Remote** and **Mercury Watch**. If you change the phone bundle ID, set the companion ID in `Watch/Watch.xcconfig` to match it and append `.watchkitapp` for the Watch product ID.
2. Run **Mercury Remote** on the paired iPhone. Install **Mercury** from the iPhone Watch app if automatic installation is off. Open Mercury on your Watch (watchOS 9 or newer). Swipe left or right between sessions on all reachable hosts saved on the iPhone. The Watch starts on the phone’s selected session when available. Swiping leaves the iPhone and CarPlay selections alone. Tap **Refresh sessions** to check for new sessions.
3. On iPhone, open **Sessions → Help & version → Set up Watch voice** and allow speech recognition. Use English (US) with on-device dictation available. The Watch uses its own microphone and Apple speech recognition on the paired iPhone. The CarPlay online setting has no effect on Watch audio.
4. **Status** asks the displayed session’s lead for a ten-word update when the input is clear. With no assigned lead, Status reports both agents without sending a prompt. If a new turn is unsafe, the Watch shows the current state and labels any excerpt as **Last reply**. Pending questions, alerts and pauses take priority. This fallback sends nothing and never substitutes an old answer for a dictated question. Tap **Talk to lead** and allow microphone access on your Watch. Speak when **Listening** appears. Tap **Done** or wait up to 18 seconds. **Cancel** discards the draft recording. The Watch sends the short recording to the iPhone for local transcription. Both apps remove their temporary audio files after use. Tap **Type instead** for the system keyboard or dictation.
5. Review the draft and session on your Watch. Tap **Send to lead** to submit, **Dictate again** to replace it, or **Cancel** to discard it. Use one line of up to 400 characters. The phone prefixes your question with **WATCH**, a request ID and instructions to answer in at most 10 words without tools. Longer replies remain in the conversation. It goes to a real agent and can cause actions. The Watch has no terminal controls.
6. Only **Status** and **Send to lead** use model tokens and appear in the conversation. The Watch checks for a reply for up to one minute and keeps it with the original page. For busy agents, pending approvals or missing replies, check the iPhone before retrying.

Tap **Enable alerts** on the Watch to receive notifications. Alerts continue to follow the iPhone selection and include up to six requests from other sessions. The Watch also reports token cutoffs. In the selected session with an assigned lead, questions from either active agent generate a Watch alert and an optional iPhone notification eligible for CarPlay. No ALARM or ALERT marker is needed. Watch notifications preview the question. Open Mercury on the Watch to read the longer excerpt and any choices. Answer pending prompts on the iPhone. Question text can contain private information. iPhone and CarPlay notifications keep the generic wording. The phone checks during workspace refreshes, active CarPlay refreshes and scheduled background refreshes. Enable Background App Refresh on iPhone for additional checks. [iOS schedules background refresh](https://developer.apple.com/documentation/backgroundtasks/choosing-background-strategies-for-your-app) and [Watch Connectivity](https://developer.apple.com/documentation/watchconnectivity/wcsession/updateapplicationcontext(_:)) delivers the latest state when possible. Alerts can be delayed or missed while disconnected or suspended. These are standard notifications subject to Focus and notification settings. The Linux cutoff still operates independently.

#### Watch installation fails integrity verification

After building for the physical iPhone, unlock the Watch and confirm it is available in Device Hub. Run this on the build Mac from the repository root.

```sh
python3 dist/packaging/remote/check_watch.py
```

The read-only diagnostic checks the latest Debug iPhone build in Xcode's default DerivedData directory. For a custom location, pass the absolute path to the iPhone `.app`. Check the reported build number. It checks both signatures, the companion IDs, the teams and the embedded Watch profile against the available physical Watch. It omits device identifiers, signing identities and raw profiles from output.

If the Watch is missing from the profile, [pair and register the Watch with Xcode](https://developer.apple.com/documentation/xcode/distributing-apps-to-your-development-devices), select the same development team with automatic signing on both targets, clean the build folder and run again. A successful local check cannot establish what the Watch actually installed or whether Apple accepted the certificate. For a remaining failure, collect the underlying error code from Xcode's installation details. See [Apple’s provisioning profile guide](https://developer.apple.com/documentation/technotes/tn3125-inside-code-signing-provisioning-profiles).

### Optional Tesla dashboard

For parked use, the [browser dashboard](TESLA.md) shows session status, agent meters, questions and alerts. It runs separately from the Apple apps. A trusted computer publishes read-only summaries over authenticated HTTPS. It is off by default and has not been tested in a vehicle.

### Siri and CarPlay

On iPhone, update the app, connect Tailscale and select a Mercury session. Siri Shortcuts use the saved hosts and most recently selected voice or phone session. Try **“Siri, check Mercury Remote status”**, **“Next session in Mercury Remote”**, **“Read the last reply in Mercury Remote”** or **“Talk to Mercury Remote”**. Siri may require authentication. A session change from Siri affects the voice target. Select a phone tab again to set the target from the phone.

For direct dictation with Siri, [hold the steering-wheel voice button until the Siri tone](https://support.apple.com/guide/iphone/use-siri-in-your-car-iph0aa8c80e6/ios). Say **“Ask the lead in Mercury Remote”** or **“Ask the reviewer in Mercury Remote”**. You can also say **“Talk to the lead in Mercury Remote”** or **“Talk to the reviewer in Mercury Remote”**. Dictate a message when prompted and check the recipient and readback before confirming. These use the iPhone’s Siri settings. They are separate from the CarPlay Talk buttons.

After **Talk to Mercury Remote**, say **Status**, **Tokens**, **Read the question**, **Next session**, **Previous session**, **Last reply**, **Options**, **Option two**, **Message how are tests going?**, or **Pause agent**. Prefix a command with **Claude** or **Codex** to override the active agent. Status reports the relay’s process state. Running can include an idle agent. A reply reads up to 420 characters. Choices refer to a simple consecutive numbered list in the latest chat reply, never an interactive terminal menu. Pause uses the manual freeze control. Resume from the full app.

Messages require this release’s updated Linux relay and an empty recognized Claude or Codex composer. Review the spoken host, session, agent, and message before confirming. Only say **Confirm** to send in CarPlay. Confirmations expire at the relay after 60 seconds. Reject a stale choice or unclear instruction. Keep deployments, permission prompts, sensitive replies and complex decisions for when parked. Messages are real agent instructions and can result in changes. No new login or Tailscale service is needed.

[Apple makes App Shortcuts available automatically](https://developer.apple.com/videos/play/wwdc2023/10102/). While parked, open the iPhone Shortcuts app, find **Mercury Remote** and run **Session status**. If that works but Siri misunderstands you, try **“Mercury Remote lead”** or **“Mercury Remote reviewer”**. Alternatively, [name a personal shortcut](https://support.apple.com/guide/shortcuts/run-shortcuts-with-siri-apd07c25bb38/ios) using **Ask the lead** with **Ask Each Time** for the message. Test it with the phone unlocked first.

#### Optional CarPlay display

1. Request the [Apple CarPlay entitlement](https://developer.apple.com/carplay/) for voice-based conversation on your bundle ID. Private installation also requires Apple's permission and a matching provisioning profile. Leave the build setting off for regular iPhone development and Siri.
2. With the approved team and profile selected, create `LocalCarPlay.xcconfig` beside `App.xcconfig` in your Xcode copy with the single line `MERCURY_CARPLAY = YES`. Use Xcode 26.4 or later and run on an iPhone with iOS 26.4 or later. Remove that local file to return to the standard build.
3. While parked, open **Sessions → Help & version**. To let Apple process both dictated messages and spoken confirmations on its servers, select **Allow Apple online speech recognition**. Enable it once even if you allowed online messages in an earlier build. Apple decides whether to use the network. Mercury omits host and session vocabulary hints in this mode. With the switch off, both steps require English (US) on-device dictation. Tap **Set up CarPlay voice** and grant microphone and speech access. These settings do not control Siri or Watch transcription.
4. For question notifications, turn on **Sessions → Notifications** in Mercury Remote on the iPhone and allow **Show in CarPlay** in the phone's notification settings for Mercury Remote. The active CarPlay app checks the selected session even without a Watch. This reads the relay and sends no prompts.
5. Open Mercury Remote in CarPlay. Use the chevrons to change sessions, or tap the Mercury icon to choose from the list. The header marks the current session with dots, switching to a counter above six sessions. Apple controls the [native grid](https://developer.apple.com/documentation/carplay/cpgridtemplate) and touch gestures.

- **Talk to lead** and **Talk to reviewer** use [Apple Speech](https://developer.apple.com/documentation/speech/sfspeechrecognizer/supportsondevicerecognition). Wait for the agent name and **Listening**, then dictate your message. Mercury prefers the car microphone when available. Mercury allows about 3.5 seconds of quiet during dictation. It ends audio after at most 45 seconds for a message or 15 seconds for confirmation and waits up to 6 more seconds for final words. If the microphone is silent or speech fails, use the Siri shortcut above. Test with the vehicle parked.
- After the readback, say **Confirm** to send, **Try again** to replace what you dictated, or **Cancel** to discard it. Mercury checks that the session and role still match. After the host accepts the message, **Sent · Waiting…** remains until the selected agent replies, becomes unavailable, or you leave voice mode. Cancelling the wait does not recall a sent message.
- CarPlay messages include a short instruction asking for one or two sentences suitable for speech. The readback contains your words. The 500-character relay limit includes the instruction. Siri uses the same format when the app has a connected CarPlay scene.
- **Set up CarPlay voice** checks permissions and refreshes shortcut parameters. Test audio separately while parked. **Starting mic** waits for input, with one restart allowed before **Listening**. An interrupted turn sends nothing. Reopen **Help & version** after a test for the latest input type, time, buffer count, peak level and result. This local diagnostic stores no words or audio. For silence, try **Use iPhone microphone for CarPlay** and check the reported route. Some cars may reroute playback or refuse the alternate input.
- **Read last reply** speaks up to 420 characters of the newest reply across agents. [Apple’s voice app guidelines](https://developer.apple.com/download/files/CarPlay-Developer-Guide.pdf#page=8) keep replies off the display.
- The four lower gauges are read-only. They show agent process states, the highest percentage of a total or rate cutoff, and pending requests. Ask Siri via **Talk to Mercury Remote** for **Tokens** or **Read the question**. An alarm or alert takes priority. Check interactive terminal prompts when parked.

The phone uses its existing relay URLs and Tailscale connection. While active, CarPlay refreshes the list once per saved host and reads one snapshot for the displayed session each cycle. If that session disappears, choose another from Sessions. Status and playback use snapshots without generating chat turns. Claude’s dim suggestion between the input rules counts as empty only at the start of the input line and with the recognized terminal styling. A draft or an interruption prompt blocks submission. The voice input guard retains one expiring offer per pane, consumes it under the relay input lock, and checks the current process, cursor and visible screen again. A separate terminal client can still race tmux input. No automatic message retries. Review the new voice input surface and test microphone routing, cancellation and interruptions on a parked vehicle before use.

### Find and save documents

Choose **Assets** in the active session. The drawer starts in **This session**, newest first. Use **Sort assets** to order by modified time or name in either direction. Select a file type to narrow the results, or choose **Refresh assets** after a new report is written. The relay sorts all matches before returning the first 2,000. In Shared folders, directories stay above files.

In **Conversation**, click a filename, path or local Markdown link. The app looks up the reference in Project, fetches that file in the background and opens its preview. Choose a folder if several names match. For a note outside Git, the relay recognizes a public agent reply that explicitly links a supported document under that same agent’s `notes/<agent>/` folder. Use the absolute path or the path starting at `notes/`. Put paths containing spaces in backticks. Auto-sharing excludes `.key` notes because that extension also identifies private keys. The relay makes these individual documents available in Project and, for recent edits, This session. This requires conversation capture and covers up to 128 distinct paths per agent in the recent conversation window. Move long-lived deliverables to `artifacts/`. User input, peer messages and arbitrary paths cannot grant access. Use **Download** to keep a separate copy.

The relay also recognizes a public reply ending a line with the author’s backticked notes directory and a colon, followed by a list of backticked filenames.

```text
Files in `notes/claude-code/`:
- `summary.pdf`
- `engineering summary.pdf`
```

Only the named documents are shared. A filename alone, a different agent’s directory or a later message cannot grant access.

| View | Files shown |
| --- | --- |
| **This task** | Documents changed since the verified Code Changes task baseline, including uncommitted work. Shared files qualify when the workflow lists them as delivery evidence or an artifact, or their folder or filename stem matches the task ID. Without a verified baseline, only task-linked shared files appear. |
| **This session** | Files modified since the running tmux session started. Edits by other people or tools count too. A copied file that retained an older timestamp may only appear in Project. |
| **Project** | Older and newer supported documents in the connected Git checkout, shared files and agent-linked notes. |
| **Shared folders** | Browse the collaboration directory’s `artifacts/` folder and any extra exports directly, including files outside Git. This also works with older relays. |

Select a name to preview or use its download icon to save a local copy. UTF-8 Markdown up to 1 MB opens as formatted text. Larger Markdown uses the system preview where supported. PDFs use Quick Look on Mac, iPhone, and iPad, and a PDF viewer on Vision Pro. Preview support for other types varies by device. The relay allows previews up to 16 MB and downloads up to 64 MB.

**Files in another checkout.** To share an individual document with all authorized users of a specific session, set its tmux option on the host. Use a JSON array of up to 128 absolute document paths. This command replaces that session’s previous list.

```sh
tmux set-option -t mercury-example @mercury-remote-documents '["/absolute/path/to/report.md"]'
```

The app reads the current file at each listed path. Project includes these files, and This session includes those modified since launch. Hidden paths, symlinks and neighboring files remain excluded. Remove the list with `tmux set-option -u -t mercury-example @mercury-remote-documents`. No relay restart is needed after changing the list.

**Host access.** Update the relay as well as the app to enable the three document views. Existing authorized session users gain read access to recognized Markdown, PDF, image, office, and text documents across the session’s Git worktree, including tracked and non-ignored untracked files. A `.mercury` workspace prefix is accepted for authorized delivery paths. Hidden files inside the workspace and symlinks are excluded. Project scans skip paths deeper than 31 components. Shared folders include all regular file types regardless of Git rules. To include an additional output directory, add `--assets mercury-example=/absolute/path/to/output` when starting the relay. Repeat for each additional folder or session. Only share directories your relay users may read.

## Build with Xcode

Use Xcode 16 or newer. The app targets macOS 13+, iOS 16+, and visionOS 2+. For visionOS development, use an Apple silicon Mac with the visionOS platform installed in Xcode. Build from a copy of the Apple project to keep Xcode's per-user files outside Mercury's verified distribution tree. [Apple's visionOS development guide](https://developer.apple.com/documentation/visionos/creating-your-first-visionos-app)

```sh
mkdir -p ~/Dev/MercuryRemote
cp -R dist/packaging/remote/apple/. ~/Dev/MercuryRemote/
open ~/Dev/MercuryRemote/MercuryRemote.xcodeproj
```

- **Mac.** Select the **Mercury Remote** scheme and **My Mac**, then Run. The built `Mercury Remote.app` can run independently of Xcode.
- **iPhone and iPad.** Add your Apple Account under Xcode Settings → Accounts. In **Signing & Capabilities**, keep automatic signing and pick your Team or Personal Team. Change the bundle identifier if your team cannot register the default. Pair the device, enable Developer Mode when prompted, select it as the run destination, and Run. A free Personal Team installs directly for private use. Its profiles expire after seven days, so rebuild and run again to renew. [Apple developer account overview](https://developer.apple.com/help/account/basics/about-your-developer-account/) · [Enable Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)
- **Vision Pro.** Use the **Mercury Remote** scheme and choose the native Apple Vision Pro Simulator or your paired Vision Pro in Xcode. Sign the app with your development team and follow Xcode's Developer Mode prompts for the physical device. [Run on a simulator or device](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices)

Connect the Apple device to the same tailnet as the host before adding it in Mercury Remote.

When updating an existing Xcode copy, repeat the `cp -R dist/packaging/remote/apple/. ~/Dev/MercuryRemote/` command above. This updates the Swift source, bundled interface, and `App.xcconfig` version together. Then select the intended device in Xcode and choose **Product → Run (⌘R)** to install and launch the update. **Build (⌘B)** only compiles; it does not update the installed app. Repeat Run for each device you want to update. If Display asks you to update Mercury Remote, check that Xcode is building the updated copy in `~/Dev/MercuryRemote`.

On **iPhone, iPad, Mac, and Vision Pro**, open **Sessions → Help & version** to see the installed app's version and build number, plus the bundled interface version. Older releases call this entry **Help**. On Mac you can also use **Help → Mercury Remote Help**. The app version comes from the running application's bundle, so it identifies what is actually installed on that device.

## Private iPhone distribution

The publisher needs an Apple Developer Program team. For a small group testing the app, choose an iOS device destination in Xcode, use **Product → Archive**, and upload the build to your app in App Store Connect. In **TestFlight**, create an external testing group and invite colleagues by email. The first external build normally needs TestFlight review. Testers install Apple's TestFlight app and accept the invitation. Builds expire after 90 days, and TestFlight installations work with Developer Mode off. If the colleagues already have App Store Connect access, an internal testing group is also available. [TestFlight](https://developer.apple.com/testflight/) · [Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)

For ongoing private production distribution, choose **Private** in App Store Connect and enter the recipient company's Apple Business organization ID. Submit the Custom App for App Review. After approval, the company can assign it to colleagues through device management or distribute redemption codes. There is no public App Store listing, and Developer Mode can stay off. You must choose the private distribution method before approval. [Apple's Custom App distribution settings](https://developer.apple.com/help/app-store-connect/manage-your-apps-availability/set-distribution-methods)

## Using the workspace

- **Sessions.** Tap the current session name on iPhone or open **Sessions** beside the app title on other devices. The menu lists sessions from connected hosts and refreshes every few seconds while the workspace is active. Choose **Refresh sessions** to check immediately. Choose **Help & version** to see the running app version, build, and interface version.
- **Mac panels.** Use the hide icon in a pane header to collapse it. The collapsed header has a restore icon. Use the pop-out icon to open the pane in a resizable window. Use the redock icon or close that window to return the pane and its draft to the original session.
- **Display.** Choose an installed font family and text size. Use the theme button to switch between Light and Dark. Use the separate toolbar buttons to switch between **Conversation** and **Terminal**. These settings apply across all Mercury Remote windows on the device. With the system default, Conversation uses a proportional font and Terminal uses a fixed-width font. Terminal text follows ANSI colors from tmux.
- **Reading position.** Switching modes lines up the nearest recognizable text in each agent pane, even if tool output or word wrapping differs. At the live end, both modes follow new output. When a fullscreen terminal no longer contains the passage, the app keeps the destination's previous position. Use Older or Newer to navigate the agent's own history. Switching modes sends no terminal input.
- **Formatting.** Conversation renders headings, nested lists, emphasis, code, links, and tables in agent replies. Wide tables scroll within the message. Copy message preserves the original Markdown and Copy code preserves indentation. The bundled Marked 18.4.0 lexer runs locally. The app builds text and formatting elements directly and leaves embedded HTML and images inert.
- **Conversations.** Messages you send from Mercury Remote appear as right-aligned bubbles without terminal input highlighting. Agent replies and peer handoffs stay left-aligned. Peer handoffs show the sender and recipient. Lead names are green and reviewer names are yellow, based on the assignment at the time each message was recorded. This uses the relay’s assignment history. Names use the default color when a historical assignment is unavailable. Each message shows its date and time in the device’s time zone, including seconds. Messages without a recorded time show **Time unavailable**. The relay echoes your prompt as soon as it sends the text to tmux and merges it with the audit transcript as records arrive. When Claude wraps a paste in matching markers, the relay compares the enclosed text with recent sends and keeps your original bubble. This comparison also recognizes Claude’s conversion of each tab to four spaces. The original sent bubble retains its tabs while cached. Each send matches only once, so intentional repeats remain visible. For a Claude Code session bound to the current Mercury launch, the relay can read recent user prompts and assistant text from the native transcript while audit collection catches up. Use the copy icon on a message or a fenced code block to copy its text with the original line breaks and indentation. Choose **Terminal** for the live screen, approvals, and other interactive prompts. When the relay has no conversation records, the app shows a message and a button to open Terminal.
- **Progress and replies.** Conversation keeps Claude’s main-session text even if Claude calls another tool in the same turn. Some of that text can describe progress. The relay excludes identified side conversations, internal instructions, tool calls and command output. Interactive questions still appear. Codex commentary and unclassified Claude tool progress stay in Terminal unless they contain a question or Mercury intervention.
- **Visible replies during a task.** Some Claude replies appear only on screen. The relay checks the main pane at refresh and during background sampling. It matches a highlighted operator prompt across wrapped lines, skips collapsed shell-command counts and takes the first white reply paragraph. If the prompt scrolled away, a labeled summary at the top can still match when the next visible reply uniquely matches the first recorded reply to the latest prompt. The relay keeps excerpts in memory for recent prompts. They have no recorded time and cannot trigger alarms or grant file access. A matching transcript takes precedence. Excerpts can be lost on relay restart or if the screen changes before sampling.
- **Token usage.** Each agent toolbar shows **last 6h**, a rolling six-hour total including cached input, beside the rolling per-minute rate. Old usage expires automatically, even while idle. The counters are in the toolbar; clicking opens limit settings. Warnings default to 5 million tokens over six hours and 500,000 tokens per minute. Claude's minute meter excludes cache reads by default. Claude and Symi count requests from the current Mercury launch. When audit is enabled, the relay merges Claude’s verified live transcript with audit records by request ID so delayed captures do not double-count usage. Codex uses the change in cumulative counters from the bound conversation, including resumed work inside the window. The minute meter updates when the agent logs usage and returns to zero after 60 seconds without a new count. This is per-pane telemetry, not account-wide usage. Missing telemetry is shown as unavailable.

- **Knight Capital Cutoff.** The Mercury host's relay checks usage with or without a connected app. The six-hour limit defaults to 50 million tokens for each Claude Code or Codex pane and 10 million for Symi. These totals include cache reads. Saved limits take precedence. The default Claude rate limits are 750,000 tokens excluding cache reads or 3 million tokens with cache reads in a rolling 60 seconds. Other agents use 750,000 total tokens in 60 seconds. Previously saved limits keep their original counting method. At a limit the relay sends the agent's Stop shortcut, suspends its local process tree, and locks its tmux input, including automated wakes. Resume releases only the processes suspended by this cutoff; their identities survive relay restarts. Start agents with Mercury's normal waiting-shell launcher. If the host cannot suspend all processes, the app reports **Input locked** with an error instead of **Frozen**. Open the meter to set hard limits for that agent type on that host or use the red **Freeze** button. A **FROZEN** banner appears in a locked pane. Resume does not reset the rolling window. If the six-hour limit is reached, wait for old usage to expire or raise the limit before resuming. The rate cutoff stays active, so a burst must fall below the rate limit before the pane can resume. In-flight provider requests, detached external jobs, and telemetry delays can take usage past the threshold before the host can act. Suspending local processes cannot cancel requests already running at the provider. If usage data is unavailable, the red manual freeze button is still available.
- **Status.** The dashboard shows the current task, work mode, and team assignment. Choose **Both agents** or a single agent under **Work mode** to save the choice immediately. When both agents are enabled, choose an item under **Lead agent** to save it immediately. The same choices appear in the session's CLI. In the CLI, use ↑ and ↓ to select the team row, ← and → to choose, and **Y** to apply. To switch from solo work to a lead and reviewer, enable **Dual agents** first. To start work in the CLI, switch to the lead agent’s pane, or the active agent’s pane in single-agent mode, and submit your prompt there. **NEW REQUEST** is the status of a recorded request awaiting assignment. Use **New request** in the app’s session bar to send to the same agent.
- **Prompt input.** Press Enter to send and Shift–Enter to insert a newline. Stop interrupts the selected pane. From a focused terminal, Shift–Enter opens the prompt editor to compose a multiline command before submitting it.
- **Mac.** Drag the dividers to adjust the four-panel layout. Click a terminal to direct keyboard input to it. The updated relay returns a pane capture with each input batch for faster terminal echo. Shift–Escape releases direct keyboard focus. Terminal and live-feed panes show all scrollback still retained by tmux; the relay no longer cuts it to 300 lines. Scroll up to read earlier output and return to the bottom to follow new output. Fullscreen terminals keep short screens against the bottom of the pane. Scrolling uses local overflow first and reaches the fullscreen app at the edge, with an immediate returned screen. Dragging the scrollbar to an edge requests one additional batch of fullscreen history; the Older / Newer buttons also navigate that history. A fullscreen app stores its own history, so the scrollbar represents the captured screen, not the entire agent session. History already discarded by tmux or the agent cannot be recovered.
- **iPhone.** Tap the session name beside the Mercury icon to see the full name and host or switch sessions. Tap the speech bubble for **Conversation** or the terminal prompt for **Terminal**. The selected icon is highlighted. Tap **+** at the end of that row to start a new request. The tabs switch between the two agents, **Status** and **Live**. The message font follows Display settings while navigation labels stay compact. The message box keeps three rows visible and scrolls longer drafts. In short windows, the navigation bars move out of the way while typing. Tap the keyboard checkmark or the up arrow to send. Use the keyboard-down button to hide the keyboard and keep the draft. Use **Stop** to interrupt the agent.
- **iPad.** Choose **4 panes** for a resizable grid or **Single pane** to switch among Lead, Review, Status, and Live Feed. The layout choice is saved on the device. The iPad also has the asset drawer, copy controls, and support for typing into the selected terminal with a hardware keyboard.
- **Vision Pro.** The overview enters the immersive workspace when a complete Mercury session connects. Use **Enter immersive workspace** to reenter it. The four panes share an opaque curved monitor with a green frame. The room remains visible outside that frame. **Open pane windows** opens independent system windows. [Apple window placement](https://developer.apple.com/documentation/visionos/positioning-and-sizing-windows)
- **Sessions and status.** Discovery refreshes every four seconds. The selected workspace refreshes on foreground activation and after input, and captures tmux about once a second. Use **Sync live** to redraw attached terminals for that session and return Remote to the latest output. Agent indicators report whether the pane is running a foreground program, at a shell, or exited.
- **Terminal behavior.** Text wraps at the app pane width. The relay joins lines wrapped by tmux. Mercury Remote also joins rows that match a single logical line in the agent's recorded conversation. Long horizontal box-drawing separators above and below prompts fit the pane as you resize it or change fonts. Copying keeps the original characters. The cursor row, table edges and explicit line breaks retain their layout. Fullscreen programs such as Claude can receive wheel and swipe gestures when they enable SGR mouse reporting. On Mac, ⌘V pastes into a focused terminal. The copy button copies selected output or the visible view's full text when there is no selection.

## Review code changes

Choose **Code Changes** to open a separate window on Mac or a sheet on iPhone and iPad. The first changed file opens automatically. Select another file on the left to view its read-only comparison on the right. Removed and added lines are highlighted in aligned columns that start at equal width. Drag the divider to resize the columns and double-click it to reset. Choose **GitHub** to open the current branch on its GitHub remote. Use **Wrap** to fit long lines on smaller screens. On Vision Pro, the comparison floats above the curved panes during immersion and opens in its own window from the overview. The immersive diff is always opaque. **Transparent** applies only to the separate review window. Use **Hide diff** or **Show last diff** in the Control Bar to dismiss or reopen it. A workspace using an older native bridge can show the same diff in place.

On Mac, choose **GitHub Desktop** beside **GitHub** to open the repository locally and request the session branch. Desktop may prompt you to clone the repository. The branch must be pushed for another machine to fetch it. For uncommitted changes on the remote host, use **Code Changes** or **VS Code**. If Desktop is missing, **[Get GitHub Desktop](https://github.com/apps/desktop)** opens the download page. Reopen **Code Changes** after installing it.

The relay compares the committed and uncommitted session work with its common ancestor with the parent branch, using Git directly on the Mercury host. When the repository has no local parent reference, the display labels **Git HEAD** as the base.

## Edit and review changes in VS Code

Install VS Code's Remote–SSH extension on the Mac and connect to the host once in VS Code. Mercury Remote uses the Tailscale device's short name as the SSH alias. If you connect under a different name, open **Hosts** in Mercury Remote and click the VS Code icon beside that host to enter the alias from your Mac's SSH config.

Select a file in **Code Changes**, then click **VS Code** to open that diff in the session’s remote project. The right side is the live file on the SSH host, so you can edit it directly. Both viewers compare against the common ancestor with the parent branch and include commits and working-tree changes. Mercury uses the local `upstream` refs first, then `origin`, then a local `main` or `master` branch. When a parent is unavailable, both viewers use Git HEAD. [VS Code Remote–SSH](https://code.visualstudio.com/docs/remote/ssh)

In the VS Code diff editor, choose **… → Diff View → Inline** to highlight changes in one pane, or **Side by Side** for two panes. In a regular file editor, click a colored gutter marker to preview that change. [VS Code diff layouts](https://code.visualstudio.com/docs/sourcecontrol/staging-commits)

For automatic review of ongoing working-tree edits, run **Extensions: Install from VSIX…** in the connected VS Code window and select `vscode/mercury-live-diffs.vsix`. Install **Mercury Live Diffs** on the SSH host when VS Code offers a location. Use **Mercury Remote: Show Editable Diff for Active File** to compare Git HEAD with the live file, or enable **Mercury Remote: Toggle Auto-Open Diffs** to open one preview after each burst of external changes.

Run the isolated relay integration tests on a machine that can create local sockets:

```sh
python3 -B dist/packaging/remote/test_relay.py -v
```

## Vision Pro workspace

Drag the four-arrow grip above a pane with a pinch or pointer to move it. Drag the diagonal grip up or right to enlarge it, down or left to shrink it. The frame follows the outermost main panes. **Adjust panes** also provides position, depth and size sliders and reset controls. **Monitor radius** bends the text and backdrop together. At wide spreads the minimum radius increases to keep the edges facing you.

Curved reading mode projects the current WebKit view onto a cylindrical mesh. Choose **Interact** to use that pane’s flat native web view for scrolling, typing, text selection and clicking. Select **Curve** to return to curved reading. At **Flat** all panes accept input directly. If projection fails, the native pane remains usable. Choose **Retry** to recapture it.

The floating diff follows the same radius above the frame. It stays separate from the main backdrop. Choose **Interact** on the diff to change files or scroll.

Open **Code Changes** to see changed files and inspect a color-coded, read-only diff against the parent branch. This includes staged, unstaged, and new unignored files from the session's Git project. Use **Refresh** to fetch the latest changes. For editing live files, open VS Code on the Mac and put Mac Virtual Display beside the native Mercury windows. [Apple Mac Virtual Display guide](https://support.apple.com/en-us/118521)

Connect Tailscale on the headset to reach the relay directly. Pair a keyboard, mouse, or Magic Trackpad to the headset under **Settings → Bluetooth**. During a Mac Virtual Display session you can also use your MacBook's keyboard and trackpad. [Apple Bluetooth accessory support](https://support.apple.com/en-us/118516) · [Tailscale for Apple Vision](https://apps.apple.com/us/app/tailscale/id1470499037?platform=vision)

### Code Changes comparison scopes

The buttons above the diff choose **This task** (default), **Whole branch**, or **Uncommitted**. All Apple platforms use the same host-side comparison; the Mac VS Code button opens that same baseline and worktree. The file list clears when switching, and the first available file is selected.

- **This task** uses the current workflow task and its matching `HANDOFF.md` branch/worktree. It compares against an explicit `review_base: FULL_COMMIT_SHA` in that handoff, or the task branch's creation commit from its Git reflog. It includes committed changes, current edits, and untracked files relative to that commit. The label shows which baseline was used. It does not infer task ownership from file modification times.
- **Whole branch** compares the selected worktree with its recorded parent branch's merge base, falling back to the configured default-branch discovery when the branch's origin is unavailable. This does not fetch remote refs or query a PR's base.
- **Uncommitted** compares the same worktree with its current HEAD, including staged, unstaged, and untracked files.

A linked task worktree must belong to the session repository and match the recorded task branch. If task metadata or a trustworthy baseline is missing, This task explains why instead of silently showing a different comparison. An older relay must be updated before using these controls.

For an existing/reused branch, record the intended starting commit in the task's handoff as `review_base`. After a rebase that removes the baseline from the branch's ancestry, update that value. A commit baseline cannot distinguish edits already uncommitted before the task started; automatic dirty-worktree snapshots are not implemented. Use a clean task worktree for accurate task isolation.

#### Session review for a provisional project

If Mercury is still using its record folder and the agents are already editing a Git checkout, the host operator can bind Code Changes to that checkout without restarting the agents. In a shell on the host, replace the example values below with the tmux session, the absolute checkout root, the task ID in `HANDOFF.md`, the commit immediately before that task, and the comparison branch.

```sh
python3 - mercury-example /absolute/path/to/checkout TASK-3 PREVIOUS_COMMIT origin/staging <<'PY'
import json, subprocess, sys
session, root, task, base, parent = sys.argv[1:]
def read(*args):
    return subprocess.check_output(args, text=True).strip()
launch = read("tmux", "show-environment", "-t", session, "MERCURY_LAUNCH_ID").split("=", 1)[1]
git = ["git", "-C", root]
settings = dict(launch=launch, root=read(*git, "rev-parse", "--show-toplevel"), id=task,
                branch=read(*git, "branch", "--show-current"), parent=parent,
                base=read(*git, "rev-parse", "--verify", "--end-of-options", base + "^{commit}"))
subprocess.run(["tmux", "set-option", "-t", session, "@mercury-remote-review", json.dumps(settings)], check=True)
PY
```

Refresh Code Changes. The setting applies to this launch while the project still points at the record folder. Update the task ID and starting commit when the task changes. Remove it with `tmux set-option -u -t mercury-example @mercury-remote-review`. This leaves the agents' project settings and Git files unchanged.
