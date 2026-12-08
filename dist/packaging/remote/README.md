# Mercury Remote

A standalone macOS and iPhone app for existing Mercury sessions. Each Mercury host runs a small Python relay alongside tmux. The Apple apps connect to the relay over Tailscale HTTPS and keep each host/session pair in a separate tab.

## Set up each Mercury host

Run the relay as the same OS account that owns the Mercury tmux server. It needs Python 3.9+ and tmux. For a custom tmux server, pass `--socket /absolute/path/to/socket`. Start Mercury normally on the host.

From this branch of the Mercury checkout:

```sh
mkdir -p ~/.config/mercury-remote
chmod 700 ~/.config/mercury-remote
test -e ~/.config/mercury-remote/token || (
  umask 077
  python3 -c 'import secrets; print(secrets.token_urlsafe(36))' > ~/.config/mercury-remote/token
)
python3 -B dist/packaging/remote/relay.py --token-file ~/.config/mercury-remote/token
```

Keep the relay running in a terminal, a dedicated tmux session, or a user service. In a second terminal, check your Serve configuration. The app uses port 8444 by default when you enter a short device name:

```sh
tailscale serve status
tailscale serve --bg --https=8444 http://127.0.0.1:8787
```

In **Hosts**, enter the device name (for example, `spark1`) and the contents of the token file. The app uses MagicDNS to find the full name for HTTPS. If port 8444 is already in use, choose a free port and enter it with the device name, for example `spark1:8445`. You can always paste the full URL printed by Serve. The relay listens on loopback. Use tailnet policy to grant the intended devices access to the Serve port and keep the endpoint on Serve. Treat the relay token like terminal access to that host's Mercury panes. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve) · [MagicDNS documentation](https://tailscale.com/docs/features/magicdns)

The Mac app remembers verified tokens in `~/Library/Application Support/Mercury Remote/relay-tokens.json`. The directory and file are private to your macOS user. The iPhone app uses Keychain. Removing a host removes its saved token.

The **Assets** drawer shows the session collaboration directory's `artifacts/` subfolder when present. To include an additional output directory, add a flag such as `--assets mercury-example=/absolute/path/to/output` when starting the relay. Repeat the flag for additional directories or sessions. Hidden entries and symlinks are excluded. Files up to 16 MB open using the OS Quick Look preview for supported formats.

## Build with Xcode

Use Xcode 16 or newer. The app targets macOS 13+ and iOS 16+. There are no package dependencies. Build from a copy of the Apple project so Xcode's per-user files do not land inside Mercury's verified distribution tree:

```sh
mkdir -p ~/Dev/MercuryRemote
cp -R dist/packaging/remote/apple/. ~/Dev/MercuryRemote/
open ~/Dev/MercuryRemote/MercuryRemote.xcodeproj
```

- **Mac.** Select the **Mercury Remote** scheme and **My Mac**, then Run. The built `Mercury Remote.app` can run independently of Xcode.
- **iPhone.** Add your Apple Account under Xcode Settings → Accounts. In **Signing & Capabilities**, keep automatic signing and pick your Team or Personal Team. Change the bundle identifier if your team cannot register the default. Pair the iPhone, enable Developer Mode when prompted, select the device as the run destination, and Run. A free Personal Team installs directly for private use. Its profiles expire after seven days, so rebuild and run again to renew. [Apple developer account overview](https://developer.apple.com/help/account/basics/about-your-developer-account/) · [Enable Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)

Connect the Mac or iPhone to the same tailnet as the host before adding it in the app.

## Using the workspace

- **Sessions.** Open the Sessions menu beside the app title. It lists sessions from every connected host.
- **Mac panels.** Use the hide icon in a pane header to collapse it. The collapsed header has a restore icon. Use the pop-out icon to open the pane in a resizable window. Use the redock icon or close that window to return the pane and its draft to the original session.
- **Font and colors.** Use the font button to choose an installed font family for the interface, prompts, conversations, and terminal text. The choice applies to docked and detached windows. Terminal text follows ANSI colors from tmux. Conversation text uses ANSI styling when the transcript carries it or a full line matches the visible terminal output.
- **Conversations.** When the Mercury audit log has messages bound to the current launch, the agent pane shows those messages as selectable text with a composer. The relay reads current and compressed audit files from the launch date. The log updates on Mercury's collection interval. Use the terminal button for live status, approvals, and other interactive prompts.
- **Prompt input.** Press Enter to send and Shift–Enter to insert a newline. Stop interrupts the selected pane. From a focused terminal, Shift–Enter opens the prompt editor to compose a multiline command before submitting it.
- **Mac.** Drag the dividers to adjust the four-panel layout. Click a terminal to direct keyboard input to it. Shift–Escape releases direct keyboard focus. Agent panes show up to 300 lines of tmux scrollback when available. Scroll up to read earlier output and return to the bottom to follow new output.
- **iPhone.** The app opens one pane at a time, starting with the saved team lead or Symi when present. Tap a tab to check another agent, Status, or Live Feed. Send a command to a running agent from the field at the bottom using **Send** on the keyboard. Use **Stop** to interrupt that agent.
- **Sessions and status.** Discovery refreshes every four seconds. The selected workspace mirrors tmux screen snapshots about once a second, with a refresh after input. Agent indicators report whether the pane is running a foreground program, at a shell, or exited. Mercury's own status and live-feed panes show the project-specific details.
- **Terminal behavior.** Text reflows to the app's pane width on Mac and iPhone. The relay joins lines wrapped by tmux and preserves explicit line breaks from terminal programs. Fullscreen programs such as Claude can receive wheel and swipe gestures when they enable SGR mouse reporting. On Mac, ⌘V pastes into a focused terminal. The copy button copies selected output or the visible view's full text when there is no selection.

## Edit and review changes in VS Code

Install VS Code's Remote–SSH extension on the Mac and configure the SSH alias for the host, such as `spark1`. **VS Code** in Mercury Remote opens the attached project's live directory over SSH. During registration it opens the Mercury workspace. You can edit the remote files directly in that window. [VS Code Remote–SSH](https://code.visualstudio.com/docs/remote/ssh)

In the connected VS Code window, run **Extensions: Install from VSIX…** and select `vscode/mercury-live-diffs.vsix` from this directory. Install **Mercury Live Diffs** on the SSH host when VS Code offers a location. Use **Mercury Remote: Show Editable Diff for Active File** in the Command Palette to compare Git HEAD with the live file. Enable **Mercury Remote: Toggle Auto-Open Diffs** to open one preview after each burst of external text-file changes in that workspace. For a batch that touches several files, use Source Control to review the other files. The right side of each diff is editable. The watcher observes filesystem changes in the workspace, including edits from agents and other tools.

Run the isolated relay integration tests on a machine that can create local sockets:

```sh
python3 -B dist/packaging/remote/test_relay.py -v
```

## Vision Pro follow-up

**Try the Mac version first.** Mac Virtual Display puts the whole Mac workspace into one movable virtual display. Arrange multiple instances of Mercury Remote and your editor windows on that display. Use the MacBook keyboard and trackpad or accessories paired to the Mac. On supported Apple-silicon Macs, Ultrawide gives room for the Mercury workspace and code side by side. [Apple Mac Virtual Display guide](https://support.apple.com/en-us/118521)

**Build a native visionOS target for independent spatial windows.** Reuse the relay and HTTPS client and add a SwiftUI session navigator. Use value-based `WindowGroup` scenes keyed by host, session and pane. Open the lead terminal front and center, the reviewer beside it, and the status, live feed and assets in smaller windows below or off to the side. Let the operator move and resize each window. Start with flat windows in Shared Space for readable text and coexisting apps. A volume would be useful for a 3D representation of session relationships, and an immersive space is an option for an app-controlled arrangement if the shared workspace proves insufficient. Prototype a single session with a lead window and detachable reviewer before adding more windows. [Apple's multiwindow sample](https://developer.apple.com/documentation/visionos/creating-a-new-swiftui-window-in-visionos) · [Window placement and sizing](https://developer.apple.com/documentation/visionos/positioning-and-sizing-windows)

**A MacBook is optional for native operation.** Vision Pro can pair with most Bluetooth keyboards and mice and with Magic Trackpad directly. Apple models with removable batteries are incompatible. With Tailscale on the headset, a native client can reach the Mercury host independently. Mac Virtual Display is still useful if you need your existing desktop editor or Mac-only tools open alongside the native windows. [Apple Bluetooth accessory support](https://support.apple.com/en-us/118516) · [Tailscale for Apple Vision](https://apps.apple.com/us/app/tailscale/id1470499037?platform=vision)
