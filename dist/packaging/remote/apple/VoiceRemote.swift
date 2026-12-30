#if os(iOS)
import AppIntents
import CarPlay
import Foundation
import UIKit

@MainActor
enum VoiceRemote {
    // Siri doesn't provide the button that invoked it. Use the connected
    // CarPlay scene for Siri and the explicit recipient for grid dictation.
    static var carConnected: Bool {
        UIApplication.shared.connectedScenes.contains { $0 is CPTemplateApplicationScene }
    }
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
            let count = list.sessions.count
            let next = selected.flatMap { CarPage.neighbor(of: $0, in: list.sessions, forward: request.command == .next) }
                ?? list.sessions[0]
            let index = list.sessions.firstIndex(of: next) ?? 0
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
            return .speak(view.playback(.status, session: session))
        }
        if request.command == .tokens { return .speak(view.playback(.tokens, session: session)) }
        if request.command == .attention { return .speak(view.playback(.attention, session: session)) }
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
            return .confirm(try VoiceAction(session: session, pane: pane, command: request.command,
                                            carPlay: target != nil || carConnected))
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

enum MercuryVoiceRole: String, AppEnum {
    case lead, reviewer
    static var typeDisplayRepresentation: TypeDisplayRepresentation = "Mercury role"
    static var caseDisplayRepresentations: [MercuryVoiceRole: DisplayRepresentation] = [
        .lead: "lead", .reviewer: "reviewer"
    ]
}

// Let Siri collect a free-form message without requiring a command prefix.
// Bind the confirmed action to the original session, role and pane.
struct MercuryAskIntent: AppIntent {
    static var title: LocalizedStringResource = "Ask a Mercury agent"
    static var authenticationPolicy: IntentAuthenticationPolicy { .requiresAuthentication }

    @Parameter(title: "Role") var role: MercuryVoiceRole
    @Parameter(title: "Message", requestValueDialog: "What would you like to ask?") var message: String

    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await askAgent(role, message, parameter: $message)
    }
}

private extension AppIntent {
    func askAgent(_ role: MercuryVoiceRole, _ message: String,
                  parameter: IntentParameter<String>) async throws -> some IntentResult & ProvidesDialog {
        guard let session = await VoiceRemote.selected else { throw VoiceFailure("Select a Mercury session first.") }
        let view = try await VoiceRemote.snapshot(session, preparing: true)
        guard await VoiceRemote.selected == session,
              let target = view.recipient(role == .lead ? .lead : .reviewer),
              let pane = view.panes.first(where: { $0.id == target.paneID && $0.role == target.role }) else {
            throw VoiceFailure("Agent unavailable or session changed. Nothing sent.")
        }
        let inCar = await VoiceRemote.carConnected
        let plan = try VoiceAction(session: session, pane: pane, command: target.request(message).command, carPlay: inCar)
        if #available(iOS 18, *) {
            try await requestConfirmation(dialog: "\(plan.confirmation)")
        } else {
            guard try await parameter.requestConfirmation(for: message, dialog: "\(plan.confirmation)") else {
                return .result(dialog: "Cancelled. Nothing sent.")
            }
        }
        let result = try await VoiceRemote.submit(plan, target: target)
        return .result(dialog: "\(result)")
    }
}

// Fixed phrases let Siri invoke the right recipient without resolving an
// AppEnum in the spoken phrase. Keep the existing Ask action for saved shortcuts.
struct MercuryLeadIntent: AppIntent {
    static var title: LocalizedStringResource = "Ask the lead"
    static var authenticationPolicy: IntentAuthenticationPolicy { .requiresAuthentication }
    @Parameter(title: "Message", requestValueDialog: "What should I ask the lead?") var message: String
    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await askAgent(.lead, message, parameter: $message)
    }
}

struct MercuryReviewerIntent: AppIntent {
    static var title: LocalizedStringResource = "Ask the reviewer"
    static var authenticationPolicy: IntentAuthenticationPolicy { .requiresAuthentication }
    @Parameter(title: "Message", requestValueDialog: "What should I ask the reviewer?") var message: String
    func perform() async throws -> some IntentResult & ProvidesDialog {
        try await askAgent(.reviewer, message, parameter: $message)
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
        AppShortcut(intent: MercuryLeadIntent(), phrases: ["\(.applicationName) lead",
                    "Ask the lead in \(.applicationName)", "Talk to the lead in \(.applicationName)"],
                    shortTitle: "Ask the lead", systemImageName: "bubble.left")
        AppShortcut(intent: MercuryReviewerIntent(), phrases: ["\(.applicationName) reviewer",
                    "Ask the reviewer in \(.applicationName)", "Talk to the reviewer in \(.applicationName)"],
                    shortTitle: "Ask the reviewer", systemImageName: "bubble.right")
    }
}
#endif
