#if os(iOS)
import AppIntents
import Foundation

@MainActor
enum VoiceRemote {
    private static let selectionKey = "mercury-remote.voice-session"
    private static var hosts: [String] { UserDefaults.standard.stringArray(forKey: RelayClient.hostsKey) ?? [] }
    static var selected: VoiceSession? {
        guard let item = UserDefaults.standard.dictionary(forKey: selectionKey) as? [String: String],
              let host = item["host"], hosts.contains(host), let id = item["session"], let name = item["name"]
        else { return nil }
        return VoiceSession(host: host, id: id, name: name)
    }

    static func select(_ item: VoiceSession) {
        UserDefaults.standard.set(["host": item.host, "session": item.id, "name": item.name], forKey: selectionKey)
        WatchPhone.shared.selected()
    }

    // Fan out one inventory read per saved host, with stable order even on partial failures.
    // A typical phone has a handful of hosts and sessions. O(hosts + sessions) time and space.
    static func inventory() async -> (sessions: [VoiceSession], unavailable: Int) {
        let addresses = hosts
        let groups = await withTaskGroup(of: (String, [VoiceSession]?).self) { tasks in
            for host in addresses {
                tasks.addTask {
                    do {
                        let data = try await RelayClient.request("sessions", host, [:])
                        let records = try JSONDecoder().decode(RelayInventory.self, from: data)
                        return (host, records.labeled.map {
                            VoiceSession(host: host, id: $0.id, name: $0.name)
                        })
                    } catch { return (host, nil) }
                }
            }
            var groups = [String: [VoiceSession]]()
            for await (host, items) in tasks { groups[host] = items }
            return groups
        }
        return (addresses.flatMap { groups[$0] ?? [] }, addresses.count - groups.count)
    }

    static func snapshot(_ session: VoiceSession, preparing: Bool = false) async throws -> VoiceSnapshot {
        guard hosts.contains(session.host) else { throw VoiceFailure("The host was removed.") }
        let data = try await RelayClient.request("snapshot", session.host,
                                                 ["session": session.id, "reflow": preparing ? "voice" : "visible"])
        return try JSONDecoder().decode(VoiceSnapshot.self, from: data)
    }

    enum Result {
        case speak(String)
        case confirm(VoiceAction)
    }

    static func prepare(_ request: VoiceCommand.Request) async throws -> Result {
        if request.command == .next || request.command == .previous {
            let list = await inventory()
            try Task.checkCancellation()
            guard !list.sessions.isEmpty else { throw VoiceFailure("No sessions reachable. Check Tailscale.") }
            let delta = request.command == .next ? 1 : -1
            let count = list.sessions.count
            let index = selected.flatMap { list.sessions.firstIndex(of: $0) }.map { ($0 + count + delta) % count } ?? 0
            let next = list.sessions[index]
            select(next)
            let warning = list.unavailable > 0 ? " Some hosts are offline." : ""
            return .speak("Session \(index + 1) of \(count). \(next.label)." + warning)
        }
        guard let session = selected else { throw VoiceFailure("Select a Mercury session or say next session.") }
        let writing: Bool
        switch request.command {
        case .message, .option: writing = true
        default: writing = false
        }
        let view = try await snapshot(session, preparing: writing)
        guard selected == session else { throw VoiceFailure("Session changed. Please repeat.") }
        if request.command == .status && request.role == nil {
            return .speak("\(session.label). \(view.summary)")
        }
        let pane = try view.agent(request.role)
        let intro = "\(pane.name) in \(session.label). "
        switch request.command {
        case .status: return .speak("\(session.label). \(pane.summary)")
        case .latest:
            guard let reply = pane.reply else { return .speak(intro + "No reply yet.") }
            return .speak(intro + spoken(reply))
        case .options:
            guard let last = pane.last, last.direction == "reply", last.id != "claude-current-question" else {
                return .speak(intro + "No chat choices. Terminal menus need manual review.")
            }
            let options = VoiceCommand.choices(last.text)
            guard !options.isEmpty else { return .speak(intro + "No numbered chat choices.") }
            return .speak(intro + options.enumerated().map { "\($0.offset + 1). \($0.element)." }.joined(separator: " "))
        default:
            return .confirm(try VoiceAction(session: session, pane: pane, command: request.command))
        }
    }

    static func spoken(_ reply: VoiceSnapshot.Message) -> String {
        if reply.id == "claude-current-question" { return "A terminal question needs manual review." }
        let text = reply.text.replacingOccurrences(of: "**", with: "").replacingOccurrences(of: "`", with: "")
        return String(text.prefix(420)) + (text.count > 420 ? ". More available when parked." : "")
    }

    static func submit(_ plan: VoiceAction) async throws -> String {
        try Task.checkCancellation()
        guard selected == plan.session else { throw VoiceFailure("Session changed. Nothing sent.") }
        let input: [String: String]
        if let message = plan.message, let offer = plan.pane.voiceOffer {
            input = ["voice": offer, "message": message]
        } else if plan.message == nil {
            input = ["action": "freeze"]
        } else { throw VoiceFailure("Voice input unavailable.") }
        do {
            let result = try await RelayClient.request(plan.message == nil ? "cutoff" : "input", plan.session.host,
                ["session": plan.session.id, "pane": plan.pane.id, "input": input])
            guard (try JSONSerialization.jsonObject(with: result) as? [String: Bool])?["ok"] == true else {
                throw VoiceFailure("No acknowledgement. Check the session before retrying.")
            }
        } catch is URLError {
            throw VoiceFailure("Connection interrupted. Check the session before retrying.")
        }
        return plan.message == nil ? "\(plan.pane.name) paused." : "Sent to \(plan.pane.name)."
    }
}

struct MercuryStatusIntent: AppIntent {
    static var title: LocalizedStringResource = "Mercury session status"
    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await voiceResult("status")
    }
}

struct MercuryNextIntent: AppIntent {
    static var title: LocalizedStringResource = "Next Mercury session"
    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await voiceResult("next session")
    }
}

struct MercuryReplyIntent: AppIntent {
    static var title: LocalizedStringResource = "Read last Mercury reply"
    static var authenticationPolicy: IntentAuthenticationPolicy { .requiresAuthentication }
    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await voiceResult("last reply")
    }
}

private func voiceResult(_ command: String) async throws -> some IntentResult & ProvidesDialog {
    guard case let .speak(text) = try await VoiceRemote.prepare(VoiceCommand.parse(command)) else {
        throw VoiceFailure("Use Talk to Mercury Remote for this command.")
    }
    return .result(dialog: "\(text)")
}

struct MercuryTalkIntent: AppIntent {
    static var title: LocalizedStringResource = "Talk to Mercury Remote"
    static var authenticationPolicy: IntentAuthenticationPolicy { .requiresAuthentication }

    @Parameter(title: "Command", requestValueDialog: "Say status, options, option two, or message followed by your question.")
    var command: String

    // The dialog-only overload was introduced in iOS 18. Older devices
    // still require an explicit confirmation before any relay write.
    @available(iOS, introduced: 16.0, deprecated: 18.0)
    private func confirmLegacy(_ dialog: IntentDialog) async throws {
        try await requestConfirmation(result: .result(dialog: dialog))
    }

    func perform() async throws -> some IntentResult & ProvidesDialog {
        switch try await VoiceRemote.prepare(VoiceCommand.parse(command)) {
        case let .speak(text):
            return .result(dialog: "\(text)")
        case let .confirm(plan):
            if #available(iOS 18, *) {
                try await requestConfirmation(dialog: "\(plan.confirmation)")
            } else {
                try await confirmLegacy("\(plan.confirmation)")
            }
            let result = try await VoiceRemote.submit(plan)
            return .result(dialog: "\(result)")
        }
    }
}

struct MercuryShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: MercuryStatusIntent(), phrases: ["Check \(.applicationName) status"],
                    shortTitle: "Session status", systemImageName: "waveform")
        AppShortcut(intent: MercuryNextIntent(), phrases: ["Next session in \(.applicationName)"],
                    shortTitle: "Next session", systemImageName: "arrow.right.circle")
        AppShortcut(intent: MercuryReplyIntent(), phrases: ["Read the last reply in \(.applicationName)"],
                    shortTitle: "Last reply", systemImageName: "text.bubble")
        AppShortcut(intent: MercuryTalkIntent(), phrases: ["Talk to \(.applicationName)"],
                    shortTitle: "Talk to Mercury", systemImageName: "mic")
    }
}
#endif
