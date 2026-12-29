#if os(iOS)
import BackgroundTasks
import CryptoKit
import Foundation
import OSLog
import Speech
import UIKit
import WatchConnectivity

@MainActor
final class WatchPhone: NSObject, WCSessionDelegate {
    static let shared = WatchPhone()
    static let refreshID = "com.4minds.mercuryremote.watch-refresh"
    private let log = Logger(subsystem: "com.4minds.mercuryremote", category: "watch")
    private var session: WCSession?
    private var target: VoiceSession?
    private var token = ""
    private var directory = WatchDirectory()
    private var pending = [VoiceSession: WatchQuery]()
    private var nextSample = Date.distantPast
    private var otherRequests = [VoiceSession: [MercurySignal]]()
    private var localAlerts = [String]()
    private var localIDs = [String]()
    private var sending = Set<VoiceSession>()
    private var transcribing = false

    private override init() {
        super.init()
        // Schedule once per app transition, even with multiple windows or no paired Watch.
        NotificationCenter.default.addObserver(self, selector: #selector(enteredBackground(_:)),
            name: UIApplication.didEnterBackgroundNotification, object: nil)
    }

    @objc private func enteredBackground(_ notification: Notification) {
        schedule()
    }

    func start() {
        guard WCSession.isSupported(), session == nil else { return }
        let link = WCSession.default
        session = link
        link.delegate = self
        link.activate()
    }

    private var connected: Bool {
        guard let session, session.activationState == .activated else { return false }
        return session.isPaired && session.isWatchAppInstalled
    }

    // The opaque token binds a tap to the selection shown on the watch, even
    // when the phone is relaunched in the background. Never send host URLs.
    func selected() {
        let current = VoiceRemote.selected
        guard target != current || token.isEmpty else { return }
        target = current
        localAlerts = []
        localIDs = []
        nextSample = .distantPast
        let defaults = UserDefaults.standard
        let key = "mercury.watch.selection"
        let old = defaults.dictionary(forKey: key) as? [String: String]
        if let current, old?["host"] == current.host, old?["id"] == current.id,
           let prior = old?["token"] {
            token = prior
        } else {
            token = UUID().uuidString
            defaults.set(["host": current?.host ?? "", "id": current?.id ?? "", "token": token], forKey: key)
        }
        if connected, session?.applicationContext["token"] as? String != token { publish() }
    }

    func observe(_ inventory: RelayInventory, host: String) {
        guard connected else { return }
        selected()
        let hosts = Set(UserDefaults.standard.stringArray(forKey: RelayClient.hostsKey) ?? [])
        otherRequests = otherRequests.filter { hosts.contains($0.key.host) && $0.key.host != host }
        if hosts.contains(host) {
            for item in inventory.labeled where !item.signals.isEmpty {
                otherRequests[VoiceSession(host: host, id: item.id, name: item.name)] = item.signals
            }
        }
        publish()
    }

    private func publish() {
        guard connected, let session else { return }
        // Keep the Watch payload small. The Watch fetches its page list separately.
        var others = [(MercurySignal, String)]()
        for (item, signals) in otherRequests where item.host != target?.host || item.id != target?.id {
            for signal in signals { others.append((signal, item.label)) }
        }
        others.sort { ($0.0.level, $0.0.id) < ($1.0.level, $1.0.id) }
        let alerts = localAlerts + others.prefix(6).map { "\($0.0.title) · \($0.1) · \($0.0.text)" }
        let ids = localIDs + others.prefix(6).map { $0.0.id }
        let label = target?.label ?? "Select a session on iPhone"
        let old = session.applicationContext
        if old["token"] as? String == token, old["label"] as? String == label,
           old["alerts"] as? [String] == alerts, old["eventIDs"] as? [String] == ids { return }
        do {
            try session.updateApplicationContext(["token": token, "label": label, "alerts": alerts, "eventIDs": ids,
                "available": target != nil, "date": Date().timeIntervalSince1970])
        } catch { log.error("Watch context update failed: \(error.localizedDescription, privacy: .private)") }
    }

    // Piggyback on the foreground snapshot. Occasionally include the other
    // panes too so a token cutoff is visible even in the single-pane layout.
    func sample(host: String, id: String?) -> VoiceSession? {
        guard connected || InterventionNotifications.shared.enabled, Date() >= nextSample else { return nil }
        selected()
        guard let target, target.host == host, target.id == id else { return nil }
        nextSample = Date().addingTimeInterval(5)
        return target
    }

    func observe(_ snapshot: VoiceSnapshot, for item: VoiceSession) {
        guard item == VoiceRemote.selected, item == target else { return }
        let events = snapshot.watchEvents
        localAlerts = events.map(\.text)
        localIDs = events.map { event in
            guard let turn = event.question, let role = event.role else { return event.signalID ?? (token + event.text) }
            // Keep the excerpt on the Watch. Store only its digest for deduplication.
            let digest = SHA256.hash(data: Data(turn.notificationKey(session: item, role: role).utf8))
            let id = "question." + Data(digest).base64EncodedString()
            InterventionNotifications.shared.question(id: id, role: role)
            return id
        }
        publish()
    }

    func schedule() {
        guard (connected || InterventionNotifications.shared.enabled), VoiceRemote.selected != nil else { return }
        let request = BGAppRefreshTaskRequest(identifier: Self.refreshID)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        do { try BGTaskScheduler.shared.submit(request) }
        catch { log.notice("Background refresh unavailable: \(error.localizedDescription, privacy: .private)") }
    }

    func refresh() async {
        guard connected || InterventionNotifications.shared.enabled else { return }
        _ = await VoiceRemote.inventory()
        await refreshSelection()
    }

    func refreshSelection() async {
        guard !Task.isCancelled, connected || InterventionNotifications.shared.enabled else { return }
        selected()
        guard let item = target else { return }
        do {
            _ = try await VoiceRemote.snapshot(item)
        } catch { log.notice("Watch refresh unavailable: \(error.localizedDescription, privacy: .private)") }
    }

    private func destination(_ id: String) -> VoiceSession? {
        // Older Watch builds only know the phone's current selection token.
        if id == token { return target }
        return directory.sessions[id]
    }

    // One immediate, bounded clip per Watch. Never use CarPlay's online
    // preference. This path cannot submit a prompt or start a relay request.
    private func transcribe(_ clip: Data) async throws -> String {
        guard !transcribing else { throw VoiceFailure("Still transcribing. Try again shortly.") }
        guard SFSpeechRecognizer.authorizationStatus() == .authorized else {
            throw VoiceFailure("On iPhone, open Mercury → Help & version → Set up Watch voice.")
        }
        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US")),
              recognizer.supportsOnDeviceRecognition, recognizer.isAvailable else {
            throw VoiceFailure("Check English (US) dictation on iPhone.")
        }
        transcribing = true
        defer { transcribing = false }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".m4a")
        defer { try? FileManager.default.removeItem(at: url) }
        // The paired phone may be locked when the Watch requests dictation.
        try clip.write(to: url, options: .completeFileProtectionUntilFirstUserAuthentication)
        let request = SFSpeechURLRecognitionRequest(url: url)
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = false
        request.taskHint = .dictation
        request.contextualStrings = ["Mercury", "Claude", "Codex", "Symi"]
        let (results, output) = AsyncStream<String>.makeStream()
        let task = recognizer.recognitionTask(with: request) { result, error in
            if let result, result.isFinal {
                output.yield(result.bestTranscription.formattedString)
                output.finish()
            } else if error != nil { output.finish() }
        }
        let deadline = Task {
            try await Task.sleep(nanoseconds: 12_000_000_000)
            output.finish()
        }
        defer { deadline.cancel(); task.cancel() }
        for await result in results {
            let words = result.trimmingCharacters(in: .whitespacesAndNewlines)
            if !words.isEmpty { return words }
        }
        throw VoiceFailure("Couldn’t hear a question. Try again or type instead.")
    }

    private func reply(_ message: [String: Any]) async throws -> [String: Any] {
        if let dictation = try WatchDictation(message) {
            return ["draft": try await transcribe(dictation.clip)]
        }
        selected()
        guard let action = message["action"] as? String else { throw VoiceFailure("Unknown Watch request.") }
        if action == "sessions", message.count == 1 {
            Task { await self.refreshSelection() }
            let list = await VoiceRemote.inventory()
            let pages = directory.pages(for: list.sessions, selected: VoiceRemote.selected)
            return ["pages": pages, "offline": list.unavailable]
        }
        guard let id = message["token"] as? String, let item = destination(id) else {
            throw VoiceFailure("Refresh sessions on your Watch.")
        }
        pending = pending.filter { Date().timeIntervalSince($0.value.started) < 90 }
        if action == "check" {
            guard let query = pending[item], message["query"] as? String == query.id else {
                throw VoiceFailure("Request expired. Check iPhone.")
            }
            let snapshot = try await VoiceRemote.snapshot(item)
            guard pending[item]?.id == query.id, destination(id) == item else { throw VoiceFailure("Session changed.") }
            if let text = try query.response(snapshot) {
                pending[item] = nil
                return ["brief": text]
            }
            return ["query": query.id]
        }
        let question = message["question"] as? String
        guard (action == "status" && message.count == 2) ||
              (action == "ask" && message.count == 3 && question != nil && directory.sessions[id] == item) else {
            throw VoiceFailure("Check the conversation on iPhone.")
        }
        guard pending[item] == nil, sending.insert(item).inserted else {
            throw VoiceFailure("Already requested. Check iPhone.")
        }
        defer { sending.remove(item) }
        let snapshot = try await VoiceRemote.snapshot(item, preparing: true)
        guard destination(id) == item else { throw VoiceFailure("Session changed.") }
        if action == "status", let brief = snapshot.watchStatusFallback {
            return ["brief": brief]
        }
        let query = try WatchQuery(session: item, snapshot: snapshot, question: question)
        try await VoiceRemote.submitWatch(query, snapshot: snapshot)
        pending[item] = query
        return ["query": query.id]
    }

    nonisolated func session(_ session: WCSession, didReceiveMessage message: [String: Any],
                             replyHandler: @escaping ([String: Any]) -> Void) {
        Task { @MainActor in
            do { replyHandler(try await self.reply(message)) }
            catch let error as VoiceFailure { replyHandler(["error": error.localizedDescription]) }
            catch { replyHandler(["error": "Check iPhone connection and conversation."]) }
        }
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState,
                             error: Error?) {
        Task { @MainActor in
            guard state == .activated else { self.log.error("Watch activation failed"); return }
            self.selected()
            if self.connected {
                self.schedule()
                await self.refresh()
            }
        }
    }

    nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
        Task { @MainActor in
            if self.connected { self.schedule(); await self.refresh() }
        }
    }

    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}
    nonisolated func sessionDidDeactivate(_ session: WCSession) { session.activate() }
}
#endif
