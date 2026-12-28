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
    static func inventory() async -> (sessions: [VoiceSession], unavailable: Int, signals: [VoiceSession: [MercurySignal]]) {
        let addresses = hosts
        let groups = await withTaskGroup(of: (String, RelayInventory?).self) { tasks in
            for host in addresses {
                tasks.addTask {
                    do {
                        let data = try await RelayClient.request("sessions", host, [:])
                        let records = try JSONDecoder().decode(RelayInventory.self, from: data)
                        return (host, records)
                    } catch { return (host, nil) }
                }
            }
            var groups = [String: RelayInventory]()
            for await (host, items) in tasks { groups[host] = items }
            return groups
        }
        let saved = Set(hosts)
        var sessions = [VoiceSession]()
        var signals = [VoiceSession: [MercurySignal]]()
        for host in addresses {
            guard let inventory = groups[host], saved.contains(host) else { continue }
            WatchPhone.shared.observe(inventory, host: host)
            InterventionNotifications.shared.observe(inventory)
            for item in inventory.labeled {
                let session = VoiceSession(host: host, id: item.id, name: item.name)
                sessions.append(session)
                if !item.signals.isEmpty { signals[session] = item.signals }
            }
        }
        return (sessions, addresses.count - groups.count, signals)
    }

    static func snapshot(_ session: VoiceSession, preparing: Bool = false) async throws -> VoiceSnapshot {
        guard hosts.contains(session.host) else { throw VoiceFailure("The host was removed.") }
        let data = try await RelayClient.request("snapshot", session.host,
                                                 ["session": session.id, "reflow": preparing ? "voice" : "visible"])
        try Task.checkCancellation()
        let view = try JSONDecoder().decode(VoiceSnapshot.self, from: data)
        WatchPhone.shared.observe(view, for: session)
        return view
    }

    enum Result {
        case speak(String)
        case confirm(VoiceAction)
    }

    static func play(_ command: CarPlayback, session: VoiceSession) async throws -> Result {
        let view = try await snapshot(session)
        guard selected == session else { throw VoiceFailure("Session changed. Please repeat.") }
        return .speak(view.playback(command, session: session))
    }

    static func prepare(_ request: VoiceCommand.Request, target: CarRecipient? = nil) async throws -> Result {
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
        if let target, target.role != request.role || view.recipient(target.position) != target {
            throw VoiceFailure("Agent assignment changed. Nothing sent.")
        }
        if request.command == .status && request.role == nil {
            return .speak("\(session.label). \(view.summary)")
        }
        let pane = try view.agent(request.role)
        let intro = "\(pane.name) in \(session.label). "
        switch request.command {
        case .status: return .speak("\(session.label). \(pane.summary)")
        case .latest:
            guard let reply = pane.reply else { return .speak(intro + "No reply yet.") }
            return .speak(intro + reply.spoken)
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

    static func submit(_ plan: VoiceAction, target: CarRecipient? = nil) async throws -> String {
        if let target {
            let view = try await snapshot(plan.session)
            guard view.recipient(target.position) == target, plan.pane.id == target.paneID else {
                throw VoiceFailure("Agent assignment changed. Nothing sent.")
            }
        }
        try Task.checkCancellation()
        guard selected == plan.session else { throw VoiceFailure("Session changed. Nothing sent.") }
        return try await send(plan)
    }

    // Watch pages have their own selection. Only accept a validated question for
    // the same live lead, never a generic command or a phone selection change.
    static func submitWatch(_ query: WatchQuery, snapshot: VoiceSnapshot) async throws {
        try Task.checkCancellation()
        guard hosts.contains(query.session.host), let pane = snapshot.watchLead,
              pane.id == query.paneID, pane.role == query.role else {
            throw VoiceFailure("Session changed. Nothing sent.")
        }
        let plan = try VoiceAction(session: query.session, pane: pane, command: .message(query.prompt))
        _ = try await send(plan)
    }

    private static func send(_ plan: VoiceAction) async throws -> String {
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

    func perform() async throws -> some IntentResult & ProvidesDialog {
        switch try await VoiceRemote.prepare(VoiceCommand.parse(command)) {
        case let .speak(text):
            return .result(dialog: "\(text)")
        case let .confirm(plan):
            if #available(iOS 18, *) {
                try await requestConfirmation(dialog: "\(plan.confirmation)")
            } else {
                // Before iOS 18, confirm the command parameter with the same
                // session and action details. Declining must never send input.
                guard try await $command.requestConfirmation(for: command, dialog: "\(plan.confirmation)") else {
                    return .result(dialog: "Cancelled. Nothing sent.")
                }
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
