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
        static let questionMark = #"[?？][*_~]*(?:\s|$)"#

        // Native and audit sources can assign different IDs to one reply.
        // Hash this in memory on the phone before sharing or persisting it.
        func notificationKey(session: VoiceSession, role: String) -> String {
            let stamp = at.map { String($0) } ?? id ?? ""
            return [session.host, session.id, role, stamp, text].joined(separator: "\u{0}")
        }
    }
    struct Team: Decodable {
        let reviewer: String?
        let workMode: String?
    }
    struct Meters: Decodable {
        struct Reading: Decodable {
            let value: Double?
            let max: Double?
            let level: String?

            var percent: Int? {
                guard let value, value >= 0, let max, max > 0 else { return nil }
                return Int((min(value / max, 1) * 100).rounded())
            }
        }
        let total: Reading?
        let rate: Reading?
    }
    struct Pane: Decodable {
        let id: String
        let role: String
        let status: String
        let inputOff: Bool?
        let cutoffReason: String?
        let voiceOffer: String?
        let messages: [Message]?
        var usageMeters: Meters?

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
            return turn.text.range(of: Message.questionMark, options: .regularExpression) == nil ? nil : turn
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
    let team: Team?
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

// Applies to both CarPlay turns. Watch dictation has a separate local-only path.
struct CarSpeechMode {
    let allowOnline: Bool

    func validate(supportsLocal: Bool) throws {
        guard allowOnline || supportsLocal else {
            throw VoiceFailure("Enable Apple online speech in Mercury Help or download English US dictation when parked.")
        }
    }

    func vocabulary(for turn: CarSpeechTurn, session: VoiceSession?) -> [String] {
        // Never supply session names or host hints to a network-capable request.
        turn.vocabulary(for: allowOnline ? nil : session)
    }
}

enum CarSpeechTurn {
    case dictation, confirmation

    var pause: TimeInterval {
        switch self {
        case .dictation: return 3.5
        case .confirmation: return 1.6
        }
    }

    func vocabulary(for session: VoiceSession?) -> [String] {
        // Don't bias a confirmation toward any answer.
        guard self != .confirmation else { return [] }
        var words = ["Mercury Remote", "Claude", "Claude Code", "Codex", "Symi", "Tailscale", "GitHub"]
        if let session {
            if !session.name.isEmpty { words.append(String(session.name.prefix(48))) }
            if let device = URL(string: session.host)?.host?.split(separator: ".").first {
                words.append(String(device))
            }
        }
        return words
    }
}

// Never restart once the user has been invited to speak. A new capture
// before the first buffer is safe because no words have been accepted.
struct CarMicStartup {
    enum Decision { case wait, start, restart, unavailable, interrupted }
    let began: TimeInterval
    private var attempted: TimeInterval?
    private var retried = false

    init(at now: TimeInterval) { began = now }

    mutating func step(at now: TimeInterval, routed: Bool, running: Bool, lastBuffer: TimeInterval?) -> Decision {
        if let lastBuffer {
            return routed && running && now - lastBuffer < 2 ? .wait : .interrupted
        }
        if now - began >= 5 { return .unavailable }
        guard routed else { return .wait }
        if let attempted {
            guard !retried, !running || now - attempted >= 2 else { return .wait }
            retried = true
            self.attempted = now
            return .restart
        }
        attempted = now
        return .start
    }
}

// One turn (45 seconds or less). O(1) time and space per audio level or tick.
// A recognizer may withhold all words until endAudio. Use energy for timing
// only. Flush once at silence or the limit, then wait for a final transcript.
struct CarSpeechPause {
    let turn: CarSpeechTurn
    private var lastWords: TimeInterval?
    private var lastVoice: TimeInterval?
    private var background: Float = 0.001
    private(set) var buffers = 0
    private(set) var peak: Float = 0
    private(set) var lastBuffer: TimeInterval?
    private var receivedAudio: Bool { buffers > 0 }
    private var finalizing: TimeInterval?
    private let started: TimeInterval

    init(_ turn: CarSpeechTurn, at start: TimeInterval = 0) {
        self.turn = turn
        started = start
    }

    // Only complete, successful transcripts may reach the command parser.
    mutating func transcript(_ text: String, final: Bool, at time: TimeInterval) throws -> String? {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if final {
            guard !words.isEmpty else { throw VoiceFailure(failure) }
            return words
        }
        if !words.isEmpty { lastWords = time }
        return nil
    }

    mutating func sample(rms: Float, at time: TimeInterval) {
        guard rms.isFinite, rms >= 0 else { return }
        buffers += 1
        lastBuffer = time
        peak = max(peak, rms)
        if rms > max(0.002, background * 2.5) { lastVoice = time }
        // Track steady road noise more slowly on rising levels than on falling ones.
        background += (rms - background) * (rms > background ? 0.025 : 0.25)
    }

    func isQuiet(at time: TimeInterval) -> Bool {
        guard let lastWords else {
            guard let lastVoice else { return false }
            // Allow extra time for a delayed first transcript or a route startup click.
            return time - lastVoice >= turn.pause && time - started >= 6
        }
        return time - max(lastWords, lastVoice ?? lastWords) >= turn.pause
    }

    enum Step { case listen, finishAudio, timeout }

    mutating func step(at now: TimeInterval) -> Step {
        if let finalizing { return now - finalizing >= 6 ? .timeout : .listen }
        if lastWords == nil && now - started >= 6 {
            // A route can deliver continuous digital silence. A single empty
            // buffer or low-level speech is insufficient evidence of that.
            if !receivedAudio || (peak == 0 && (lastBuffer ?? started) - started >= 5) { return .timeout }
        }
        guard isQuiet(at: now) || now - started >= (turn == .confirmation ? 15 : 45) else { return .listen }
        finalizing = now
        return .finishAudio
    }

    var failure: String {
        if lastWords != nil { return "Speech recognition didn’t finish. Nothing sent." }
        if !receivedAudio { return "No microphone audio reached Mercury. Nothing sent." }
        if lastVoice == nil { return "The microphone was quiet. Nothing sent." }
        return "Audio received, but no words recognized. Nothing sent."
    }
}

enum VoiceCommand: Equatable {
    static func wantsRetry(_ words: String) -> Bool {
        ["try again", "retry", "start over"].contains(
            words.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!")))
    }

    static func confirmed(_ words: String) -> Bool {
        words.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!")) == "confirm"
    }

    case status, next, previous, latest, options, pause, tokens, attention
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
        for (prefix, agent) in [("claude code ", "claude-code"), ("claude code, ", "claude-code"),
                                ("claude ", "claude-code"), ("codex ", "codex"), ("claude, ", "claude-code"),
                                ("codex, ", "codex")] where text.lowercased().hasPrefix(prefix) {
            role = agent
            text = String(text.dropFirst(prefix.count))
            break
        }
        let words = text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .?!"))
        let command: VoiceCommand
        switch words {
        case "status", "session status", "what's the status", "what’s the status", "what is the status",
             "check status", "check the status": command = .status
        case "next", "next session": command = .next
        case "previous", "previous session": command = .previous
        case "last reply", "read last response", "read last reply", "read the last reply",
             "read me the last reply", "repeat": command = .latest
        case "options", "what are my options", "read options": command = .options
        case "tokens", "token usage": command = .tokens
        case "question", "read the question", "alerts": command = .attention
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
    static let carPrefix = "CARPLAY. Reply in one or two short plain-text sentences for spoken playback. No Markdown, code or links. "
    let session: VoiceSession
    let pane: VoiceSnapshot.Pane
    let message: String?
    let confirmation: String

    func newReply(in current: VoiceSnapshot.Pane) -> VoiceSnapshot.Message? {
        guard current.id == pane.id, current.role == pane.role, let reply = current.reply else { return nil }
        // Native history can replace an audit row with the same text and a new ID.
        if let prior = pane.reply {
            if let before = prior.at, let after = reply.at, after < before { return nil }
            if reply.text == prior.text && reply.at == prior.at { return nil }
        }
        return reply
    }

    init(session: VoiceSession, pane: VoiceSnapshot.Pane, command: VoiceCommand, carPlay: Bool = false) throws {
        self.session = session
        self.pane = pane
        let target = "\(pane.name) in \(session.label)"
        guard pane.status == "Running", pane.inputOff != true else { throw VoiceFailure(pane.summary) }
        let content: String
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
            content = "Option \(number)"
            confirmation = "Tell \(target) option \(number), \(choices[number - 1])?"
        case let .message(body):
            content = body
            confirmation = "Send to \(target)? \(body)"
        default:
            throw VoiceFailure("This command does not send a message.")
        }
        guard pane.voiceOffer != nil else {
            throw VoiceFailure("No safe chat input. Check the agent prompt and relay version when parked.")
        }
        // Preserve the original readback and the relay's single-line message
        // checks. A prefix must never turn a rejected command into valid input.
        if carPlay {
            guard let first = content.trimmingCharacters(in: .whitespaces).first, !"/!$".contains(first),
                  !content.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains),
                  Self.carPrefix.unicodeScalars.count + content.unicodeScalars.count <= 500 else {
                throw VoiceFailure("Use a shorter spoken question without terminal commands.")
            }
            message = Self.carPrefix + content
        } else { message = content }
    }
}

// CarPlay reads one selected snapshot per refresh, independent of host count.
// A page scans two agents, their four meters and up to 104 recent rows each.
// O(rows + reply bytes) time. Page navigation preserves host and launch ID.
struct CarPage: Equatable {
    struct Tile: Equatable {
        let title: String
        let art: String
        var percent: Int? = nil
    }

    let session: VoiceSession
    let title: String
    let lead: CarRecipient?
    let reviewer: CarRecipient?
    let agents: [Tile]
    let tokens: Tile
    let attention: Tile

    static func neighbor(of current: VoiceSession, in sessions: [VoiceSession], forward: Bool) -> VoiceSession? {
        guard let i = sessions.firstIndex(of: current) else { return nil }
        return sessions[(i + (forward ? 1 : sessions.count - 1)) % sessions.count]
    }

    static func position(_ index: Int, count: Int) -> String {
        guard (0..<count).contains(index) else { return "" }
        if count > 6 { return "\(index + 1)/\(count)" }
        return (0..<count).map { $0 == index ? "●" : "○" }.joined(separator: " ")
    }

    init(session: VoiceSession, sessions: [VoiceSession], snapshot: VoiceSnapshot?, signal: MercurySignal?) {
        self.session = session
        let dots = Self.position(sessions.firstIndex(of: session) ?? -1, count: sessions.count)
        title = "\(session.label)   \(dots)"
        lead = snapshot?.recipient(.lead)
        reviewer = snapshot?.recipient(.reviewer)
        let panes = snapshot?.agents ?? []
        let active = snapshot?.taskAgent ?? snapshot?.lead
        let ordered = panes.filter { $0.role == active } + panes.filter { $0.role != active }
        var gauges = ordered.prefix(2).map { pane in
            let art: String
            switch pane.status {
            case "Running": art = pane.role == "codex" ? "Code" : "Running"
            case "Frozen": art = "Frozen"
            case "Input locked": art = "Alarm"
            default: art = "Idle"
            }
            return Tile(title: "\(pane.name) \(pane.status.lowercased())", art: art)
        }
        if gauges.isEmpty { gauges.append(Tile(title: "Lead offline", art: "Idle")) }
        if gauges.count == 1 { gauges.append(Tile(title: "No reviewer", art: "Idle")) }
        agents = gauges
        let readings = panes.flatMap { [$0.usageMeters?.total, $0.usageMeters?.rate].compactMap { $0 } }
        if let high = readings.compactMap(\.percent).max() {
            let levels = Set(readings.compactMap(\.level))
            tokens = Tile(title: "Tokens \(high)%", art: levels.contains("red") ? "Hot" :
                          levels.contains("yellow") ? "Warn" : "Tokens", percent: high)
        } else {
            tokens = Tile(title: "Tokens —", art: "Idle")
        }
        if let signal {
            attention = Tile(title: signal.level, art: signal.level == "ALARM" ? "Alarm" : "Alert")
        } else if panes.contains(where: { $0.question != nil }) {
            attention = Tile(title: "Question", art: "Question")
        } else if snapshot == nil {
            attention = Tile(title: "Offline", art: "Idle")
        } else {
            attention = Tile(title: "All clear", art: "Clear")
        }
    }
}

struct CarRecipient: Equatable {
    enum Position { case lead, reviewer }
    let position: Position
    let role: String
    let paneID: String

    // A dedicated Talk button selects dictation. Reuse the existing message
    // validation and spoken confirmation. Never infer a different recipient.
    func request(_ words: String) throws -> VoiceCommand.Request {
        let body = words.trimmingCharacters(in: .whitespacesAndNewlines)
        guard body.lowercased().trimmingCharacters(in: .punctuationCharacters) != "cancel" else {
            throw VoiceFailure("Cancelled.")
        }
        let command = try VoiceCommand.parse("message " + body).command
        guard case .message = command else { throw VoiceFailure("No message heard.") }
        return .init(command: command, role: role)
    }
}

extension VoiceSnapshot {
    func recipient(_ position: CarRecipient.Position) -> CarRecipient? {
        let active = taskAgent ?? lead
        let role = position == .lead ? active : team?.reviewer
        guard let role, let pane = try? agent(role), pane.status == "Running", pane.inputOff != true,
              position == .lead || (team?.workMode == "dual" && role != active) else { return nil }
        return CarRecipient(position: position, role: role, paneID: pane.id)
    }

    var tokenSummary: String {
        agents.map { pane in
            let total = pane.usageMeters?.total?.percent.map { "total \($0) percent" }
            let rate = pane.usageMeters?.rate?.percent.map { "rate \($0) percent" }
            let readings = [total, rate].compactMap { $0 }
            return pane.name + (readings.isEmpty ? " tokens unavailable." : ", " + readings.joined(separator: ", ") + " of cutoff.")
        }.joined(separator: " ")
    }

    var latestSpeaker: Pane? {
        agents.filter { $0.reply != nil }.max { ($0.reply?.at ?? 0) < ($1.reply?.at ?? 0) }
    }
}

enum CarPlayback { case latest, status, tokens, attention }

extension VoiceSnapshot.Message {
    var spoken: String {
        if id == "claude-current-question" { return "A terminal question needs manual review." }
        let body = text.replacingOccurrences(of: "**", with: "").replacingOccurrences(of: "`", with: "")
        return String(body.prefix(420)) + (body.count > 420 ? ". More available when parked." : "")
    }
}

extension VoiceSnapshot {
    func playback(_ command: CarPlayback, session: VoiceSession) -> String {
        let intro = session.label + ". "
        switch command {
        case .latest:
            guard let pane = latestSpeaker, let reply = pane.reply else { return intro + "No reply yet." }
            return intro + pane.name + ". " + reply.spoken
        case .status: return intro + summary
        case .tokens: return intro + (agents.isEmpty ? "Tokens unavailable." : tokenSummary)
        case .attention:
            if let signal = signals?.first { return intro + signal.title + ". Check Mercury when parked." }
            if let pane = agents.first(where: { $0.question != nil }), let turn = pane.question {
                return intro + pane.name + ". " + turn.spoken
            }
            return intro + "No pending questions or alerts."
        }
    }
}
