import SwiftUI
import WatchConnectivity
import UserNotifications

@main
struct MercuryWatch: App {
    @StateObject private var phone = PhoneLink()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            ScrollView {
                VStack(alignment: .leading, spacing: 7) {
                    Label("Mercury", systemImage: "paperplane.fill")
                        .font(.caption.bold()).foregroundStyle(.mint)
                    Text(phone.label).font(.headline).lineLimit(3)
                    ForEach(Array(phone.alerts.enumerated()), id: \.offset) { _, alert in
                        Label(alert, systemImage: "exclamationmark.circle.fill")
                            .foregroundColor(alert.hasPrefix("ALARM ·") ? .red : .orange).font(.caption)
                            .privacySensitive()
                    }
                    if !phone.brief.isEmpty {
                        Text(phone.brief).privacySensitive()
                    }
                    Button(action: phone.ask) {
                        Label(phone.waiting ? "Asking…" : "Status", systemImage: "waveform")
                    }
                    .tint(.mint)
                    .disabled(!phone.ready || phone.waiting)
                    Text(phone.ready ? "Asks the lead for 10 words" : "Open Mercury on your paired iPhone")
                        .font(.caption2).foregroundStyle(.secondary)
                    if !phone.authorized {
                        Button("Enable alerts") { Task { await phone.authorize() } }
                    }
                    if !phone.note.isEmpty { Text(phone.note).font(.caption2) }
                    Text(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "")
                        .font(.caption2).foregroundStyle(.secondary)
                }
            }
            .task(id: phase) {
                if phase == .active { await phone.permissions() }
            }
        }
        .backgroundTask(.watchConnectivity) {
            await phone.drain()
        }
    }
}

@MainActor
final class PhoneLink: NSObject, ObservableObject, WCSessionDelegate {
    @Published var label = "Waiting for iPhone"
    @Published var alerts = [String]()
    @Published var ready = false
    @Published var authorized = false
    @Published var waiting = false
    @Published var brief = ""
    @Published var note = ""
    private var token = ""
    private var request: Task<Void, Never>?
    private let link = WCSession.default
    private let notifications = UNUserNotificationCenter.current()
    private var updating = false

    override init() {
        super.init()
        link.delegate = self
        link.activate()
    }

    func permissions() async {
        let status = await notifications.notificationSettings().authorizationStatus
        guard !Task.isCancelled else { return }
        authorized = status == .authorized || status == .provisional
        if status == .denied { note = "Allow notifications in Watch settings." }
        if authorized { note = "" }
    }

    func authorize() async {
        do {
            _ = try await notifications.requestAuthorization(options: [.alert, .sound])
            await permissions()
        } catch { note = "Couldn’t enable alerts." }
    }

    func drain() async {
        let deadline = Date().addingTimeInterval(5)
        while !Task.isCancelled && Date() < deadline &&
              (link.activationState != .activated || link.hasContentPending || updating) {
            do { try await Task.sleep(nanoseconds: 100_000_000) } catch { return }
        }
        guard !Task.isCancelled, link.activationState == .activated, !updating else { return }
        await receive(link.receivedApplicationContext)
    }

    private func receive(_ context: [String: Any]) async {
        guard let id = context["token"] as? String, let name = context["label"] as? String,
              let events = context["alerts"] as? [String], let date = context["date"] as? Double else { return }
        if token != id {
            token = id
            request?.cancel()
            waiting = false
            brief = ""
        }
        label = name
        alerts = events
        ready = link.activationState == .activated && context["available"] as? Bool == true
        let key = "mercury.watch.seen"
        let previous = UserDefaults.standard.stringArray(forKey: key) ?? []
        let ids = context["eventIDs"] as? [String] ?? events.map { id + $0 }
        guard ids.count == events.count else { return }
        let known = Set(previous)
        let unseen = zip(ids, events).filter { !known.contains($0.0) }
        UserDefaults.standard.set(ids, forKey: key)
        let active = Set(ids)
        let resolved = previous.filter { !active.contains($0) }.map { "mercury." + $0 }
        if !resolved.isEmpty { notifications.removeDeliveredNotifications(withIdentifiers: resolved) }
        guard let first = unseen.first, Date().timeIntervalSince1970 - date < 3600 else { return }
        updating = true
        defer { updating = false }
        await permissions()
        guard authorized, id == token, events == alerts,
              UserDefaults.standard.stringArray(forKey: key) == ids else { return }
        let content = UNMutableNotificationContent()
        let identifier = "mercury." + first.0
        let fresh = unseen.map { $0.1 }
        let urgent = fresh.contains { $0.hasPrefix("ALARM ·") }
        let attention = fresh.contains { $0.hasPrefix("ALERT ·") }
        if urgent || attention {
            content.title = urgent ? "Mercury ALARM" : "Mercury ALERT"
            let question = unseen.contains { $0.0.hasPrefix("question.") }
            content.body = question ? "An agent also has a question. Open Mercury." : "Open Mercury to review the request."
        } else {
            content.title = first.0.hasPrefix("question.") ? "Mercury question" : "Mercury needs attention"
            content.body = fresh.joined(separator: " ")
        }
        content.sound = .default
        do { try await notifications.add(UNNotificationRequest(identifier: identifier, content: content, trigger: nil)) }
        catch { note = "Alert delivery unavailable." }
    }

    private func exchange(_ payload: [String: String]) async throws -> [String: Any] {
        guard link.activationState == .activated else { throw LinkError.disconnected }
        return try await withCheckedThrowingContinuation { continuation in
            link.sendMessage(payload, replyHandler: { continuation.resume(returning: $0) },
                             errorHandler: { continuation.resume(throwing: $0) })
        }
    }

    private enum LinkError: Error { case disconnected }

    func ask() {
        guard ready, !waiting else { return }
        let selected = token
        waiting = true
        brief = ""
        request = Task {
            defer { if !Task.isCancelled { waiting = false } }
            do {
                // Never repeat the write. Follow-up reads are tied to its receipt.
                var message = ["action": "status", "token": selected]
                let deadline = Date().addingTimeInterval(60)
                repeat {
                    let response = try await exchange(message)
                    guard !Task.isCancelled, selected == token else { return }
                    if let text = response["brief"] as? String ?? response["error"] as? String {
                        brief = text
                        return
                    }
                    guard let query = response["query"] as? String else { throw LinkError.disconnected }
                    message = ["action": "check", "token": selected, "query": query]
                    try await Task.sleep(nanoseconds: 3_000_000_000)
                } while Date() < deadline
                brief = "Still waiting. Check iPhone."
            } catch {
                if !Task.isCancelled { brief = "Connection lost. Check iPhone before retrying." }
            }
        }
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState,
                             error: Error?) {
        Task { @MainActor in
            if state == .activated { await self.receive(session.receivedApplicationContext) }
            else { self.note = "Couldn’t reach iPhone." }
        }
    }

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext context: [String: Any]) {
        Task { @MainActor in await self.receive(context) }
    }
}
