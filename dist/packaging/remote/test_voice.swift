import Foundation

@main
enum VoiceTests {
    static func main() throws {
        let parse = VoiceCommand.parse
        let request = try parse("Codex message What changed?")
        let punctuated = try parse("Codex, message What changed?")
        precondition(request == punctuated)
        precondition(request == .init(command: .message("What changed?"), role: "codex"))
        let commands: [(String, VoiceCommand)] = [
            ("status", .status), ("Next Session", .next), ("previous", .previous), ("Pause agent", .pause),
            ("read last response", .latest), ("option two", .option(2)), ("Options?", .options)
        ]
        for (text, expected) in commands {
            let result = try parse(text)
            precondition(result.command == expected)
        }
        for text in ["", "delete all", "option 0", "option 10", "option twelve", "message /quit",
                     "message !sh", "message hello\nexit", "message " + String(repeating: "x", count: 501)] {
            precondition((try? parse(text)) == nil)
        }
        for text in ["yes", "don't confirm", "confirm and send", "cancel", "confirm?", ""] {
            precondition(!VoiceCommand.confirmed(text))
        }
        precondition(VoiceCommand.confirmed("Confirm."))
        for count in 2...9 {
            let list = (1...count).map { "\($0). Label \($0)" }
            precondition(VoiceCommand.choices(list.joined(separator: "\n")).count == count)
            precondition(VoiceCommand.choices((list + list).joined(separator: "\n")).isEmpty)
        }
        for text in ["1. A\n3. B", "1. A", "1. A\n2. [ ] B", "1. A\n   except B\n2. C"] {
            precondition(VoiceCommand.choices(text).isEmpty)
        }
        let session = VoiceSession(host: "https://example.ts.net:8444", id: "$1", name: "Demo")
        let raw = #"{"taskAgent":"codex","lead":"claude-code","panes":[{"id":"%1","role":"codex","status":"Running","voiceOffer":"test","messages":[{"id":"1","direction":"reply","text":"1. Run tests\n2. Wait"}]},{"id":"%2","role":"claude-code","status":"Frozen"},{"id":"%3","role":"terminal","status":"Shell"}]}"#
        let view = try JSONDecoder().decode(VoiceSnapshot.self, from: Data(raw.utf8))
        let pane = try view.agent(nil)
        precondition(pane.role == "codex" && view.agents.count == 2)
        precondition(view.summary.contains("Frozen"))
        precondition((try? view.agent("terminal")) == nil)
        let choice = try VoiceAction(session: session, pane: pane, command: .option(2))
        precondition(choice.confirmation.contains("Wait") && choice.confirmation.contains("Demo on example"))
        precondition((try? VoiceAction(session: session, pane: pane, command: .option(3))) == nil)
        let frozen = try view.agent("claude-code")
        precondition((try? VoiceAction(session: session, pane: frozen, command: request.command)) == nil)
        let old = VoiceSnapshot.Pane(id: "%1", role: "codex", status: "Running", inputOff: false, cutoffReason: nil, voiceOffer: nil, messages: nil)
        precondition((try? VoiceAction(session: session, pane: old, command: request.command)) == nil)
        precondition((try? VoiceAction(session: session, pane: old, command: .option(1))) == nil)
        let paused = try VoiceAction(session: session, pane: old, command: .pause)
        precondition(paused.message == nil)
    }
}
