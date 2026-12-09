# Mercury Remote

A standalone app for macOS, iPhone, and Apple Vision Pro. Each Mercury host runs a small Python relay alongside tmux. The Apple apps connect to it over Tailscale HTTPS and list sessions from every saved host.

## Set up each Mercury host

Run the relay as the same OS account that owns the Mercury tmux server. It needs Python 3.9+, tmux, and Tailscale 1.104.4 or newer for Serve with a Unix socket. For a custom tmux server, pass `--socket /absolute/path/to/socket`. Start Mercury normally on the host. [Tailscale Serve setup](https://tailscale.com/docs/features/tailscale-serve) · [Tailscale release requirement](https://tailscale.com/security-bulletins#ts-2026-016)

From this branch of the Mercury checkout:

```sh
install -d -m 700 ~/.config/mercury-remote
python3 -B dist/packaging/remote/relay.py \
  --listen-unix ~/.config/mercury-remote/relay.sock
```

Keep the relay running in a terminal, a dedicated tmux session, or a user service. In a second terminal, point Tailscale Serve at the private socket. The app uses port 8444 by default for device names.

```sh
sudo tailscale serve --bg --https=8444 "unix:$HOME/.config/mercury-remote/relay.sock"
tailscale serve status
```

Connect Tailscale on the Mac or iPhone. In **Hosts**, enter the device name and select **Connect host**. The app uses MagicDNS to find the full HTTPS address. If port 8444 is already in use, choose a free port and include it with the name, for example `mercury-host:8445`. You can also enter the full HTTPS address printed by Serve. [MagicDNS documentation](https://tailscale.com/docs/features/magicdns)

Serve authenticates the connecting Tailscale account. Access to the Serve port grants that account access to read Mercury sessions and send terminal input. Use tailnet grants or ACLs to control who can reach that port. For a host-level restriction, pass `--tailscale-user` with the exact login once per allowed account. Tagged clients without a user identity cannot connect. To migrate an older relay, use the private socket setup above and update the Apple app. [Tailscale Serve identity headers](https://tailscale.com/docs/features/tailscale-serve#identity-headers) · [Tailnet access controls](https://tailscale.com/docs/features/access-control)

The **Assets** drawer shows the session collaboration directory's `artifacts/` subfolder when present. To include an additional output directory, add a flag such as `--assets mercury-example=/absolute/path/to/output` when starting the relay. Repeat the flag for additional directories or sessions. Hidden entries and symlinks are excluded. Files up to 16 MB open using the OS Quick Look preview for supported formats.

## Build with Xcode

Use Xcode 16 or newer. The app targets macOS 13+, iOS 16+, and visionOS 2+. For visionOS development, use an Apple silicon Mac with the visionOS platform installed in Xcode. Build from a copy of the Apple project to keep Xcode's per-user files outside Mercury's verified distribution tree. [Apple's visionOS development guide](https://developer.apple.com/documentation/visionos/creating-your-first-visionos-app)

```sh
mkdir -p ~/Dev/MercuryRemote
cp -R dist/packaging/remote/apple/. ~/Dev/MercuryRemote/
open ~/Dev/MercuryRemote/MercuryRemote.xcodeproj
```

- **Mac.** Select the **Mercury Remote** scheme and **My Mac**, then Run. The built `Mercury Remote.app` can run independently of Xcode.
- **iPhone.** Add your Apple Account under Xcode Settings → Accounts. In **Signing & Capabilities**, keep automatic signing and pick your Team or Personal Team. Change the bundle identifier if your team cannot register the default. Pair the iPhone, enable Developer Mode when prompted, select the device as the run destination, and Run. A free Personal Team installs directly for private use. Its profiles expire after seven days, so rebuild and run again to renew. [Apple developer account overview](https://developer.apple.com/help/account/basics/about-your-developer-account/) · [Enable Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)
- **Vision Pro.** Use the **Mercury Remote** scheme and choose Apple Vision Pro Simulator or your paired Vision Pro in Xcode. Sign the app with your development team and follow Xcode's Developer Mode prompts for the physical device. [Run on a simulator or device](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices)

Connect the Apple device to the same tailnet as the host before adding it in Mercury Remote.

## Using the workspace

- **Sessions.** Open the Sessions menu beside the app title. It lists sessions from every connected host.
- **Mac panels.** Use the hide icon in a pane header to collapse it. The collapsed header has a restore icon. Use the pop-out icon to open the pane in a resizable window. Use the redock icon or close that window to return the pane and its draft to the original session.
- **Display.** Choose **Conversation** or **Terminal**, an installed font family, and a text size. The settings apply to panes across all open windows on that device. With the system default, Conversation uses a proportional font and Terminal uses a fixed-width font. Terminal text follows ANSI colors from tmux. Conversation text uses ANSI styling from the transcript or a matching terminal line.
- **Conversations.** Agent panes show selectable messages and a composer when the Mercury audit log has messages bound to the current launch. The relay reads current and compressed audit files from the launch date. The log updates on Mercury's collection interval. Switch to **Terminal** in **Display** for live status, approvals, and other interactive prompts.
- **Status.** The dashboard shows the current task, work mode, and team assignment. Choose **Both agents** or a single agent under **Work mode**, then use **Apply work mode**. When both agents are enabled, choose a lead and use **Apply lead agent**. The same choices appear in the session's CLI. In the CLI, use ↑ and ↓ to select the team row, ← and → to choose, and **Y** to apply. To switch from solo work to a lead and reviewer, enable **Dual agents** first. Use **New task** in the app to send instructions to the lead or solo agent.
- **Prompt input.** Press Enter to send and Shift–Enter to insert a newline. Stop interrupts the selected pane. From a focused terminal, Shift–Enter opens the prompt editor to compose a multiline command before submitting it.
- **Mac.** Drag the dividers to adjust the four-panel layout. Click a terminal to direct keyboard input to it. Shift–Escape releases direct keyboard focus. Agent panes show up to 300 lines of tmux scrollback when available. Scroll up to read earlier output and return to the bottom to follow new output.
- **iPhone.** The app opens one pane at a time, starting with the saved team lead or Symi when present. Tap a tab to check another agent, Status, or Live Feed. Send a command to a running agent from the field at the bottom using **Send** on the keyboard. Use **Stop** to interrupt that agent.
- **Sessions and status.** Discovery refreshes every four seconds. The selected workspace refreshes on foreground activation and after input, and captures tmux about once a second. Use **Sync live** to redraw attached terminals for that session and return Remote to the latest output. Agent indicators report whether the pane is running a foreground program, at a shell, or exited.
- **Terminal behavior.** Text reflows to the app's pane width on Mac and iPhone. The relay joins lines wrapped by tmux and preserves explicit line breaks from terminal programs. Fullscreen programs such as Claude can receive wheel and swipe gestures when they enable SGR mouse reporting. On Mac, ⌘V pastes into a focused terminal. The copy button copies selected output or the visible view's full text when there is no selection.

## Edit and review changes in VS Code

Install VS Code's Remote–SSH extension on the Mac and connect to the host once in VS Code. Mercury Remote uses the Tailscale device's short name as the SSH alias. If you connect under a different name, open **Hosts** in Mercury Remote and click the VS Code icon beside that host to enter the alias from your Mac's SSH config.

Click **VS Code** in a Git-backed session to open its project and the newest reviewable diff. The left side comes from the common ancestor with the parent's default branch. The right side is the live file on the SSH host, so you can edit it directly. Use **Changes** in Mercury Remote to open another file. The comparison includes commits and working-tree changes without fetching or editing the repository. It uses the local `upstream` refs first, then `origin`, then a local `main` or `master` branch. [VS Code Remote–SSH](https://code.visualstudio.com/docs/remote/ssh)

For automatic review of ongoing working-tree edits, run **Extensions: Install from VSIX…** in the connected VS Code window and select `vscode/mercury-live-diffs.vsix`. Install **Mercury Live Diffs** on the SSH host when VS Code offers a location. Use **Mercury Remote: Show Editable Diff for Active File** to compare Git HEAD with the live file, or enable **Mercury Remote: Toggle Auto-Open Diffs** to open one preview after each burst of external changes.

Run the isolated relay integration tests on a machine that can create local sockets:

```sh
python3 -B dist/packaging/remote/test_relay.py -v
```

## Vision Pro workspace

The native workspace opens the lead pane first. Choose **Arrange panes** to open another agent beside the workspace and Status below it when those panes are available. Select any tab and use its **Open in a window** icon to place it independently. Each window stays attached to its original host, session, and pane while you switch sessions in the main workspace. Move and resize windows using the visionOS window controls. [Apple's visionOS window guide](https://developer.apple.com/documentation/visionos/positioning-and-sizing-windows)

Open **Code Review** to see changed files and inspect a color-coded, read-only diff against Git HEAD in a separate window. This includes staged, unstaged, and new unignored files from the session's Git project. Use **Refresh** to fetch the latest changes. For editing live files, open VS Code on the Mac and put Mac Virtual Display beside the native Mercury windows. [Apple Mac Virtual Display guide](https://support.apple.com/en-us/118521)

Connect Tailscale on the headset to reach the relay directly. Pair a keyboard, mouse, or Magic Trackpad to the headset under **Settings → Bluetooth**. During a Mac Virtual Display session you can also use your MacBook's keyboard and trackpad. [Apple Bluetooth accessory support](https://support.apple.com/en-us/118516) · [Tailscale for Apple Vision](https://apps.apple.com/us/app/tailscale/id1470499037?platform=vision)
