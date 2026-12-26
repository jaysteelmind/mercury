#if os(iOS)
import CarPlay
import UIKit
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
    private var signals = [VoiceSession: [MercurySignal]]()

    func templateApplicationScene(_ scene: CPTemplateApplicationScene, didConnect interfaceController: CPInterfaceController) {
        controller = interfaceController
        audio.onInterruption = { [weak self] in self?.close() }
        attached = true
        NotificationCenter.default.addObserver(self, selector: #selector(interrupted(_:)),
            name: AVAudioSession.interruptionNotification, object: nil)
        showUnavailable("Connecting")
        refresh()
    }

    func templateApplicationScene(_ scene: CPTemplateApplicationScene, didDisconnectInterfaceController interfaceController: CPInterfaceController) {
        attached = false
        NotificationCenter.default.removeObserver(self)
        discovery?.cancel()
        sample?.cancel()
        grid = nil
        page = nil
        controller = nil
        close()
    }

    func sceneWillResignActive(_ scene: UIScene) {
        discovery?.cancel()
        sample?.cancel()
        close()
    }
    func sceneDidBecomeActive(_ scene: UIScene) { if attached { refresh() } }
    @objc private func interrupted(_ notification: Notification) { close() }

    private var grid: CPGridTemplate?
    private var page: CarPage?
    private var sample: Task<Void, Never>?
    private var recipient: CarRecipient?
    private var playback: CarPlayback?
    private var spokenSession: VoiceSession?

    private func refresh() {
        discovery?.cancel()
        discovery = Task { [weak self] in
            while !Task.isCancelled {
                let result = await VoiceRemote.inventory()
                guard self?.attached == true, !Task.isCancelled else { return }
                let changed = self?.signals != result.signals
                self?.sessions = result.sessions
                self?.signals = result.signals
                self?.unavailable = result.unavailable
                self?.loadPage(force: changed)
                do { try await Task.sleep(for: .seconds(12)) } catch { return }
            }
        }
    }

    private func choose(_ session: VoiceSession) {
        guard sessions.contains(session), template == nil else { return }
        VoiceRemote.select(session)
        loadPage()
    }

    private func loadPage(force: Bool = false) {
        sample?.cancel()
        guard let first = sessions.first else {
            page = nil
            showUnavailable(unavailable > 0 ? "Hosts offline" : "No active sessions")
            return
        }
        let selected = VoiceRemote.selected
        let matched = sessions.first { $0.host == selected?.host && $0.id == selected?.id }
        // A partial inventory must never redirect voice input to a different session.
        if selected != nil && matched == nil {
            page = nil
            showUnavailable("Session unavailable")
            return
        }
        let item = matched ?? first
        if selected != item { VoiceRemote.select(item) }
        if page?.session != item {
            page = nil
            showUnavailable("Connecting to " + item.name)
        }
        sample = Task { [weak self] in
            let snapshot: VoiceSnapshot?
            do { snapshot = try await VoiceRemote.snapshot(item) }
            catch { snapshot = nil }
            guard let self, self.attached, !Task.isCancelled, item == VoiceRemote.selected else { return }
            let signal = (snapshot?.signals ?? self.signals[item] ?? []).first
            let next = CarPage(session: item, sessions: self.sessions, snapshot: snapshot, signal: signal)
            if force || self.page != next || self.grid == nil {
                self.page = next
                self.showPage()
            }
        }
    }

    private func button(_ labels: [String], _ art: String, action: (() -> Void)?) -> CPGridButton {
        let image = UIImage(named: "Drive" + art) ?? UIImage(systemName: "circle") ?? UIImage()
        let size = CPGridTemplate.maximumGridButtonImageSize
        let limit = min(size.width, size.height)
        let side = limit > 0 ? min(limit, image.size.width) : image.size.width
        let square = CGSize(width: side, height: side)
        let icon = UIGraphicsImageRenderer(size: square).image { _ in
            var box = CGRect(origin: .zero, size: square)
            if art == "Mercury" {
                // Align the app mark with the 66-point control faces on the 96-point SVG canvas.
                let inset = side * 15 / 96
                box = box.insetBy(dx: inset, dy: inset)
                UIBezierPath(roundedRect: box, cornerRadius: side * 11 / 96).addClip()
            }
            image.draw(in: box)
        }
        let button = CPGridButton(titleVariants: labels, image: icon.withRenderingMode(.alwaysOriginal)) { _ in action?() }
        button.isEnabled = action != nil
        return button
    }

    private func display(_ title: String, _ buttons: [CPGridButton]) {
        guard let controller, template == nil else { return }
        if let grid {
            grid.updateTitle(title)
            grid.updateGridButtons(buttons)
            return
        }
        let root = CPGridTemplate(title: title, gridButtons: buttons)
        grid = root
        let previous = CPBarButton(image: UIImage(systemName: "chevron.left") ?? UIImage()) { [weak self] _ in self?.move(false) }
        let next = CPBarButton(image: UIImage(systemName: "chevron.right") ?? UIImage()) { [weak self] _ in self?.move(true) }
        let voice = CPBarButton(image: UIImage(systemName: "waveform") ?? UIImage()) { [weak self] _ in self?.start(nil) }
        root.leadingNavigationBarButtons = [previous, voice]
        root.trailingNavigationBarButtons = [next]
        controller.setRootTemplate(root, animated: false) { [weak self] ok, _ in
            if !ok { self?.grid = nil; NSLog("Mercury could not display the session grid") }
        }
    }

    private func move(_ forward: Bool) {
        guard let current = VoiceRemote.selected,
              let target = CarPage.neighbor(of: current, in: sessions, forward: forward) else { return }
        choose(target)
    }

    private func showUnavailable(_ title: String) {
        display(title, [button(["Sessions"], "Mercury") { [weak self] in self?.showSessions() },
                        button(["Refresh"], "Idle") { [weak self] in self?.refresh() }])
    }

    private func talk(_ label: String, art: String, to target: CarRecipient?) -> CPGridButton {
        guard let target else { return button([label], art, action: nil) }
        return button([label, "Talk · " + MercurySignal.name(target.role)], art) { [weak self] in
            self?.start(nil, target: target)
        }
    }

    private func showPage() {
        guard let page, page.session == VoiceRemote.selected else { loadPage(); return }
        let elsewhere = signals.filter { $0.key != page.session }
        let urgent = elsewhere.values.contains { $0.first?.level == "ALARM" }
        let listTitle = urgent ? "Sessions · ALARM" : elsewhere.isEmpty ? "Sessions" : "Sessions · ALERT"
        var buttons = [
            talk("Talk to lead", art: "Lead", to: page.lead),
            talk("Talk to reviewer", art: "Review", to: page.reviewer),
            button(["Read last reply", "Read reply"], "Read") { [weak self] in self?.start(.latest) },
            button([listTitle, "Sessions"], "Mercury") { [weak self] in self?.showSessions() }
        ]
        for agent in page.agents {
            buttons.append(button([agent.title], agent.art) { [weak self] in self?.start(.status) })
        }
        buttons.append(button([page.tokens.title], page.tokens.art) { [weak self] in self?.start(.tokens) })
        buttons.append(button([page.attention.title], page.attention.art) { [weak self] in
            if page.attention.art == "Idle" { self?.loadPage() } else { self?.start(.attention) }
        })
        display(page.title, buttons)
    }

    private func showSessions() {
        guard let controller, template == nil else { return }
        let rows = sessions.map { item in
            let detail = signals[item]?.first?.title ?? (item == VoiceRemote.selected ? "Selected" : nil)
            let row = CPListItem(text: item.label, detailText: detail, image: UIImage(named: "DriveMercury"))
            row.handler = { [weak self] _, done in
                done()
                self?.controller?.popTemplate(animated: true) { [weak self] ok, _ in
                    if ok { self?.choose(item) }
                }
            }
            return row
        }
        let reload = CPListItem(text: "Refresh sessions", detailText: unavailable > 0 ? "\(unavailable) hosts offline" : nil)
        reload.handler = { [weak self] _, done in
            done()
            self?.controller?.popTemplate(animated: true) { [weak self] ok, _ in if ok { self?.refresh() } }
        }
        let list = CPListTemplate(title: "Sessions", sections: [CPListSection(items: rows + [reload])])
        controller.pushTemplate(list, animated: true) { ok, _ in
            if !ok { NSLog("Mercury could not display the session list") }
        }
    }

    private func start(_ command: CarPlayback?, target: CarRecipient? = nil) {
        guard let controller, template == nil else { return }
        guard let page, page.session == VoiceRemote.selected else { loadPage(); return }
        spokenSession = VoiceRemote.selected
        recipient = target
        playback = command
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
            if command != nil { self.run("") }
            else if let target {
                self.speak("Message for " + MercurySignal.name(target.role) + ".") { [weak self] in self?.listen() }
            } else { self.listen() }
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
                if self?.attached == true { self?.showPage() }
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
                guard let session = self?.spokenSession, session == VoiceRemote.selected else {
                    throw VoiceFailure("Session changed. Please try again.")
                }
                let response: VoiceRemote.Result
                if let target = self?.recipient {
                    response = try await VoiceRemote.prepare(target.request(words), target: target)
                } else if let command = self?.playback {
                    response = try await VoiceRemote.play(command, session: session)
                } else {
                    response = try await VoiceRemote.prepare(VoiceCommand.parse(words))
                }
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
        let target = recipient
        turn = Task { [weak self] in
            do {
                let result = try await VoiceRemote.submit(plan, target: target)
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
                        self?.speak(reply.spoken)
                        return
                    }
                }
                self?.speak("No new reply yet. Ask for the last reply later.")
            } catch { if !Task.isCancelled { self?.speak("Unable to check the reply.") } }
        }
    }
}
#endif
