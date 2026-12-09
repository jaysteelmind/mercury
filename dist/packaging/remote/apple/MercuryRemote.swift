import Darwin
import Foundation
#if !os(visionOS)
import QuickLook
#endif
#if os(macOS)
import AppKit
#else
import UIKit
#endif
import SwiftUI
import WebKit

@main
struct MercuryRemoteApp: App {
    var body: some Scene {
        #if os(visionOS)
        WindowGroup("Mercury Remote", id: "workspace") {
            WorkspaceView()
        }
        .defaultSize(width: 930, height: 690)
        WindowGroup("Mercury Agent", id: "agent", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 690, height: 620)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.trailing(workspace))
        }
        WindowGroup("Mercury Monitor", id: "monitor", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 570, height: 315)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.below(workspace))
        }
        WindowGroup("Mercury Code Review", id: "review", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 900, height: 660)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.leading(workspace))
        }
        #else
        WindowGroup("Mercury Remote") {
            WorkspaceView()
        }
        #if os(macOS)
        .defaultSize(width: 1220, height: 820)
        #endif
        #endif
    }
}

#if os(visionOS)
private struct SpatialMercuryWindow: View {
    let location: PanelLocation?
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        if let location {
            WorkspaceView(location: location)
        } else {
            Button("Open Mercury workspace") { openWindow(id: "workspace") }
        }
    }
}

private struct SpatialAssetPreview: View {
    let file: URL
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text(file.lastPathComponent).font(.headline).lineLimit(1)
                Spacer()
                ShareLink(item: file)
                Button("Done") { dismiss() }
            }
            if let image = UIImage(contentsOfFile: file.path) {
                Image(uiImage: image).resizable().scaledToFit()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let contents = try? Data(contentsOf: file, options: .mappedIfSafe),
                      let text = String(data: Data(contents.prefix(262_144)), encoding: .utf8) {
                ScrollView {
                    Text(text).font(.system(.body, design: .monospaced)).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            } else {
                ContentUnavailableView("Preview unavailable", systemImage: "doc")
            }
        }
        .padding(24)
        .frame(minWidth: 560, minHeight: 360)
    }
}
#endif

@MainActor
private struct WorkspaceView: View {
    #if os(visionOS)
    @Environment(\.openWindow) private var openWindow
    @StateObject private var bridge: RemoteBridge

    init(location: PanelLocation? = nil) {
        _bridge = StateObject(wrappedValue: RemoteBridge(spatialLocation: location))
    }
    #else
    @StateObject private var bridge = RemoteBridge()
    #endif

    var body: some View {
        WorkspaceWebView(bridge: bridge)
        #if !os(visionOS)
            .quickLookPreview($bridge.previewURL)
        #endif
        #if os(macOS)
            .frame(minWidth: 570, minHeight: 420)
            .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                bridge.refreshOpenViews()
            }
        #endif
        #if os(visionOS)
            .sheet(isPresented: Binding(get: { bridge.previewURL != nil },
                                        set: { if !$0 { bridge.previewURL = nil } })) {
                if let file = bridge.previewURL { SpatialAssetPreview(file: file) }
            }
            .onAppear { [openWindow] in
                bridge.openSpatialWindow = { scene, location in
                    openWindow(id: scene, value: location)
                }
            }
        #endif
    }
}

#if os(macOS)
private struct WorkspaceWebView: NSViewRepresentable {
    let bridge: RemoteBridge
    func makeCoordinator() -> RemoteBridge { bridge }
    func makeNSView(context: Context) -> WKWebView { bridge.makeView() }
    func updateNSView(_ view: WKWebView, context: Context) {}
    static func dismantleNSView(_ view: WKWebView, coordinator: RemoteBridge) {
        coordinator.closePaneWindows()
    }
}
#else
private struct WorkspaceWebView: UIViewRepresentable {
    let bridge: RemoteBridge
    func makeUIView(context: Context) -> WKWebView { bridge.makeView() }
    func updateUIView(_ view: WKWebView, context: Context) {}
}
#endif

private struct RemoteError: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

#if os(macOS)
private struct CodeReview: Decodable {
    let project: String
    let original: String
    let modified: String
    let parent: String
    let selected: String
    let files: [String]
    let more: Bool
}
#endif

#if os(macOS) || os(visionOS)
private struct PanelLocation: Codable, Hashable {
    let host: String
    let session: String
    let name: String
    let pane: String

    var key: String { host + "|" + session + "|" + pane }
    var fields: [String: String] { ["host": host, "session": session, "name": name, "pane": pane] }
}
#endif

#if os(macOS)
@MainActor
private final class PaneWindow: NSObject, NSWindowDelegate {
    let location: PanelLocation
    let window: NSWindow
    var state: [String: Any]
    var onClose: (([String: Any]) -> Void)?
    private let bridge = RemoteBridge()

    init(location: PanelLocation, title: String, state: [String: Any]) {
        self.location = location
        self.state = state
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 680, height: 630),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        super.init()
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 330, height: 260)
        window.title = title
        window.delegate = self
        bridge.paneWindow = self
        window.contentView = bridge.makeView()
        window.center()
    }

    func windowWillClose(_ notification: Notification) {
        onClose?(state)
    }
}
#endif

private func magicDNSHostname(for shortName: String, lookup: String) -> String? {
    func qualifiedName(_ value: String) -> String? {
        let name = value.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        return name.hasPrefix(shortName + ".") && name.hasSuffix(".ts.net") ? name : nil
    }

    var hints = addrinfo()
    hints.ai_flags = AI_CANONNAME
    hints.ai_family = AF_UNSPEC
    var result: UnsafeMutablePointer<addrinfo>?
    guard getaddrinfo(lookup, nil, &hints, &result) == 0, let first = result else { return nil }
    defer { freeaddrinfo(first) }

    let canonical = first.pointee.ai_canonname.flatMap { qualifiedName(String(cString: $0)) }
    var next = result
    let bufferLength = socklen_t(NI_MAXHOST)
    var buffer = [CChar](repeating: 0, count: Int(bufferLength))
    while let item = next {
        let record = item.pointee
        next = record.ai_next
        guard let address = record.ai_addr,
              getnameinfo(address, record.ai_addrlen, &buffer, bufferLength,
                          nil, 0, NI_NUMERICHOST) == 0 else { continue }
        let ip = String(cString: buffer).lowercased()
        let octets = ip.split(separator: ".")
        let tailscaleIPv4 = octets.count == 4 && octets[0] == "100" &&
            (Int(octets[1]).map { (64...127).contains($0) } ?? false)
        guard tailscaleIPv4 || ip.hasPrefix("fd7a:115c:a1e0:") else { continue }
        if let canonical { return canonical }
        if getnameinfo(address, record.ai_addrlen, &buffer, bufferLength,
                       nil, 0, NI_NAMEREQD) == 0,
           let name = qualifiedName(String(cString: buffer)) {
            return name
        }
    }
    return nil
}

private final class RefuseRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@MainActor
private final class RemoteBridge: NSObject, ObservableObject, WKNavigationDelegate {
    #if os(macOS)
    private var paneWindows: [String: PaneWindow] = [:]
    fileprivate weak var paneWindow: PaneWindow?
    private weak var workspaceView: WKWebView?
    #endif
    #if os(visionOS)
    private let spatialLocation: PanelLocation?
    var openSpatialWindow: ((String, PanelLocation) -> Void)?

    init(spatialLocation: PanelLocation?) {
        self.spatialLocation = spatialLocation
        super.init()
    }
    #endif
    private static let views = NSHashTable<WKWebView>.weakObjects()
    private static var displayRevision = 0
    private let fontKey = "mercury-remote.font"
    private let fontSizeKey = "mercury-remote.font-size"
    private let modeKey = "mercury-remote.output-mode"
    private let usageLimitsKey = "mercury-remote.usage-limits"

    private var displaySettings: [String: Any] {
        let defaults = UserDefaults.standard
        let savedSize = defaults.integer(forKey: fontSizeKey)
        #if os(visionOS)
        let standardSize = 17
        #else
        let standardSize = 14
        #endif
        return [
            "font": defaults.string(forKey: fontKey) ?? "",
            "fontSize": (10...36).contains(savedSize) ? savedSize : standardSize,
            "mode": defaults.string(forKey: modeKey) == "terminal" ? "terminal" : "conversation",
            "usageLimits": defaults.dictionary(forKey: usageLimitsKey) ?? [:],
            "revision": Self.displayRevision,
        ]
    }

    @Published var previewURL: URL? {
        didSet {
            if let previous = oldValue, previous != previewURL {
                try? FileManager.default.removeItem(at: previous.deletingLastPathComponent())
            }
        }
    }

    private let entry = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "Web")
    private let hostsKey = "mercury-remote.hosts"
    private var hosts: [String] {
        get { UserDefaults.standard.stringArray(forKey: hostsKey) ?? [] }
        set { UserDefaults.standard.set(newValue, forKey: hostsKey) }
    }
    #if os(macOS)
    private let sshAliasesKey = "mercury-remote.ssh-aliases"
    private var sshAliases: [String: String] {
        get { UserDefaults.standard.dictionary(forKey: sshAliasesKey) as? [String: String] ?? [:] }
        set { UserDefaults.standard.set(newValue, forKey: sshAliasesKey) }
    }
    #endif
    private let network: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 20
        return URLSession(configuration: config, delegate: RefuseRedirects(), delegateQueue: nil)
    }()

    func makeView() -> WKWebView {
        let config = WKWebViewConfiguration()
        #if os(iOS) || os(visionOS)
        #if os(visionOS)
        let platform = "vision"
        #else
        let platform = "ios"
        #endif
        config.userContentController.addUserScript(WKUserScript(
            source: "window.mercuryPlatform = '\(platform)'",
            injectionTime: .atDocumentStart, forMainFrameOnly: true
        ))
        #endif
        config.userContentController.addScriptMessageHandler(WeakBridge(self), contentWorld: .page, name: "mercury")
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = self
        Self.views.add(view)
        #if os(macOS)
        workspaceView = view
        #endif
        #if os(iOS) || os(visionOS)
        view.isOpaque = false
        view.scrollView.bounces = false
        #endif
        if let entry {
            view.loadFileURL(entry, allowingReadAccessTo: entry.deletingLastPathComponent())
        } else {
            view.loadHTMLString("Mercury Remote is missing its bundled workspace files.", baseURL: nil)
        }
        return view
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url == entry ? .allow : .cancel)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url == entry,
              let payload = message.body as? [String: Any],
              let action = payload["action"] as? String else {
            replyHandler(nil, "Invalid app request")
            return
        }
        Task {
            do {
                replyHandler(try await handle(action, payload), nil)
            } catch {
                replyHandler(nil, error.localizedDescription)
            }
        }
    }

    private func handle(_ action: String, _ payload: [String: Any]) async throws -> Any {
        if action == "workspaceSettings" {
            var settings: [String: Any] = ["display": displaySettings]
            #if os(macOS)
            if let paneWindow {
                settings["pane"] = paneWindow.location.fields
                settings["state"] = paneWindow.state
            } else {
                settings["detached"] = paneWindows.values.map { $0.location.fields }
            }
            #endif
            #if os(visionOS)
            if let spatialLocation {
                settings[spatialLocation.pane.isEmpty ? "review" : "pane"] = spatialLocation.fields
            }
            #endif
            return settings
        }
        if action == "fonts" { return fontFamilies() }
        if action == "setDisplay" {
            let defaults = UserDefaults.standard
            switch payload["setting"] as? String {
            case "font":
                guard let family = payload["value"] as? String, family.isEmpty || fontFamilies().contains(family) else {
                    throw RemoteError("That font is unavailable on this device.")
                }
                defaults.set(family, forKey: fontKey)
            case "fontSize":
                guard let size = payload["value"] as? Int, (10...36).contains(size) else {
                    throw RemoteError("Choose a text size from 10 to 36.")
                }
                defaults.set(size, forKey: fontSizeKey)
            case "mode":
                guard let mode = payload["value"] as? String, ["conversation", "terminal"].contains(mode) else {
                    throw RemoteError("Choose Conversation or Terminal.")
                }
                defaults.set(mode, forKey: modeKey)
            case "usageLimits":
                guard let values = payload["value"] as? [String: Any], let role = values["role"] as? String,
                      ["claude-code", "codex", "symi"].contains(role),
                      let total = values["total"] as? Int, (0...10_000_000_000).contains(total),
                      let rate = values["rate"] as? Int, (0...10_000_000_000).contains(rate) else {
                    throw RemoteError("Enter whole-token thresholds from 0 to 10 billion.")
                }
                var limits = defaults.dictionary(forKey: usageLimitsKey) ?? [:]
                limits[role] = ["total": total, "rate": rate]
                defaults.set(limits, forKey: usageLimitsKey)
            default:
                throw RemoteError("Unknown display setting.")
            }
            Self.displayRevision += 1
            let settings = displaySettings
            for view in Self.views.allObjects {
                view.callAsyncJavaScript("window.mercuryDisplayChanged?.(settings)", arguments: ["settings": settings],
                                         in: nil, in: .page, completionHandler: nil)
            }
            return settings
        }
        #if os(macOS)
        if action == "paneState", let paneWindow {
            paneWindow.state = panelState(payload)
            return true
        }
        if action == "redockSelf", let paneWindow {
            paneWindow.state = panelState(payload)
            paneWindow.window.close()
            return true
        }
        #endif
        if action == "copyText" {
            guard let text = payload["text"] as? String, !text.isEmpty else {
                throw RemoteError("There is no text to copy.")
            }
            #if os(macOS)
            NSPasteboard.general.clearContents()
            guard NSPasteboard.general.setString(text, forType: .string) else {
                throw RemoteError("Could not write to the clipboard.")
            }
            #else
            UIPasteboard.general.string = text
            #endif
            return true
        }
        #if os(macOS)
        if action == "pasteText" { return NSPasteboard.general.string(forType: .string) ?? "" }
        #elseif os(visionOS)
        if action == "pasteText" { return UIPasteboard.general.string ?? "" }
        #endif
        if action == "hosts" {
            #if os(macOS)
            let aliases = sshAliases
            return hosts.map { ["address": $0, "sshAlias": aliases[$0] ?? ""] }
            #else
            return hosts.map { ["address": $0] }
            #endif
        }
        if action == "save" {
            let host = try await normalize(payload["host"] as? String ?? "")
            let data = try await request("sessions", host, [:])
            guard let response = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  response["sessions"] is [[String: Any]] else {
                throw RemoteError("This address did not return a Mercury session list.")
            }
            if !hosts.contains(host) { hosts += [host] }
            return host
        }
        guard let host = payload["host"] as? String, hosts.contains(host) else {
            throw RemoteError("Add this host before connecting.")
        }
        #if os(visionOS)
        if action == "openSpatialWindow" {
            guard spatialLocation == nil,
                  let openSpatialWindow, let scene = payload["scene"] as? String,
                  ["agent", "monitor", "review"].contains(scene),
                  let session = payload["session"] as? String, !session.isEmpty,
                  let name = payload["name"] as? String, !name.isEmpty else {
                throw RemoteError("Choose a window in the Mercury workspace.")
            }
            let pane = payload["pane"] as? String ?? ""
            guard scene == "review" ? pane.isEmpty :
                    pane.range(of: #"^%[0-9]+$"#, options: .regularExpression) != nil else {
                throw RemoteError("This Mercury pane could not be opened.")
            }
            openSpatialWindow(scene, PanelLocation(host: host, session: session, name: name, pane: pane))
            return true
        }
        #endif
        #if os(macOS)
        if ["detachPane", "redockPane", "focusPane"].contains(action) {
            guard paneWindow == nil, let session = payload["session"] as? String, !session.isEmpty,
                  let pane = payload["pane"] as? String,
                  pane.range(of: #"^%[0-9]+$"#, options: .regularExpression) != nil,
                  let name = payload["name"] as? String else {
                throw RemoteError("Choose a pane in the main workspace.")
            }
            let location = PanelLocation(host: host, session: session, name: name, pane: pane)
            if let existing = paneWindows[location.key] {
                if action == "redockPane" { existing.window.close() }
                else { existing.window.makeKeyAndOrderFront(nil) }
                return true
            }
            guard action == "detachPane" else { return false }
            let title = (payload["title"] as? String ?? "Mercury Remote") + " — " + name
            let detached = PaneWindow(location: location, title: title, state: panelState(payload))
            detached.onClose = { [weak self] state in
                guard let self else { return }
                self.paneWindows.removeValue(forKey: location.key)
                self.workspaceView?.callAsyncJavaScript(
                    "window.mercuryPanelReturned?.(panel, state)", arguments: ["panel": location.fields, "state": state],
                    in: nil, in: .page, completionHandler: nil
                )
                self.workspaceView?.window?.makeKeyAndOrderFront(nil)
            }
            paneWindows[location.key] = detached
            detached.window.makeKeyAndOrderFront(nil)
            return true
        }
        if action == "saveSSHAlias" {
            let alias = (payload["alias"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            guard alias.isEmpty || alias.range(of: #"^[A-Za-z0-9][A-Za-z0-9_.-]{0,252}\z"#,
                                               options: .regularExpression) != nil else {
                throw RemoteError("Enter the Host alias from your SSH config, such as spark1.")
            }
            sshAliases[host] = alias.isEmpty ? nil : alias
            return alias
        }
        if action == "openCodeReview" {
            guard let device = URLComponents(string: host)?.host?.split(separator: ".").first else {
                throw RemoteError("This host does not have a valid SSH name.")
            }
            let alias = sshAliases[host] ?? String(device)
            let data = try await request("review", host, payload)
            let review = try JSONDecoder().decode(CodeReview.self, from: data)
            var response: [String: Any] = ["project": review.project, "parent": review.parent,
                                           "selected": review.selected, "files": review.files,
                                           "more": review.more, "sshAlias": alias]
            do {
                try await launchCodeReview(review, sshAlias: alias)
            } catch {
                response["launchError"] = error.localizedDescription
            }
            return response
        }
        #endif
        if action == "remove" {
            hosts.removeAll { $0 == host }
            #if os(macOS)
            sshAliases.removeValue(forKey: host)
            #endif
            return true
        }
        let data = try await request(action == "preview" ? "file" : action, host, payload)
        if action == "preview" {
            guard let path = payload["path"] as? String, let name = path.split(separator: "/").last,
                  !name.hasPrefix("."), data.count <= 16 * 1024 * 1024 else {
                throw RemoteError("This file cannot be previewed.")
            }
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            let file = directory.appendingPathComponent(String(name))
            try data.write(to: file, options: .atomic)
            previewURL = file
            return true
        }
        return try JSONSerialization.jsonObject(with: data)
    }

    private func fontFamilies() -> [String] {
        #if os(macOS)
        NSFontManager.shared.availableFontFamilies
        #else
        UIFont.familyNames
        #endif
    }

    #if os(macOS)
    private func launchCodeReview(_ review: CodeReview, sshAlias: String) async throws {
        guard let code = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.microsoft.VSCode") else {
            throw RemoteError("Install Visual Studio Code and its Remote – SSH extension to open the Mercury review.")
        }
        func remoteURI(_ path: String) -> String? {
            guard path.hasPrefix("/") else { return nil }
            var uri = URLComponents()
            uri.scheme = "vscode-remote"
            uri.host = "ssh-remote+" + sshAlias
            uri.path = path
            return uri.string
        }
        guard let project = remoteURI(review.project), let original = remoteURI(review.original),
              let modified = remoteURI(review.modified) else {
            throw RemoteError("The host did not return a valid Mercury review.")
        }
        let process = Process()
        process.executableURL = code.appendingPathComponent("Contents/Resources/app/bin/code")
        process.arguments = ["--folder-uri=\(project)", "--diff", "--file-uri=\(original)", "--file-uri=\(modified)"]
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            process.terminationHandler = { process in
                if process.terminationStatus == 0 {
                    continuation.resume()
                } else {
                    continuation.resume(throwing: RemoteError("VS Code rejected the launch. Check Remote – SSH and the host alias \(sshAlias)."))
                }
            }
            do { try process.run() }
            catch { continuation.resume(throwing: RemoteError("Could not run the VS Code launcher: \(error.localizedDescription)")) }
        }
    }

    func refreshOpenViews() {
        for view in Self.views.allObjects {
            view.callAsyncJavaScript("window.mercuryForeground?.()", arguments: [:], in: nil,
                                     in: .page, completionHandler: nil)
        }
    }

    private func panelState(_ payload: [String: Any]) -> [String: Any] {
        let state = payload["state"] as? [String: Any] ?? [:]
        return ["draft": String((state["draft"] as? String ?? "").prefix(8192)),
                "scrollback": state["scrollback"] as? Bool ?? false,
                "hidden": state["hidden"] as? Bool ?? false]
    }

    func closePaneWindows() {
        workspaceView = nil
        for panel in Array(paneWindows.values) { panel.window.close() }
    }
    #endif

    private func normalize(_ address: String) async throws -> String {
        let address = address.trimmingCharacters(in: .whitespacesAndNewlines)
        let hasScheme = address.contains("://")
        let raw = hasScheme ? address : "https://" + address
        guard var url = URLComponents(string: raw), url.scheme?.lowercased() == "https",
              let host = url.host?.lowercased(), !host.isEmpty,
              url.user == nil, url.password == nil, url.fragment == nil, url.query == nil,
              ["", "/"].contains(url.path), (1...65535).contains(url.port ?? 443) else {
            throw RemoteError("Enter a Tailscale device name or HTTPS address.")
        }
        url.scheme = "https"
        url.path = ""
        if host.hasSuffix(".ts.net") {
            url.host = host
            if url.port == nil && !hasScheme { url.port = 8444 }
        } else {
            guard host.range(of: #"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"#,
                             options: .regularExpression) != nil else {
                throw RemoteError("Enter a Tailscale device name or HTTPS address.")
            }
            let savedNames = Set(hosts.compactMap { URLComponents(string: $0)?.host })
            let matches = savedNames.filter { $0.hasPrefix(host + ".") }
            let suffixes = Set(savedNames.compactMap { $0.split(separator: ".", maxSplits: 1).dropFirst().first })
            let fullName: String?
            if matches.count == 1 {
                fullName = matches.first
            } else {
                let suffix = suffixes.count == 1 ? suffixes.first : nil
                fullName = await Task.detached(priority: .userInitiated) {
                    magicDNSHostname(for: host, lookup: host) ?? suffix.flatMap {
                        magicDNSHostname(for: host, lookup: "\(host).\($0)")
                    }
                }.value
            }
            guard let fullName else {
                throw RemoteError("Couldn’t find \(host) with MagicDNS. Check Tailscale or paste the full Serve URL.")
            }
            url.host = fullName
            if url.port == nil { url.port = 8444 }
        }
        guard let endpoint = url.url else { throw RemoteError("Invalid host address.") }
        return endpoint.absoluteString
    }

    private func request(_ route: String, _ host: String, _ payload: [String: Any]) async throws -> Data {
        guard ["sessions", "snapshot", "input", "assets", "file", "changes", "review", "dashboard", "sync"].contains(route),
              var url = URLComponents(string: host) else {
            throw RemoteError("Unknown Mercury Remote request.")
        }
        url.path = "/v1/" + route
        url.queryItems = ["session", "pane", "history", "reflow", "path"].compactMap { key in
            (payload[key] as? String).map { URLQueryItem(name: key, value: $0) }
        }
        url.percentEncodedQuery = url.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        guard let endpoint = url.url else { throw RemoteError("Invalid host address.") }
        var request = URLRequest(url: endpoint)
        if ["input", "dashboard"].contains(route), let input = payload["input"] {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: input)
        }
        if route == "review" || route == "sync" {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, response) = try await network.data(for: request)
        guard let response = response as? HTTPURLResponse, response.statusCode == 200 else {
            if (response as? HTTPURLResponse)?.statusCode == 401 {
                throw RemoteError("This host needs to be upgraded to Tailscale sign-in.")
            }
            let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: String]
            throw RemoteError(body?["error"] ?? "The relay did not accept the request. Check Tailscale Serve.")
        }
        return data
    }
}

@MainActor
private final class WeakBridge: NSObject, WKScriptMessageHandlerWithReply {
    weak var bridge: RemoteBridge?
    init(_ bridge: RemoteBridge) { self.bridge = bridge }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard let bridge else { replyHandler(nil, "The workspace closed."); return }
        bridge.userContentController(controller, didReceive: message, replyHandler: replyHandler)
    }
}
