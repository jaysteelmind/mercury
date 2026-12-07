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

The Mac app remembers the host address and keeps its access token in memory until you quit. On the next launch, enter the relay token for the saved host. The iPhone app uses Keychain to keep its token across launches.

The **Assets** drawer shows the session collaboration directory's `artifacts/` subfolder when present. To include an additional output directory, add a flag such as `--assets mercury-example=/absolute/path/to/output` when starting the relay. Repeat the flag for additional directories or sessions. Hidden entries and symlinks are excluded. Files up to 16 MB open using the OS Quick Look preview for supported formats.

## Build with Xcode

Use Xcode 16 or newer. The app targets macOS 13+ and iOS 16+. There are no package dependencies. Build from a copy of the Apple project so Xcode's per-user files do not land inside Mercury's verified distribution tree:

```sh
mkdir -p ~/Developer/MercuryRemote
cp -R dist/packaging/remote/apple/. ~/Developer/MercuryRemote/
open ~/Developer/MercuryRemote/MercuryRemote.xcodeproj
```

- **Mac.** Select the **Mercury Remote** scheme and **My Mac**, then Run. The built `Mercury Remote.app` can run independently of Xcode.
- **iPhone.** Add your Apple Account under Xcode Settings → Accounts. In **Signing & Capabilities**, keep automatic signing and pick your Team or Personal Team. Change the bundle identifier if your team cannot register the default. Pair the iPhone, enable Developer Mode when prompted, select the device as the run destination, and Run. A free Personal Team installs directly for private use. Its profiles expire after seven days, so rebuild and run again to renew. [Apple developer account overview](https://developer.apple.com/help/account/basics/about-your-developer-account/) · [Enable Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)

Connect the Mac or iPhone to the same tailnet as the host before adding it in the app.

## Using the workspace

- **Mac.** Drag the dividers to adjust the four-panel layout. Click a terminal to direct keyboard input to it, or use the keyboard button to compose text before sending. Shift–Escape releases direct keyboard focus. The clock button toggles up to 300 tmux scrollback lines when available.
- **iPhone.** The saved Mercury team lead opens first. Symi is the fallback when it is present and there is no saved lead. Switch among agents, Status and Live Feed with the panel tabs. Open the keyboard button for typing or pasting a longer prompt.
- **Sessions and status.** Discovery refreshes every four seconds. The selected workspace mirrors tmux screen snapshots about once a second, with a refresh after input. Agent indicators report whether the pane is running a foreground program, at a shell, or exited. Mercury's own status and live-feed panes show the project-specific details.
- **Terminal behavior.** Snapshots mirror the existing screen and preserve the host pane dimensions. The dividers only resize the client view. For example, a wide host pane can be scrolled horizontally on iPhone. Remote input includes text, navigation keys, and common control keys. tmux mouse gestures and raw terminal escape-stream replay are outside this version.

Run the isolated relay integration tests on a machine that can create local sockets:

```sh
python3 -B dist/packaging/remote/test_relay.py -v
```

## Vision Pro follow-up

**Try the Mac version first.** Mac Virtual Display puts the whole Mac workspace into one movable virtual display. Arrange multiple instances of Mercury Remote and your editor windows on that display. Use the MacBook keyboard and trackpad or accessories paired to the Mac. On supported Apple-silicon Macs, Ultrawide gives room for the Mercury workspace and code side by side. [Apple Mac Virtual Display guide](https://support.apple.com/en-us/118521)

**Build a native visionOS target for independent spatial windows.** Reuse the relay and HTTPS client and add a SwiftUI session navigator. Use value-based `WindowGroup` scenes keyed by host, session and pane. Open the lead terminal front and center, the reviewer beside it, and the status, live feed and assets in smaller windows below or off to the side. Let the operator move and resize each window. Start with flat windows in Shared Space for readable text and coexisting apps. A volume would be useful for a 3D representation of session relationships, and an immersive space is an option for an app-controlled arrangement if the shared workspace proves insufficient. Prototype a single session with a lead window and detachable reviewer before adding more windows. [Apple's multiwindow sample](https://developer.apple.com/documentation/visionos/creating-a-new-swiftui-window-in-visionos) · [Window placement and sizing](https://developer.apple.com/documentation/visionos/positioning-and-sizing-windows)

**A MacBook is optional for native operation.** Vision Pro can pair with most Bluetooth keyboards and mice and with Magic Trackpad directly. Apple models with removable batteries are incompatible. With Tailscale on the headset, a native client can reach the Mercury host independently. Mac Virtual Display is still useful if you need your existing desktop editor or Mac-only tools open alongside the native windows. [Apple Bluetooth accessory support](https://support.apple.com/en-us/118516) · [Tailscale for Apple Vision](https://apps.apple.com/us/app/tailscale/id1470499037?platform=vision)
