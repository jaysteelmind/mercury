import Foundation

@main
enum WatchTests {
    static func main() throws {
        let session = VoiceSession(host: "https://example.org", id: "$2", name: "Sample")
        let otherHost = VoiceSession(host: "https://other.org", id: "$2", name: "Sample")
        let sameHost = VoiceSession(host: session.host, id: "$3", name: "Second")
        var directory = WatchDirectory()
        let pages = directory.pages(for: [session, sameHost, otherHost, session], selected: otherHost)
        let ids = pages.compactMap { $0["id"] }
        precondition(pages.count == 3 && Set(ids).count == 3)
        precondition(pages.map { $0["label"] } == ["Sample on example", "Second on example", "Sample on other"])
        precondition(pages[2]["selected"] == "yes" && pages[0]["selected"] == nil)
        let reordered = directory.pages(for: [otherHost, session], selected: nil)
        precondition(reordered.compactMap { $0["id"] } == [ids[2], ids[0]])
        precondition(directory.sessions[ids[1]] == nil && directory.sessions[ids[0]] == session)
        precondition(directory.sessions[ids[2]] == otherHost && directory.sessions[session.host] == nil)
        let empty = directory.pages(for: [], selected: nil)
        precondition(empty.isEmpty && directory.sessions.isEmpty)
        func snapshot(_ rows: [[String: String]] = [], cutoff: String = "", lead: String = "claude-code",
                      ready: Bool = true) throws -> VoiceSnapshot {
            var first: [String: Any] = ["id": "%1", "role": "claude-code", "status": "Running", "messages": rows]
            if ready { first["voiceOffer"] = "single-use" }
            if !cutoff.isEmpty { first["cutoffReason"] = cutoff }
            let other = ["id": "%2", "role": "codex", "status": "Running"]
            var fields: [String: Any] = ["panes": [first, other], "preferred": "claude-code"]
            if !lead.isEmpty { fields["lead"] = lead }
            let data = try JSONSerialization.data(withJSONObject: fields)
            return try JSONDecoder().decode(VoiceSnapshot.self, from: data)
        }

        let event = #"{"id":"a","level":"ALARM","role":"codex","text":"Confirm recovery."}"#
        let urgent = try JSONDecoder().decode(VoiceSnapshot.self,
            from: Data("{\"panes\":[],\"signals\":[\(event)]}".utf8))
        precondition(urgent.watchEvents.first?.signalID == "a")
        precondition(urgent.watchEvents.map(\.text) == ["ALARM · Codex · Confirm recovery."])
        precondition(urgent.summary.contains("ALARM") && !urgent.summary.contains("recovery"))
        let otherQuestion = #"{"id":"%2","role":"codex","status":"Running","messages":[{"direction":"reply","text":"Ready?"}]}"#
        let mixed = try JSONDecoder().decode(VoiceSnapshot.self,
            from: Data("{\"lead\":\"codex\",\"panes\":[\(otherQuestion)],\"signals\":[\(event)]}".utf8))
        precondition(mixed.watchEvents.map(\.text) == ["ALARM · Codex · Confirm recovery.", "Codex has a question."])
        precondition(mixed.watchEvents.last?.question?.text == "Ready?")
        let old = ["direction": "reply", "text": "Previous answer"]
        let question = ["direction": "reply", "text": "Continue?"]
        let chooser = ["direction": "reply", "id": "claude-current-question", "text": "Choose"]
        for reason in ["rate", "raw-rate", "total", "manual"] {
            let view = try snapshot([question], cutoff: reason, lead: "codex")
            precondition(view.watchEvents.count == (reason == "manual" ? 0 : 1))
            precondition((try? WatchQuery(session: session, snapshot: snapshot(cutoff: reason))) == nil)
        }
        for row in [question, chooser] {
            let view = try snapshot([row])
            precondition(view.watchEvents.map(\.text) == ["Claude has a question."])
            precondition((try? WatchQuery(session: session, snapshot: view)) == nil)
        }
        precondition((try? WatchQuery(session: session, snapshot: snapshot(ready: false))) == nil)
        precondition((try? WatchQuery(session: session, snapshot: snapshot(lead: ""))) == nil)
        let peer = ["direction": "peer", "text": "Agent handoff"]
        let review = try snapshot([["direction": "reply", "text": "**Should I continue?** I recommend yes."], peer], lead: "codex")
        precondition(review.watchEvents.map(\.text) == ["Claude has a question."])
        precondition(review.watchEvents.first?.role == "claude-code")
        precondition(review.watchEvents.first?.question?.text.contains("continue?") == true)
        precondition(review.summary.contains("Claude has a question."))
        let answered = try snapshot([question, ["direction": "prompt", "text": "Yes?"]])
        let link = try snapshot([["direction": "reply", "text": "Review https://example.org/?id=5"]])
        precondition(answered.watchEvents.isEmpty && link.watchEvents.isEmpty)
        func key(_ id: String, _ at: Double, _ role: String = "claude-code") -> String {
            let turn = VoiceSnapshot.Message(id: id, direction: "reply", text: "Again?", at: at)
            return turn.notificationKey(session: session, role: role)
        }
        precondition(key("native", 101) == key("audit", 101))
        precondition(key("native", 101) != key("native", 102))
        precondition(key("native", 101) != key("native", 101, "codex"))
        let noAssignment = try snapshot([question], lead: "")
        precondition(noAssignment.watchEvents.isEmpty)
        let query = try WatchQuery(session: session, snapshot: snapshot([old]))
        let spoken = try WatchQuery(session: otherHost, snapshot: snapshot(), question: "What changed?")
        precondition(spoken.prompt.hasPrefix("WATCH ") && spoken.prompt.contains("at most 10 words"))
        precondition(spoken.prompt.hasSuffix("Question: What changed?") && spoken.session == otherHost)
        precondition(query.prompt.contains("current task status only, at most 10 words"))
        let full = String(repeating: "word ", count: 16) + "end"
        let spokenRows = [["direction": "prompt", "text": spoken.prompt], ["direction": "reply", "text": full]]
        let answer = try spoken.response(snapshot(spokenRows))
        let unrelated = try query.response(snapshot(spokenRows))
        precondition(answer == full && unrelated == nil)
        let limit = try WatchQuery(session: session, snapshot: snapshot(), question: String(repeating: "a", count: 400))
        precondition(limit.prompt.unicodeScalars.count <= 500)
        for invalid in ["", " ", " /model", "/model", "!run", "$run", "a\nb", String(repeating: "a", count: 401)] {
            precondition((try? WatchQuery(session: session, snapshot: snapshot(), question: invalid)) == nil)
        }
        precondition((try? WatchQuery(session: session, snapshot: snapshot([chooser]), question: "Hello?")) == nil)
        precondition((try? WatchQuery(session: session, snapshot: snapshot(cutoff: "rate"), question: "Hello?")) == nil)
        let sent = ["direction": "prompt", "text": query.prompt]
        let long = ["direction": "reply", "text": "a b c d e f g h i j k l"]
        let missing = try query.response(snapshot([old, long]))
        let waiting = try query.response(snapshot([old, sent]))
        let brief = try query.response(snapshot([old, sent, long]))
        precondition(missing == nil && waiting == nil && brief == "a b c d e f g h i j…")
        for view in try [snapshot([sent, chooser]), snapshot([sent, sent.merging(["text": "other"]) { _, b in b }, old]),
                         snapshot([sent, old], lead: "codex"), snapshot([sent, old], cutoff: "total")] {
            do {
                _ = try query.response(view)
                preconditionFailure("Accepted unrelated reply")
            } catch is VoiceFailure {}
        }
    }
}
