import Foundation

@main
enum WatchTests {
    static func main() throws {
        let session = VoiceSession(host: "https://example.org", id: "$2", name: "Sample")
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
        precondition(urgent.watchAlerts == ["ALARM · Codex · Confirm recovery."])
        precondition(urgent.summary.contains("ALARM") && !urgent.summary.contains("recovery"))
        let old = ["direction": "reply", "text": "Previous answer"]
        let question = ["direction": "reply", "text": "Continue?"]
        let chooser = ["direction": "reply", "id": "claude-current-question", "text": "Choose"]
        for reason in ["rate", "raw-rate", "total", "manual"] {
            let view = try snapshot([question], cutoff: reason, lead: "codex")
            precondition(view.watchAlerts.count == (reason == "manual" ? 0 : 1))
            precondition((try? WatchQuery(session: session, snapshot: snapshot(cutoff: reason))) == nil)
        }
        for row in [question, chooser] {
            let view = try snapshot([row])
            precondition(view.watchAlerts == ["Claude has a question."])
            precondition((try? WatchQuery(session: session, snapshot: view)) == nil)
        }
        precondition((try? WatchQuery(session: session, snapshot: snapshot(ready: false))) == nil)
        precondition((try? WatchQuery(session: session, snapshot: snapshot(lead: ""))) == nil)
        let noAssignment = try snapshot([question], lead: "")
        precondition(noAssignment.watchAlerts.isEmpty)
        let query = try WatchQuery(session: session, snapshot: snapshot([old]))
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
