import Foundation

// Only the phone resolves hosts, reads transcripts and prepares input. A watch
// can request one fixed status question, never supply a prompt or pane ID.
extension VoiceSnapshot {
    var watchLead: Pane? {
        // A preferred tab is a display fallback, not an assignment.
        guard let role = taskAgent ?? lead else { return nil }
        return try? agent(role)
    }

    var watchAlerts: [String] {
        var events = agents.compactMap { pane -> String? in
            switch pane.cutoffReason {
            case "total": return "\(pane.name) reached the token limit."
            case "rate", "raw-rate": return "\(pane.name) reached the token rate limit."
            default: return nil
            }
        }
        if let pane = watchLead, pane.needsAnswer, signals?.contains(where: { $0.role == pane.role }) != true {
            events.append("\(pane.name) has a question.")
        }
        return (signals ?? []).map { "\($0.title) · \($0.text)" } + events
    }
}

extension VoiceSnapshot.Pane {
    var needsAnswer: Bool {
        guard let last, last.direction == "reply" else { return false }
        if last.id == "claude-current-question" { return true }
        return last.text.trimmingCharacters(in: .whitespacesAndNewlines).hasSuffix("?")
    }
}

struct WatchQuery {
    let session: VoiceSession
    let paneID: String
    let role: String
    let id = UUID().uuidString
    let started = Date()
    var prompt: String {
        "Watch \(id.prefix(8)): Reply with current task status only, at most 10 words. No tools or actions."
    }

    init(session: VoiceSession, snapshot: VoiceSnapshot) throws {
        guard let pane = snapshot.watchLead else { throw VoiceFailure("Choose a lead on iPhone.") }
        guard pane.status == "Running", pane.inputOff != true, pane.cutoffReason == nil else {
            throw VoiceFailure("\(pane.name) is paused or unavailable.")
        }
        guard snapshot.signals?.contains(where: { $0.role == pane.role }) != true else {
            throw VoiceFailure("Check the lead’s request on iPhone.")
        }
        guard !pane.needsAnswer else { throw VoiceFailure("\(pane.name) needs your answer on iPhone.") }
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
        let words = next.text.split(whereSeparator: \.isWhitespace)
        let brief = words.prefix(10).joined(separator: " ")
        guard !brief.isEmpty else { return nil }
        return String(brief.prefix(90)) + (brief.count > 90 || words.count > 10 ? "…" : "")
    }
}
