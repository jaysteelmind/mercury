import Darwin
import Foundation
import QuickLook
#if os(macOS)
import AppKit
#else
import Security
import UIKit
#endif
import SwiftUI
import WebKit

@main
struct MercuryRemoteApp: App {
    var body: some Scene {
        WindowGroup("Mercury Remote") {
            WorkspaceView()
        }
        #if os(macOS)
        .defaultSize(width: 1220, height: 820)
        #endif
    }
}

private struct WorkspaceView: View {
    @StateObject private var bridge = RemoteBridge()

    var body: some View {
        WorkspaceWebView(bridge: bridge)
            .quickLookPreview($bridge.previewURL)
        #if os(macOS)
            .frame(minWidth: 570, minHeight: 420)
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
private enum MacTokenStore {
    private static func isPrivate(_ url: URL, type: mode_t) throws -> Bool {
        var info = stat()
        if lstat(url.path, &info) != 0 {
            if errno == ENOENT { return false }
            throw RemoteError("Could not inspect the local relay token storage.")
        }
        guard info.st_uid == getuid(), (info.st_mode & mode_t(S_IFMT)) == type,
              (info.st_mode & 0o077) == 0 else {
            throw RemoteError("The local relay token storage must be private to your Mac user.")
        }
        return true
    }

    private static func location(create: Bool) throws -> URL? {
        let files = FileManager.default
        let base = try files.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                 appropriateFor: nil, create: create)
        let directory = base.appendingPathComponent("Mercury Remote", isDirectory: true)
        let directoryExists = try isPrivate(directory, type: mode_t(S_IFDIR))
        if !directoryExists {
            guard create else { return nil }
            try files.createDirectory(at: directory, withIntermediateDirectories: false,
                                      attributes: [.posixPermissions: 0o700])
        }
        return directory.appendingPathComponent("relay-tokens.json")
    }

    static func read() throws -> [String: String] {
        guard let file = try location(create: false), try isPrivate(file, type: mode_t(S_IFREG)) else { return [:] }
        return try JSONDecoder().decode([String: String].self, from: Data(contentsOf: file))
    }

    static func write(_ tokens: [String: String]) throws {
        guard let file = try location(create: true) else {
            throw RemoteError("Could not open the local relay token storage.")
        }
        _ = try isPrivate(file, type: mode_t(S_IFREG))
        let temporary = file.deletingLastPathComponent().appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: temporary) }
        try JSONEncoder().encode(tokens).write(to: temporary, options: .withoutOverwriting)
        guard chmod(temporary.path, 0o600) == 0, rename(temporary.path, file.path) == 0 else {
            throw RemoteError("Could not save the local relay token.")
        }
    }
}

private struct PanelLocation {
    let host: String
    let session: String
    let name: String
    let pane: String

    var key: String { host + "|" + session + "|" + pane }
    var fields: [String: String] { ["host": host, "session": session, "name": name, "pane": pane] }
}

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
    private static var savedTokens = (try? MacTokenStore.read()) ?? [:]
    private var paneWindows: [String: PaneWindow] = [:]
    fileprivate weak var paneWindow: PaneWindow?
    private weak var workspaceView: WKWebView?
    #endif
    private static let views = NSHashTable<WKWebView>.weakObjects()
    private let fontKey = "mercury-remote.font"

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
    private let network: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 20
        return URLSession(configuration: config, delegate: RefuseRedirects(), delegateQueue: nil)
    }()

    func makeView() -> WKWebView {
        let config = WKWebViewConfiguration()
        #if os(iOS)
        config.userContentController.addUserScript(WKUserScript(
            source: "document.documentElement.dataset.platform = 'ios'",
            injectionTime: .atDocumentEnd, forMainFrameOnly: true
        ))
        #endif
        config.userContentController.addScriptMessageHandler(WeakBridge(self), contentWorld: .page, name: "mercury")
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = self
        Self.views.add(view)
        #if os(macOS)
        workspaceView = view
        #endif
        #if os(iOS)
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
            var settings: [String: Any] = ["font": UserDefaults.standard.string(forKey: fontKey) ?? ""]
            #if os(macOS)
            if let paneWindow {
                settings["pane"] = paneWindow.location.fields
                settings["state"] = paneWindow.state
            } else {
                settings["detached"] = paneWindows.values.map { $0.location.fields }
            }
            #endif
            return settings
        }
        if action == "fonts" { return fontFamilies() }
        if action == "setFont" {
            guard let family = payload["font"] as? String, family.isEmpty || fontFamilies().contains(family) else {
                throw RemoteError("That font is unavailable on this device.")
            }
            UserDefaults.standard.set(family, forKey: fontKey)
            for view in Self.views.allObjects {
                view.callAsyncJavaScript("window.mercuryFontChanged?.(font)", arguments: ["font": family],
                                         in: nil, in: .page, completionHandler: nil)
            }
            return true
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
        #endif
        if action == "hosts" {
            return hosts.map { host -> [String: Any] in
                #if os(macOS)
                return ["address": host, "needsToken": Self.savedTokens[host] == nil]
                #else
                return ["address": host, "needsToken": false]
                #endif
            }
        }
        if action == "save" {
            let token = (payload["token"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            guard token.range(of: #"^[A-Za-z0-9_+/=-]{32,128}$"#, options: .regularExpression) != nil else {
                throw RemoteError("Enter the access token from the Mercury host.")
            }
            let host = try await normalize(payload["host"] as? String ?? "")
            let data = try await request("sessions", host, token, [:])
            _ = try JSONSerialization.jsonObject(with: data)
            try store(token, for: host)
            if !hosts.contains(host) { hosts += [host] }
            return host
        }
        guard let host = payload["host"] as? String, hosts.contains(host) else {
            throw RemoteError("Add this host before connecting.")
        }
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
        if action == "editProject" {
            guard let path = payload["path"] as? String, path.hasPrefix("/"),
                  let alias = URLComponents(string: host)?.host?.split(separator: ".").first else {
                throw RemoteError("This session does not have a remote project directory.")
            }
            guard let code = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.microsoft.VSCode") else {
                throw RemoteError("Install Visual Studio Code to open the remote project.")
            }
            var folder = URLComponents()
            folder.scheme = "vscode-remote"
            folder.host = "ssh-remote+" + String(alias)
            folder.path = path
            guard let folderURL = folder.string else { throw RemoteError("Invalid remote project path.") }
            let process = Process()
            process.executableURL = code.appendingPathComponent("Contents/Resources/app/bin/code")
            process.arguments = ["--folder-uri", folderURL]
            try process.run()
            return true
        }
        #endif
        if action == "remove" {
            try forgetToken(for: host)
            hosts.removeAll { $0 == host }
            return true
        }
        let data = try await request(action == "preview" ? "file" : action, host, try token(for: host), payload)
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
    private func panelState(_ payload: [String: Any]) -> [String: Any] {
        let state = payload["state"] as? [String: Any] ?? [:]
        return ["draft": String((state["draft"] as? String ?? "").prefix(8192)),
                "terminal": state["terminal"] as? Bool ?? false,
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
        let raw = address.contains("://") ? address : "https://" + address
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

    private func request(_ route: String, _ host: String, _ token: String,
                         _ payload: [String: Any]) async throws -> Data {
        guard ["sessions", "snapshot", "input", "assets", "file"].contains(route),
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
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        if route == "input", let input = payload["input"] {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: input)
        }
        let (data, response) = try await network.data(for: request)
        guard let response = response as? HTTPURLResponse, response.statusCode == 200 else {
            let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: String]
            throw RemoteError(body?["error"] ?? "The relay did not accept the request. Check Tailscale Serve.")
        }
        return data
    }

    #if os(macOS)
    private func token(for host: String) throws -> String {
        guard let token = Self.savedTokens[host] else {
            throw RemoteError("Enter the host access token in Hosts.")
        }
        return token
    }

    private func store(_ token: String, for host: String) throws {
        var tokens = Self.savedTokens
        tokens[host] = token
        try MacTokenStore.write(tokens)
        Self.savedTokens = tokens
    }

    private func forgetToken(for host: String) throws {
        var tokens = Self.savedTokens
        guard tokens.removeValue(forKey: host) != nil else { return }
        try MacTokenStore.write(tokens)
        Self.savedTokens = tokens
    }
    #else
    private func keychainQuery(_ host: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "com.4minds.mercuryremote",
         kSecAttrAccount as String: host]
    }

    private func token(for host: String) throws -> String {
        var query = keychainQuery(host)
        query[kSecReturnData as String] = true
        var result: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data, let token = String(data: data, encoding: .utf8) else {
            throw RemoteError("Add this host again to refresh its Keychain token.")
        }
        return token
    }

    private func store(_ token: String, for host: String) throws {
        var query = keychainQuery(host)
        let value = [kSecValueData as String: Data(token.utf8)]
        let updated = SecItemUpdate(query as CFDictionary, value as CFDictionary)
        if updated == errSecSuccess { return }
        guard updated == errSecItemNotFound else { throw RemoteError("Could not update the Keychain token.") }
        query.merge(value) { _, latest in latest }
        query[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        guard SecItemAdd(query as CFDictionary, nil) == errSecSuccess else {
            throw RemoteError("Could not save the host token in Keychain.")
        }
    }

    private func forgetToken(for host: String) throws {
        let result = SecItemDelete(keychainQuery(host) as CFDictionary)
        guard result == errSecSuccess || result == errSecItemNotFound else {
            throw RemoteError("Could not remove this token from Keychain.")
        }
    }
    #endif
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
