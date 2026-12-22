#if os(iOS)
import CarPlay
import AVFoundation

@available(iOS 26.4, *)
@MainActor
final class CarPlayScene: UIResponder, CPTemplateApplicationSceneDelegate {
    private weak var controller: CPInterfaceController?
    private let audio = CarVoiceAudio()
    private var discovery: Task<Void, Never>?
    private var turn: Task<Void, Never>?
    private var template: CPVoiceControlTemplate?
    private var attached = false
    private var sessions: [VoiceSession] = []
    private var unavailable = 0

    func templateApplicationScene(_ scene: CPTemplateApplicationScene, didConnect interfaceController: CPInterfaceController) {
        controller = interfaceController
        audio.onInterruption = { [weak self] in self?.close() }
        attached = true
        NotificationCenter.default.addObserver(self, selector: #selector(interrupted(_:)),
            name: AVAudioSession.interruptionNotification, object: nil)
        showSessions(loading: true)
        refresh()
    }

    func templateApplicationScene(_ scene: CPTemplateApplicationScene, didDisconnectInterfaceController interfaceController: CPInterfaceController) {
        attached = false
        NotificationCenter.default.removeObserver(self)
        discovery?.cancel()
        controller = nil
        close()
    }

    func sceneWillResignActive(_ scene: UIScene) { close() }
    func sceneDidBecomeActive(_ scene: UIScene) { if attached { refresh() } }
    @objc private func interrupted(_ notification: Notification) { close() }

    private func refresh() {
        discovery?.cancel()
        discovery = Task { [weak self] in
            let result = await VoiceRemote.inventory()
            guard let self, self.attached, !Task.isCancelled else { return }
            self.sessions = result.sessions
            self.unavailable = result.unavailable
            if VoiceRemote.selected == nil, let first = self.sessions.first { VoiceRemote.select(first) }
            if self.template == nil { self.showSessions(loading: false) }
        }
    }

    private func row(_ title: String, detail: String? = nil, action: @escaping () -> Void) -> CPListItem {
        let item = CPListItem(text: title, detailText: detail)
        item.handler = { _, done in
            done()
            action()
        }
        return item
    }

    private func showSessions(loading: Bool) {
        guard let controller else { return }
        let current = VoiceRemote.selected
        let controls = [
            row("Talk", detail: current?.label ?? "Select a session") { [weak self] in self?.start(nil) },
            row("Status") { [weak self] in self?.start("status") },
            row("Last reply") { [weak self] in self?.start("last reply") },
            row("Next session") { [weak self] in self?.start("next session") }
        ]
        let items = sessions.map { session in
            row(session.label, detail: current == session ? "Selected" : nil) { [weak self] in
                VoiceRemote.select(session)
                self?.start("status")
            }
        }
        let detail = loading ? "Connecting" : unavailable > 0 ? "\(unavailable) hosts unavailable" :
            sessions.isEmpty ? "No active sessions" : nil
        let reload = row("Refresh sessions", detail: detail) { [weak self] in self?.refresh() }
        let list = CPListTemplate(title: "Mercury Remote", sections: [
            CPListSection(items: controls), CPListSection(items: items + [reload])
        ])
        controller.setRootTemplate(list, animated: false) { ok, _ in
            if !ok { NSLog("Mercury could not show the CarPlay session list") }
        }
    }

    private func start(_ command: String?) {
        guard let controller, template == nil else { return }
        let states = ["Listening", "Checking", "Speaking", "Confirm"].map {
            CPVoiceControlState(identifier: $0, titleVariants: [$0], image: nil, repeats: false)
        }
        let voice = CPVoiceControlTemplate(voiceControlStates: states)
        #if compiler(>=6.3)
        voice.trailingNavigationBarButtons = [CPBarButton(title: "Cancel") { [weak self] _ in self?.close() }]
        #endif
        template = voice
        controller.presentTemplate(voice, animated: true) { [weak self] ok, _ in
            guard let self, self.template === voice else { return }
            guard ok else { self.template = nil; return }
            if let command { self.run(command) } else { self.listen() }
        }
    }

    private func close() {
        turn?.cancel()
        turn = nil
        audio.stop()
        guard let voice = template else { return }
        template = nil
        if let controller, controller.presentedTemplate === voice {
            controller.dismissTemplate(animated: true) { [weak self] _, _ in
                if self?.attached == true { self?.showSessions(loading: false) }
            }
        }
    }

    private func speak(_ text: String, then next: (() -> Void)? = nil) {
        guard let template else { return }
        template.activateVoiceControlState(withIdentifier: "Speaking")
        do {
            try audio.speak(text) { [weak self] in
                if let next { next() } else { self?.close() }
            }
        } catch { close() }
    }

    private func listen(confirming plan: VoiceAction? = nil) {
        guard let template else { return }
        template.activateVoiceControlState(withIdentifier: plan == nil ? "Listening" : "Confirm")
        do {
            try audio.listen { [weak self] result in
                guard let self else { return }
                switch result {
                case let .failure(error): self.speak(error.localizedDescription)
                case let .success(words):
                    if let plan {
                        guard VoiceCommand.confirmed(words) else { self.speak("Cancelled."); return }
                        self.submit(plan)
                    } else { self.run(words) }
                }
            }
        } catch { speak(error.localizedDescription) }
    }

    private func run(_ words: String) {
        template?.activateVoiceControlState(withIdentifier: "Checking")
        turn = Task { [weak self] in
            do {
                let response = try await VoiceRemote.prepare(VoiceCommand.parse(words))
                guard !Task.isCancelled else { return }
                switch response {
                case let .speak(text): self?.speak(text)
                case let .confirm(plan):
                    self?.speak(plan.confirmation + " Say confirm or cancel.") { [weak self] in
                        self?.listen(confirming: plan)
                    }
                }
            } catch { if !Task.isCancelled { self?.speak(error.localizedDescription) } }
        }
    }

    private func submit(_ plan: VoiceAction) {
        template?.activateVoiceControlState(withIdentifier: "Checking")
        turn = Task { [weak self] in
            do {
                let result = try await VoiceRemote.submit(plan)
                guard !Task.isCancelled else { return }
                if plan.message == nil { self?.speak(result); return }
                self?.speak(result) { [weak self] in self?.awaitReply(plan) }
            } catch { if !Task.isCancelled { self?.speak(error.localizedDescription) } }
        }
    }

    // This only reads snapshots. Never retry a message after an ambiguous connection loss.
    private func awaitReply(_ plan: VoiceAction) {
        template?.activateVoiceControlState(withIdentifier: "Checking")
        turn = Task { [weak self] in
            do {
                let deadline = ContinuousClock.now + .seconds(30)
                while ContinuousClock.now < deadline {
                    try await Task.sleep(for: .seconds(3))
                    let view = try await VoiceRemote.snapshot(plan.session)
                    try Task.checkCancellation()
                    guard VoiceRemote.selected == plan.session,
                          let pane = view.panes.first(where: { $0.id == plan.pane.id && $0.role == plan.pane.role })
                    else { self?.close(); return }
                    if let reply = pane.reply, reply != plan.pane.reply {
                        self?.speak(VoiceRemote.spoken(reply))
                        return
                    }
                }
                self?.speak("No new reply yet. Ask for the last reply later.")
            } catch { if !Task.isCancelled { self?.speak("Unable to check the reply.") } }
        }
    }
}
#endif
