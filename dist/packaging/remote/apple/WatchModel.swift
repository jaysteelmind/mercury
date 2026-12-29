import Foundation

// The phone resolves all hosts and panes. The Watch only sees opaque IDs and labels.
// For dozens of sessions, rebuild both indexes in O(n) time and space. A page
// stays bound to the same host and launch across reordering, never to a slot.
struct WatchDirectory {
    private(set) var sessions = [String: VoiceSession]()

    mutating func pages(for items: [VoiceSession], selected: VoiceSession?) -> [[String: String]] {
        var previous = Dictionary(uniqueKeysWithValues: sessions.map { ($0.value, $0.key) })
        sessions.removeAll(keepingCapacity: true)
        var pages = [[String: String]]()
        for item in items {
            let id = previous[item] ?? UUID().uuidString
            guard sessions[id] == nil else { continue }
            previous[item] = id
            sessions[id] = item
            var page = ["id": id, "label": item.label]
            if item == selected { page["selected"] = "yes" }
            pages.append(page)
        }
        return pages
    }
}

extension VoiceSnapshot.Message {
    // Scan one bounded reply in O(bytes) time and space. Skip preceding
    // status lines, keep the question and following choices, and bound the
    // Watch payload by Unicode scalar count even for long tool prompts.
    var watchQuestion: String {
        var body = text[...]
        if id == "claude-current-question" {
            let hint = "Waiting for your answer — switch to Terminal to select or submit.\n\n"
            if body.hasPrefix(hint) { body = body.dropFirst(hint.count) }
        } else {
            for line in body.split(whereSeparator: \.isNewline).reversed() {
                guard let mark = line.range(of: Self.questionMark, options: .regularExpression) else { continue }
                let start = line[..<mark.lowerBound].suffix(180).startIndex
                body = body[start...]
                break
            }
        }
        let question = body.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !question.isEmpty else { return "Open the prompt on iPhone." }
        let excerpt = question.unicodeScalars.prefix(1200)
        return String(excerpt) + (excerpt.endIndex == question.endIndex ? "" : "…")
    }
}

extension VoiceSnapshot {
    var watchLead: Pane? {
        // A preferred tab is a display fallback, not an assignment.
        guard let role = taskAgent ?? lead else { return nil }
        return try? agent(role)
    }

    // Only Status may use a snapshot in place of a new turn. Never pass off
    // a previous reply as the answer to a dictated question.
    var watchStatusFallback: String? {
        guard let pane = watchLead else {
            let state = summary + "\nNo lead assigned."
            if let asking = agents.first(where: { $0.question != nil }), let question = asking.question {
                return state + "\n\(asking.name) asks\n\(question.watchQuestion)"
            }
            guard let speaker = latestSpeaker, let reply = speaker.reply,
                  let brief = WatchQuery.brief(reply.text) else { return state }
            return state + "\nLast reply · \(speaker.name)\n\(brief)"
        }
        if let signal = signals?.first(where: { $0.role == pane.role }) {
            return signal.title + "\n" + signal.text
        }
        if pane.cutoffReason != nil || pane.inputOff == true { return "\(pane.name) paused. Check iPhone." }
        if pane.status != "Running" { return pane.summary }
        if let question = pane.question { return "\(pane.name) asks\n\(question.watchQuestion)" }
        guard pane.voiceOffer == nil else { return nil }
        guard let reply = pane.reply, let brief = WatchQuery.brief(reply.text) else { return pane.summary }
        return "\(pane.name) running.\nLast reply · \(brief)"
    }

    // A selected session has two agents and about 100 recent rows per pane.
    // Scan once in O(rows + reply bytes), storing one event per affected pane.
    // Pair IDs and labels here so mixed cutoffs and questions cannot drift apart.
    struct WatchEvent {
        let text: String
        var signalID: String?
        var question: Message?
        var role: String?
    }

    var watchEvents: [WatchEvent] {
        var events = (signals ?? []).map { WatchEvent(text: "\($0.title) · \($0.text)", signalID: $0.id) }
        let assigned = watchLead != nil
        for pane in agents {
            switch pane.cutoffReason {
            case "total": events.append(WatchEvent(text: "\(pane.name) reached the token limit."))
            case "rate", "raw-rate": events.append(WatchEvent(text: "\(pane.name) reached the token rate limit."))
            case nil where assigned:
                if let turn = pane.question {
                    events.append(WatchEvent(text: "\(pane.name) asks\n\(turn.watchQuestion)", question: turn, role: pane.role))
                }
            default: break
            }
        }
        return events
    }
}

// Dictation carries no session token or command. Reject extra fields so an
// audio message can never be interpreted as an agent submission.
struct WatchDictation {
    let clip: Data

    init?(_ message: [String: Any]) throws {
        guard message["action"] as? String == "transcribe" else { return nil }
        guard message.count == 2, let audio = message["clip"] as? Data,
              !audio.isEmpty, audio.count <= 60 * 1024 else {
            throw VoiceFailure("Try a shorter recording.")
        }
        clip = audio
    }
}

struct WatchQuery {
    let session: VoiceSession
    let paneID: String
    let role: String
    let id = UUID().uuidString
    let started = Date()
    private let question: String?
    var prompt: String {
        if let question {
            return "WATCH \(id.prefix(8)): Be brief. Answer in at most 10 words. No tools or actions. Question: \(question)"
        }
        return "Watch \(id.prefix(8)): Reply with current task status only, at most 10 words. No tools or actions."
    }

    init(session: VoiceSession, snapshot: VoiceSnapshot, question: String? = nil) throws {
        if let question {
            guard question.unicodeScalars.count <= 400,
                  case let .message(text) = try VoiceCommand.parse("message " + question).command,
                  text == question else { throw VoiceFailure("Use one short question, up to 400 characters.") }
        }
        self.question = question
        guard let pane = snapshot.watchLead else { throw VoiceFailure("Choose a lead on iPhone.") }
        guard pane.status == "Running", pane.inputOff != true, pane.cutoffReason == nil else {
            throw VoiceFailure("\(pane.name) is paused or unavailable.")
        }
        guard snapshot.signals?.contains(where: { $0.role == pane.role }) != true else {
            throw VoiceFailure("Check the lead’s request on iPhone.")
        }
        guard pane.question == nil else { throw VoiceFailure("\(pane.name) needs your answer on iPhone.") }
        guard pane.voiceOffer != nil else {
            throw VoiceFailure("\(pane.name) isn’t ready for input. Nothing sent.")
        }
        self.session = session
        paneID = pane.id
        role = pane.role
    }

    // Stop at another turn, even when the previous reply looks like a status.
    func response(_ snapshot: VoiceSnapshot) throws -> String? {
        guard let pane = snapshot.watchLead, pane.id == paneID, pane.role == role else {
            throw VoiceFailure("Lead changed. Check iPhone.")
        }
        guard pane.status == "Running", pane.inputOff != true, pane.cutoffReason == nil else {
            throw VoiceFailure("Lead paused. Check iPhone.")
        }
        guard let rows = pane.messages,
              let sent = rows.lastIndex(where: { $0.direction == "prompt" && $0.text == prompt }),
              let next = rows.dropFirst(sent + 1).first else { return nil }
        guard next.direction == "reply", next.id != "claude-current-question" else {
            throw VoiceFailure("Another message arrived. Check iPhone.")
        }
        if question != nil {
            let answer = next.text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !answer.isEmpty else { return nil }
            return String(answer.prefix(420)) + (answer.count > 420 ? "…" : "")
        }
        return Self.brief(next.text)
    }

    static func brief(_ text: String) -> String? {
        let words = text.split(maxSplits: 10, whereSeparator: \.isWhitespace)
        let brief = words.prefix(10).joined(separator: " ")
        guard !brief.isEmpty else { return nil }
        return String(brief.prefix(90)) + (brief.count > 90 || words.count > 10 ? "…" : "")
    }
}
