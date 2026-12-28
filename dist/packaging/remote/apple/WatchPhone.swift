#if os(iOS)
import BackgroundTasks
import CryptoKit
import Foundation
import OSLog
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
    private var pending: WatchQuery?
    private var nextSample = Date.distantPast
    private var otherRequests = [VoiceSession: [MercurySignal]]()
    private var localAlerts = [String]()
    private var localIDs = [String]()
    private var sending = false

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
        pending = nil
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
        // Keep the Watch payload small. Status always addresses the selected session.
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
            // Neither Watch context nor notification history carries question text.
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

    private func reply(_ message: [String: Any]) async throws -> [String: Any] {
        selected()
        guard let item = target else { throw VoiceFailure("Select a session on iPhone.") }
        guard let action = message["action"] as? String, message["token"] as? String == token else {
            throw VoiceFailure("Session changed. Wait for sync.")
        }
        if action == "check", let query = pending, query.session == item,
           message["query"] as? String == query.id, Date().timeIntervalSince(query.started) < 90 {
            let snapshot = try await VoiceRemote.snapshot(item)
            guard pending?.id == query.id, item == VoiceRemote.selected else { throw VoiceFailure("Session changed.") }
            if let text = try query.response(snapshot) {
                pending = nil
                return ["brief": text]
            }
            return ["query": query.id]
        }
        guard action == "status", message.count == 2 else { throw VoiceFailure("Check the conversation on iPhone.") }
        guard !sending, pending.map({ Date().timeIntervalSince($0.started) >= 90 }) ?? true else {
            throw VoiceFailure("Already requested. Check iPhone.")
        }
        sending = true
        defer { sending = false }
        let snapshot = try await VoiceRemote.snapshot(item, preparing: true)
        guard item == VoiceRemote.selected, message["token"] as? String == token else { throw VoiceFailure("Session changed.") }
        let query = try WatchQuery(session: item, snapshot: snapshot)
        let plan = try VoiceAction(session: item, pane: snapshot.agent(query.role), command: .message(query.prompt))
        pending = query
        _ = try await VoiceRemote.submit(plan)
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
