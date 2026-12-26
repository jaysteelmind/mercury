import Foundation

struct VoiceFailure: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

struct VoiceSession: Hashable {
    let host: String
    let id: String
    let name: String

    var label: String {
        let device = URL(string: host)?.host?.split(separator: ".").first.map(String.init) ?? host
        return "\(name.prefix(48)) on \(device)"
    }
}

struct VoiceSnapshot: Decodable {
    struct Message: Decodable, Equatable {
        let id: String?
        let direction: String
        let text: String
        let at: Double?

        // Native and audit sources can assign different IDs to one reply.
        // Hash this in memory on the phone before sharing or persisting it.
        func notificationKey(session: VoiceSession, role: String) -> String {
            let stamp = at.map { String($0) } ?? id ?? ""
            return [session.host, session.id, role, stamp, text].joined(separator: "\u{0}")
        }
    }
    struct Pane: Decodable {
        let id: String
        let role: String
        let status: String
        let inputOff: Bool?
        let cutoffReason: String?
        let voiceOffer: String?
        let messages: [Message]?

        var name: String { MercurySignal.name(role) }
        var last: Message? { messages?.last }
        var reply: Message? { messages?.last(where: { $0.direction == "reply" }) }
        // Only a reply can request input. Peer traffic neither asks nor answers.
        // Match a question mark before whitespace or the end, allowing Markdown
        // emphasis after it. A URL query string alone is not a question.
        var question: Message? {
            guard let turn = messages?.last(where: { $0.direction != "peer" }),
                  turn.direction == "reply" else { return nil }
            if turn.id == "claude-current-question" { return turn }
            return turn.text.range(of: #"[?？][*_~]*(?:\s|$)"#, options: .regularExpression) == nil ? nil : turn
        }
        var summary: String {
            if inputOff == true || status != "Running" { return "\(name) \(status)." }
            if question != nil { return "\(name) has a question." }
            if let last, last.direction == "reply", !VoiceCommand.choices(last.text).isEmpty {
                return "\(name) listed options."
            }
            return "\(name) running."
        }
    }
    let panes: [Pane]
    let signals: [MercurySignal]?
    let taskAgent: String?
    let preferred: String?
    let lead: String?

    var agents: [Pane] { panes.filter { ["claude-code", "codex", "symi"].contains($0.role) } }
    var summary: String {
        let items = (signals ?? []).map { "\($0.title) needs attention." } + agents.map(\.summary)
        return items.isEmpty ? "No agent panes." : items.joined(separator: " ")
    }
    func agent(_ role: String?) throws -> Pane {
        let target = role ?? taskAgent ?? lead ?? preferred
        let matches = agents.filter { $0.role == target }
        guard matches.count == 1 else { throw VoiceFailure("Choose Claude or Codex by name.") }
        return matches[0]
    }
}

enum VoiceCommand: Equatable {
    static func confirmed(_ words: String) -> Bool {
        words.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!")) == "confirm"
    }

    case status, next, previous, latest, options, pause
    case message(String), option(Int)

    struct Request: Equatable {
        let command: VoiceCommand
        let role: String?
    }

    // Only exact navigation phrases and explicit message prefixes have meaning. Never
    // turn an unrecognized transcription into input. Limit the recognition to one short turn.
    static func parse(_ speech: String) throws -> Request {
        var text = speech.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, text.count <= 520, !text.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains) else {
            throw VoiceFailure("Use one short sentence.")
        }
        var role: String?
        for (prefix, agent) in [("claude ", "claude-code"), ("codex ", "codex"), ("claude, ", "claude-code"),
                                ("codex, ", "codex")] where text.lowercased().hasPrefix(prefix) {
            role = agent
            text = String(text.dropFirst(prefix.count))
            break
        }
        let words = text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .?!"))
        let command: VoiceCommand
        switch words {
        case "status", "session status": command = .status
        case "next", "next session": command = .next
        case "previous", "previous session": command = .previous
        case "last reply", "read last response", "read last reply", "repeat": command = .latest
        case "options", "what are my options", "read options": command = .options
        case "pause", "pause agent", "freeze agent": command = .pause
        default:
            if words.hasPrefix("option ") {
                let value = String(words.dropFirst(7))
                let names = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
                guard let number = Int(value) ?? names.firstIndex(of: value).map({ $0 + 1 }), (1...9).contains(number) else {
                    throw VoiceFailure("Choose an option from one to nine.")
                }
                command = .option(number)
            } else {
                guard let prefix = ["message ", "ask ", "tell "].first(where: words.hasPrefix) else {
                    throw VoiceFailure("Say status, next session, last reply, options, or message followed by your question.")
                }
                let body = String(text.dropFirst(prefix.count)).trimmingCharacters(in: .whitespaces)
                guard let first = body.first, !"/!$".contains(first), body.count <= 500 else {
                    throw VoiceFailure("Use a short chat message without terminal commands.")
                }
                command = .message(body)
            }
        }
        return Request(command: command, role: role)
    }

    // One contiguous list of short, unambiguous numbered choices. Reject compound
    // lists, continuations, code and checkboxes rather than reading a partial choice.
    static func choices(_ text: String) -> [String] {
        var result = [String]()
        var ended = false
        for line in text.components(separatedBy: .newlines) {
            let row = line.trimmingCharacters(in: .whitespaces)
            if row.isEmpty { continue }
            if row.contains("```") { return [] }
            guard let first = row.first, first.isNumber, row.count >= 3,
                  [". ", ") "].contains(String(row.dropFirst().prefix(2))) else {
                if !result.isEmpty {
                    if line.first?.isWhitespace == true { return [] }
                    ended = true
                }
                continue
            }
            let label = String(row.dropFirst(3)).trimmingCharacters(in: .whitespaces)
            guard !ended, result.count < 9, String(first) == String(result.count + 1),
                  !label.isEmpty, label.count <= 100, !label.hasPrefix("[") else { return [] }
            result.append(label)
        }
        return result.count >= 2 ? result : []
    }
}

struct VoiceAction {
    let session: VoiceSession
    let pane: VoiceSnapshot.Pane
    let message: String?
    let confirmation: String

    init(session: VoiceSession, pane: VoiceSnapshot.Pane, command: VoiceCommand) throws {
        self.session = session
        self.pane = pane
        let target = "\(pane.name) in \(session.label)"
        guard pane.status == "Running", pane.inputOff != true else { throw VoiceFailure(pane.summary) }
        switch command {
        case .pause:
            message = nil
            confirmation = "Pause \(target)?"
            return
        case let .option(number):
            guard let last = pane.last, last.direction == "reply", last.id != "claude-current-question" else {
                throw VoiceFailure("No current chat choices. Terminal menus need manual review.")
            }
            let choices = VoiceCommand.choices(last.text)
            guard number >= 1, number <= choices.count else { throw VoiceFailure("That choice is unavailable.") }
            message = "Option \(number)"
            confirmation = "Tell \(target) option \(number), \(choices[number - 1])?"
        case let .message(body):
            message = body
            confirmation = "Send to \(target)? \(body)"
        default:
            throw VoiceFailure("This command does not send a message.")
        }
        guard pane.voiceOffer != nil else {
            throw VoiceFailure("No safe chat input. Check the agent prompt and relay version when parked.")
        }
    }
}
