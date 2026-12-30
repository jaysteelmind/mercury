import Foundation

@main
enum VoiceTests {
    static func main() throws {
        try carPages()
        try speechCapture()
        var pause = CarSpeechPause(.dictation)
        precondition(!pause.isQuiet(at: 10))
        _ = try pause.transcript("check", final: false, at: 11)
        precondition(!pause.isQuiet(at: 13))
        pause.sample(rms: 0.05, at: 14)
        precondition(!pause.isQuiet(at: 16))
        precondition(pause.isQuiet(at: 17.6))
        _ = try pause.transcript("check the branch", final: false, at: 18)
        for i in 0..<300 { pause.sample(rms: 0.012, at: 18 + Double(i) / 50) }
        precondition(pause.isQuiet(at: 24))
        precondition(CarSpeechTurn.confirmation.vocabulary(for: nil).isEmpty)
        precondition(VoiceCommand.wantsRetry("Try again."))
        precondition(!VoiceCommand.wantsRetry("Don't try again"))
        precondition(!VoiceCommand.confirmed("Try again"))
        let parse = VoiceCommand.parse
        let request = try parse("Codex message What changed?")
        let punctuated = try parse("Codex, message What changed?")
        precondition(request == punctuated)
        precondition(request == .init(command: .message("What changed?"), role: "codex"))
        let commands: [(String, VoiceCommand)] = [
            ("status", .status), ("Next Session", .next), ("previous", .previous), ("Pause agent", .pause),
            ("read last response", .latest), ("option two", .option(2)), ("Options?", .options),
            ("Claude Code, what's the status?", .status), ("read me the last reply", .latest)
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
        let terms = CarSpeechTurn.dictation.vocabulary(for: session)
        precondition(terms.contains("example") && terms.contains("Demo") && terms.contains("Codex"))
        let raw = #"{"taskAgent":"codex","lead":"claude-code","panes":[{"id":"%1","role":"codex","status":"Running","voiceOffer":"test","messages":[{"id":"1","direction":"reply","text":"1. Run tests\n2. Wait"}]},{"id":"%2","role":"claude-code","status":"Frozen"},{"id":"%3","role":"terminal","status":"Shell"}]}"#
        let view = try JSONDecoder().decode(VoiceSnapshot.self, from: Data(raw.utf8))
        let pane = try view.agent(nil)
        precondition(pane.role == "codex" && view.agents.count == 2)
        precondition(view.summary.contains("Frozen"))
        precondition((try? view.agent("terminal")) == nil)
        let choice = try VoiceAction(session: session, pane: pane, command: .option(2))
        precondition(choice.message == "Option 2")
        let carChoice = try VoiceAction(session: session, pane: pane, command: .option(2), carPlay: true)
        precondition(carChoice.message == VoiceAction.carPrefix + "Option 2" && carChoice.confirmation == choice.confirmation)
        let limit = String(repeating: "x", count: 500 - VoiceAction.carPrefix.unicodeScalars.count)
        let car = try VoiceAction(session: session, pane: pane, command: .message(limit), carPlay: true)
        precondition(car.message?.hasPrefix("CARPLAY.") == true && car.message?.count == 500)
        precondition(!car.confirmation.contains("CARPLAY.") && car.confirmation.contains(limit))
        for invalid in ["", " /model", "!test", "$test", "a\nb", limit + "x"] {
            precondition((try? VoiceAction(session: session, pane: pane, command: .message(invalid), carPlay: true)) == nil)
        }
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

    static func speechCapture() throws {
        var mic = CarMicStartup(at: 100)
        precondition(mic.step(at: 100, routed: false, running: false, lastBuffer: nil) == .wait)
        precondition(mic.step(at: 101, routed: true, running: false, lastBuffer: nil) == .start)
        precondition(mic.step(at: 102, routed: true, running: true, lastBuffer: nil) == .wait)
        precondition(mic.step(at: 103, routed: true, running: true, lastBuffer: nil) == .restart)
        precondition(mic.step(at: 104, routed: true, running: false, lastBuffer: nil) == .wait)
        precondition(mic.step(at: 105, routed: true, running: false, lastBuffer: nil) == .unavailable)
        precondition(mic.step(at: 106, routed: true, running: true, lastBuffer: 105.9) == .wait)
        precondition(mic.step(at: 106, routed: false, running: true, lastBuffer: 105.9) == .interrupted)
        precondition(mic.step(at: 106, routed: true, running: false, lastBuffer: 105.9) == .interrupted)
        precondition(mic.step(at: 108, routed: true, running: true, lastBuffer: 105.9) == .interrupted)
        let session = VoiceSession(host: "https://private.example", id: "$2", name: "Project")
        let online = CarSpeechMode(allowOnline: true)
        let offline = CarSpeechMode(allowOnline: false)
        try online.validate(supportsLocal: false)
        try online.validate(supportsLocal: true)
        try offline.validate(supportsLocal: true)
        do {
            try offline.validate(supportsLocal: false)
            preconditionFailure("Local speech was required")
        } catch is VoiceFailure {}
        precondition(offline.vocabulary(for: .dictation, session: session).contains("Project"))
        for purpose in [CarSpeechTurn.dictation, .confirmation] {
            let hints = online.vocabulary(for: purpose, session: session)
            precondition(!hints.contains("Project") && !hints.contains("private"))
            if purpose == .confirmation { precondition(hints.isEmpty) }
            var pending = CarSpeechPause(purpose, at: 100)
            pending.sample(rms: .nan, at: 100)
            precondition(pending.failure.contains("No microphone"))
            var missingMic = pending
            precondition(missingMic.step(at: 105) == .listen)
            precondition(missingMic.step(at: 106) == .timeout)
            pending.sample(rms: 0, at: 101)
            precondition(pending.failure.contains("quiet"))
            pending.sample(rms: 0.05, at: 102)
            precondition(pending.buffers == 2 && pending.peak == 0.05 && pending.lastBuffer == 102)
            precondition(pending.failure.contains("no words"))
            precondition(pending.step(at: 105) == .listen)
            pending.sample(rms: 0.06, at: 105)
            precondition(pending.step(at: 106) == .listen)
            precondition(pending.step(at: 109) == .finishAudio)
            let partial = try pending.transcript("Confirm", final: false, at: 110)
            precondition(partial == nil)
            var completed = pending
            let cancelled = try completed.transcript(" Cancel. ", final: true, at: 111)
            precondition(cancelled == "Cancel." && !VoiceCommand.confirmed(cancelled ?? ""))
            do {
                _ = try pending.transcript("  ", final: true, at: 111)
                preconditionFailure("Empty final transcript accepted")
            } catch is VoiceFailure {}
            precondition(pending.step(at: 114) == .listen)
            precondition(pending.step(at: 115) == .timeout)
            precondition(pending.failure.contains("didn’t finish"))
            let limit: TimeInterval = purpose == .confirmation ? 15 : 45
            var silent = CarSpeechPause(purpose, at: 10)
            silent.sample(rms: 0, at: 11)
            var muted = silent
            muted.sample(rms: 0, at: 15.9)
            precondition(muted.step(at: 16) == .timeout)
            var faint = silent
            faint.sample(rms: 0.00001, at: 15.9)
            precondition(faint.step(at: 16) == .listen)
            precondition(silent.step(at: 10 + limit - 1) == .listen)
            precondition(silent.step(at: 10 + limit) == .finishAudio)
            precondition(silent.step(at: 10 + limit + 6) == .timeout)
        }
    }

    static func carPages() throws {
        let a = VoiceSession(host: "https://one.example", id: "$1", name: "Demo")
        let b = VoiceSession(host: "https://two.example", id: "$1", name: "Demo")
        precondition(CarPage.neighbor(of: a, in: [], forward: false) == nil)
        precondition(CarPage.neighbor(of: a, in: [a], forward: true) == a)
        precondition(CarPage.neighbor(of: a, in: [a, b], forward: false) == b)
        precondition(CarPage.neighbor(of: b, in: [a, b], forward: true) == a)
        precondition(CarPage.position(0, count: 0).isEmpty)
        precondition(CarPage.position(1, count: 3) == "○ ● ○")
        precondition(CarPage.position(6, count: 7) == "7/7")
        let sample = """
        {"lead":"claude-code","team":{"workMode":"dual","reviewer":"codex"},"panes":[
          {"role":"claude-code","id":"%0","status":"Running","messages":[{"direction":"reply","text":"Ready?","at":1}],
           "usageMeters":{"total":{"level":"green","value":42,"max":100}}},
          {"role":"codex","id":"%1","status":"Running","messages":[{"direction":"reply","text":"Finished","at":2}],
           "usageMeters":{"rate":{"level":"yellow","value":74,"max":100}}}
        ]}
        """
        func decode(_ text: String) throws -> VoiceSnapshot {
            try JSONDecoder().decode(VoiceSnapshot.self, from: Data(text.utf8))
        }
        let view = try decode(sample)
        let page = CarPage(session: a, sessions: [a, b], snapshot: view, signal: nil)
        precondition(page.lead?.role == "claude-code" && page.agents.map(\.art) == ["Running", "Code"])
        precondition(page.title.contains("Demo on one") && page.title.contains("● ○"))
        precondition(page.tokens == .init(title: "Tokens 74%", art: "Warn", percent: 74))
        precondition(page.attention.art == "Question")
        precondition(view.playback(.attention, session: a).hasSuffix("Claude. Ready?"))
        precondition(view.playback(.latest, session: a).hasSuffix("Codex. Finished"))
        precondition(view.playback(.tokens, session: a).contains("rate 74 percent"))
        guard let reviewer = page.reviewer else { preconditionFailure("Missing reviewer") }
        let request = try reviewer.request("Run tests")
        precondition(request.role == "codex" && request.command == .message("Run tests"))
        for phrase in ["", "Cancel.", " /model", "!shell", "a\nb"] {
            precondition((try? reviewer.request(phrase)) == nil)
        }
        let solo = try decode(sample.replacingOccurrences(of: "dual", with: "single"))
        precondition(solo.recipient(.reviewer) == nil)
        let paused = try decode(sample.replacingOccurrences(of: "Running", with: "Frozen")
            .replacingOccurrences(of: "yellow", with: "red").replacingOccurrences(of: "74", with: "120"))
        let alarm = MercurySignal(id: "1", level: "ALARM", role: "codex", text: "Private")
        let frozen = CarPage(session: b, sessions: [a,b], snapshot: paused, signal: alarm)
        precondition(frozen.attention.art == "Alarm" && frozen.agents.first?.art == "Frozen")
        precondition(frozen.lead == nil && frozen.reviewer == nil && frozen.tokens.art == "Hot")
        precondition(frozen.tokens.title == "Tokens 100%")
        let offline = CarPage(session: a, sessions: [a], snapshot: nil, signal: nil)
        precondition(offline.lead == nil && offline.attention.title == "Offline")
        precondition(offline.agents.count == 2 && offline.tokens.percent == nil)
        let action = try VoiceAction(session: a, pane: view.panes[0], command: .pause)
        precondition(action.newReply(in: view.panes[0]) == nil && action.newReply(in: view.panes[1]) == nil)
        let updated = try decode(sample.replacingOccurrences(of: "Ready?", with: "Tests passed."))
        precondition(action.newReply(in: updated.panes[0])?.text == "Tests passed.")
        precondition(VoiceSnapshot.Meters.Reading(value: 3, max: 0, level: nil).percent == nil)
    }
}
