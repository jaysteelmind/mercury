import AVFoundation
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
                if let line = alert.firstIndex(of: "\n"), alert[..<line].hasSuffix(" asks") {
                    VStack(alignment: .leading, spacing: 4) {
                        Label(String(alert[..<line]), systemImage: "questionmark.bubble.fill")
                            .font(.caption.bold()).foregroundStyle(.mint)
                        Text(verbatim: String(alert[alert.index(after: line)...]))
                            .fixedSize(horizontal: false, vertical: true)
                        Text("Answer on iPhone").font(.caption2).foregroundStyle(.secondary)
                    }.privacySensitive()
                } else {
                    Label(alert, systemImage: "exclamationmark.circle.fill")
                        .foregroundColor(alert.hasPrefix("ALARM ·") ? .red : .orange).font(.caption)
                        .privacySensitive()
                }
            }
        }
    }
}

private struct SessionPage: View {
    @ObservedObject var phone: PhoneLink
    let page: WatchPage
    @State private var draft = ""
    @State private var talking = false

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
                Text("Asks the lead when ready, otherwise shows session status.").font(.caption2).foregroundStyle(.secondary)
                Button { talking = true } label: {
                    Label(draft.isEmpty ? "Talk to lead" : "Dictate again", systemImage: "mic.fill")
                }
                .tint(.mint)
                .sheet(isPresented: $talking) {
                    WatchMicrophone(phone: phone, page: page, draft: $draft)
                }
                TextFieldLink(prompt: Text("Ask the lead")) {
                    Label("Type instead", systemImage: "keyboard")
                } onSubmit: { text in
                    let spoken = text.trimmingCharacters(in: .whitespacesAndNewlines)
                    if !spoken.isEmpty { draft = spoken }
                }
                if !draft.isEmpty {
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

// Only the visible sheet owns the microphone. A short mono AAC clip fits
// one immediate Watch message. Transcription returns a draft, never a send.
private struct WatchMicrophone: View {
    @ObservedObject var phone: PhoneLink
    let page: WatchPage
    @Binding var draft: String
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var recorder: AVAudioRecorder?
    @State private var cancelled = false
    @State private var done = false
    @State private var status = "Starting microphone…"

    var body: some View {
        ScrollView {
            VStack(spacing: 8) {
                Image(systemName: recorder == nil ? "mic" : "waveform")
                    .font(.title).foregroundStyle(.mint)
                Text(status).fixedSize(horizontal: false, vertical: true)
                if recorder != nil {
                    Button("Done") { done = true; recorder?.stop() }.tint(.mint)
                }
                Button("Cancel") { cancel() }
            }
        }
        .task { await listen() }
        .onDisappear { cancelled = true; recorder?.stop() }
        .task(id: phase) {
            if phase == .background || (phase != .active && recorder != nil) { cancel() }
        }
    }

    private func cancel() {
        cancelled = true
        recorder?.stop()
        dismiss()
    }

    @MainActor private func listen() async {
        let session = AVAudioSession.sharedInstance()
        let allowed: Bool
        if #available(watchOS 10, *) {
            allowed = await AVAudioApplication.requestRecordPermission()
        } else {
            allowed = await withCheckedContinuation { continuation in
                session.requestRecordPermission { continuation.resume(returning: $0) }
            }
        }
        guard allowed else { status = "Allow Mercury microphone access in Watch settings."; return }
        guard !cancelled, !Task.isCancelled, phone.selection == page.id else { return }
        let audio: Data
        do {
            try session.setCategory(.record)
            try session.setActive(true)
            defer { try? session.setActive(false) }
            let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".m4a")
            defer { try? FileManager.default.removeItem(at: url) }
            let mic = try AVAudioRecorder(url: url, settings: [
                AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: 16000,
                AVNumberOfChannelsKey: 1, AVEncoderBitRateKey: 20000
            ])
            let started = ContinuousClock.now
            guard mic.record(forDuration: 18) else { status = "Microphone unavailable."; return }
            recorder = mic
            defer { mic.stop(); recorder = nil }
            while mic.isRecording {
                status = "Listening · \(max(1, 18 - Int(mic.currentTime)))s"
                try await Task.sleep(nanoseconds: 100_000_000)
            }
            guard !cancelled, !Task.isCancelled, phone.selection == page.id else { return }
            guard done || started.duration(to: .now) >= .seconds(17) else { status = "Recording interrupted."; return }
            audio = try Data(contentsOf: url)
        } catch {
            status = "Couldn’t record. Try again or type instead."
            return
        }
        status = "Transcribing on iPhone…"
        do {
            let words = try await phone.transcribe(audio)
            guard !cancelled, !Task.isCancelled, phone.selection == page.id else { return }
            draft = words
            dismiss()
        } catch { status = error.localizedDescription }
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
        guard let ids = context["eventIDs"] as? [String], ids.count == events.count else { return }
        token = id
        label = name
        alerts = events
        let key = "mercury.watch.seen"
        let previous = UserDefaults.standard.stringArray(forKey: key) ?? []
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
        let questions = unseen.filter { $0.0.hasPrefix("question.") }.map { event in
            let text = event.1
            return text.count > 240 ? String(text.prefix(239)) + "…" : text
        }
        if urgent || attention {
            content.title = urgent ? "Mercury ALARM" : "Mercury ALERT"
            content.body = (["Open Mercury to review the request."] + questions).joined(separator: "\n")
        } else {
            content.title = first.0.hasPrefix("question.") ? "Mercury question" : "Mercury needs attention"
            let cutoffs = unseen.filter { !$0.0.hasPrefix("question.") }.map { $0.1 }
            content.body = (cutoffs + questions).joined(separator: "\n")
        }
        content.sound = .default
        do { try await notifications.add(UNNotificationRequest(identifier: identifier, content: content, trigger: nil)) }
        catch { note = "Alert delivery unavailable." }
    }

    private func exchange(_ payload: [String: Any]) async throws -> [String: Any] {
        guard link.activationState == .activated else { throw LinkError.disconnected }
        return try await withCheckedThrowingContinuation { continuation in
            link.sendMessage(payload, replyHandler: { continuation.resume(returning: $0) },
                             errorHandler: { continuation.resume(throwing: $0) })
        }
    }

    func transcribe(_ clip: Data) async throws -> String {
        guard !clip.isEmpty, clip.count <= 60 * 1024 else { throw LinkError.invalidClip }
        let result = try await exchange(["action": "transcribe", "clip": clip])
        guard let text = result["draft"] as? String, !text.isEmpty else {
            throw LinkError.speech(result["error"] as? String ?? "Update Mercury on iPhone.")
        }
        return text
    }

    private enum LinkError: LocalizedError {
        case disconnected, invalidClip, speech(String)
        var errorDescription: String? {
            switch self {
            case .disconnected: return "Open Mercury on your iPhone."
            case .invalidClip: return "Try a shorter recording."
            case .speech(let message): return message
            }
        }
    }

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
