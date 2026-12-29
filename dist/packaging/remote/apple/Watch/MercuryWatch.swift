import SwiftUI
import WatchConnectivity
import UserNotifications

@main
struct MercuryWatch: App {
    @StateObject private var phone = PhoneLink()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            Group {
                if phone.pages.isEmpty {
                    ScrollView {
                        VStack {
                            PhoneAlerts(phone: phone)
                            Text(phone.loading ? "Finding sessions…" : "No sessions")
                            Text(phone.connection).font(.caption2)
                            Button("Refresh") { Task { await phone.refresh() } }
                                .disabled(phone.loading || !phone.activated)
                        }
                    }
                } else {
                    TabView(selection: $phone.selection) {
                        ForEach(phone.pages) { page in
                            SessionPage(phone: phone, page: page).tag(page.id)
                        }
                    }
                    .tabViewStyle(.page)
                }
            }
            .task(id: phase == .active && phone.activated) {
                if phase == .active && phone.activated {
                    await phone.permissions()
                    await phone.refresh()
                }
            }
        }
        .backgroundTask(.watchConnectivity) {
            await phone.drain()
        }
    }
}

private struct WatchPage: Identifiable {
    let id: String
    let label: String
}

private struct PhoneAlerts: View {
    @ObservedObject var phone: PhoneLink

    var body: some View {
        if !phone.alerts.isEmpty {
            Text("iPhone alerts · " + phone.label).font(.caption.bold())
            ForEach(Array(phone.alerts.enumerated()), id: \.offset) { _, alert in
                Label(alert, systemImage: "exclamationmark.circle.fill")
                    .foregroundColor(alert.hasPrefix("ALARM ·") ? .red : .orange).font(.caption)
                    .privacySensitive()
            }
        }
    }
}

private struct SessionPage: View {
    @ObservedObject var phone: PhoneLink
    let page: WatchPage
    @State private var draft = ""

    private static let version: String = {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
        let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? ""
        return "\(version) (\(build))"
    }()

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 7) {
                Label("Mercury", systemImage: "paperplane.fill")
                    .font(.caption.bold()).foregroundStyle(.mint)
                Text(page.label).font(.headline).privacySensitive()
                PhoneAlerts(phone: phone)
                if let text = phone.replies[page.id] { Text(text).privacySensitive() }
                Button { phone.ask(page.id) } label: {
                    Label(phone.waiting.contains(page.id) ? "Asking…" : "Status", systemImage: "waveform")
                }
                .tint(.mint)
                .disabled(phone.waiting.contains(page.id))
                Text("Asks the lead for 10 words").font(.caption2).foregroundStyle(.secondary)
                // watchOS chooses the input method. Dictation returns a draft
                // to this session, and only Send to lead contacts the phone.
                TextFieldLink(prompt: Text("Ask the lead")) {
                    Label(draft.isEmpty ? "Talk to lead" : "Dictate again", systemImage: "mic.fill")
                } onSubmit: { text in
                    let spoken = text.trimmingCharacters(in: .whitespacesAndNewlines)
                    if !spoken.isEmpty { draft = spoken }
                }
                .tint(.mint)
                .accessibilityHint("Dictate or type a question, then review it before sending.")
                if draft.isEmpty {
                    Text("If the keyboard opens, tap the microphone.")
                        .font(.caption2).foregroundStyle(.secondary)
                } else {
                    Text(draft).privacySensitive()
                    if draft.unicodeScalars.count > 400 {
                        Text("Limit to 400 characters.").font(.caption2).foregroundStyle(.orange)
                    }
                    Text("To the lead in " + page.label).font(.caption2).privacySensitive()
                    Button {
                        phone.ask(page.id, question: draft)
                        draft = ""
                    } label: {
                        Label("Send to lead", systemImage: "paperplane.fill")
                    }
                    .tint(.mint)
                    .disabled(phone.selection != page.id || phone.waiting.contains(page.id) || draft.unicodeScalars.count > 400)
                    Button("Cancel") { draft = "" }
                }
                if !phone.authorized {
                    Button("Enable alerts") { Task { await phone.authorize() } }
                }
                if !phone.note.isEmpty { Text(phone.note).font(.caption2) }
                if !phone.connection.isEmpty { Text(phone.connection).font(.caption2) }
                Button("Refresh sessions") { Task { await phone.refresh() } }
                    .disabled(phone.loading)
                Text(Self.version)
                    .font(.caption2).foregroundStyle(.secondary)
            }
            .padding(.bottom, 18)
        }
    }
}

@MainActor
private final class PhoneLink: NSObject, ObservableObject, WCSessionDelegate {
    @Published var pages = [WatchPage]()
    @Published var selection = ""
    @Published var connection = ""
    @Published var activated = false
    @Published var loading = false
    @Published var waiting = Set<String>()
    @Published var replies = [String: String]()
    @Published var label = "Waiting for iPhone"
    @Published var alerts = [String]()
    @Published var authorized = false
    @Published var note = ""
    private var token = ""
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
        token = id
        label = name
        alerts = events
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

    func refresh() async {
        guard link.activationState == .activated, !loading else { return }
        loading = true
        defer { loading = false }
        do {
            let result = try await exchange(["action": "sessions"])
            guard let rows = result["pages"] as? [[String: String]] else { throw LinkError.disconnected }
            let updated = rows.compactMap { row -> WatchPage? in
                guard let id = row["id"], let label = row["label"] else { return nil }
                return WatchPage(id: id, label: label)
            }
            let ids = Set(updated.map(\.id))
            guard ids.count == rows.count else { throw LinkError.disconnected }
            if !ids.contains(selection) {
                selection = rows.first { $0["selected"] == "yes" }?["id"] ?? updated.first?.id ?? ""
            }
            pages = updated
            replies = replies.filter { ids.contains($0.key) }
            connection = (result["offline"] as? Int ?? 0) > 0 ? "Some hosts are offline." : ""
        } catch {
            connection = "Open Mercury on your paired iPhone and refresh."
        }
    }

    func ask(_ selected: String, question: String? = nil) {
        guard selection == selected, waiting.insert(selected).inserted else { return }
        replies[selected] = nil
        Task {
            defer { waiting.remove(selected) }
            do {
                // Swipes never retarget a write or its follow-up reads.
                var message = ["action": question == nil ? "status" : "ask", "token": selected]
                message["question"] = question
                let deadline = Date().addingTimeInterval(60)
                repeat {
                    let response = try await exchange(message)
                    guard pages.contains(where: { $0.id == selected }) else { return }
                    if let text = response["brief"] as? String ?? response["error"] as? String {
                        replies[selected] = text
                        return
                    }
                    guard let query = response["query"] as? String else { throw LinkError.disconnected }
                    message = ["action": "check", "token": selected, "query": query]
                    try await Task.sleep(nanoseconds: 3_000_000_000)
                } while Date() < deadline
                replies[selected] = "Still waiting. Check iPhone."
            } catch {
                replies[selected] = "Connection lost. Check iPhone before retrying."
            }
        }
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState,
                             error: Error?) {
        Task { @MainActor in
            self.activated = state == .activated
            if self.activated { await self.receive(session.receivedApplicationContext) }
            else { self.connection = "Couldn’t reach iPhone." }
        }
    }

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext context: [String: Any]) {
        Task { @MainActor in await self.receive(context) }
    }
}
