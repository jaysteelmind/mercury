#if os(iOS)
import AVFoundation
import Accelerate
import Speech

/// One push-to-talk turn. Only the audio tap runs off the main actor, appending
/// buffers directly to Apple's recognition request. No recording is saved.
@MainActor
final class CarVoiceAudio: NSObject, AVSpeechSynthesizerDelegate {
    // Earlier consent covered dictation only. Require an explicit opt-in
    // before confirmations can also go to Apple.
    private static let onlineKey = "mercury-remote.carPlayOnlineMessagesAndConfirmations"
    static var allowOnline: Bool {
        get { UserDefaults.standard.bool(forKey: onlineKey) }
        set { UserDefaults.standard.set(newValue, forKey: onlineKey) }
    }

    private static let phoneKey = "mercury-remote.carPlayPhoneMic"
    private static let diagnosticKey = "mercury-remote.carPlayLastTurn"
    static var phoneMic: Bool {
        get { UserDefaults.standard.bool(forKey: phoneKey) }
        set { UserDefaults.standard.set(newValue, forKey: phoneKey) }
    }
    static var lastDiagnostic: String {
        UserDefaults.standard.string(forKey: diagnosticKey) ?? "No CarPlay microphone attempt on this build yet."
    }
    private var startup = CarMicStartup(at: 0)
    private var preferredID: String?
    private var inputID: String?
    private var engine: AVAudioEngine?
    private let synthesizer = AVSpeechSynthesizer()
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let session = AVAudioSession.sharedInstance()
    private var task: SFSpeechRecognitionTask?
    private var active = false
    private var timer: Timer?
    private var pause = CarSpeechPause(.dictation)
    private var recognition: ((Result<String, Error>) -> Void)?
    private var listeningTurn: UUID?
    private var finished: (() -> Void)?
    private var utterance: AVSpeechUtterance?

    static func authorize() async throws -> String {
        let mic: Bool
        if #available(iOS 17, *) {
            mic = await AVAudioApplication.requestRecordPermission()
        } else {
            mic = await withCheckedContinuation { continuation in
                AVAudioSession.sharedInstance().requestRecordPermission { continuation.resume(returning: $0) }
            }
        }
        guard mic else { throw VoiceFailure("Allow microphone access in iPhone Settings.") }
        let mode = CarSpeechMode(allowOnline: allowOnline)
        let local = try await authorizeRecognition()
        try mode.validate(supportsLocal: local)
        return mode.allowOnline
            ? "CarPlay microphone and speech access granted. Apple may process messages and confirmations online."
            : "CarPlay microphone and on-device English speech recognition are ready."
    }

    static func authorizeSpeech() async throws -> String {
        guard try await authorizeRecognition() else {
            throw VoiceFailure("Download English (US) dictation in iPhone Settings.")
        }
        return "Watch voice is ready. Allow microphone access on the Watch when prompted."
    }

    private static func authorizeRecognition() async throws -> Bool {
        let permission = await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
        }
        guard permission == .authorized else { throw VoiceFailure("Allow speech recognition in iPhone Settings.") }
        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US")) else {
            throw VoiceFailure("English US speech recognition is unavailable.")
        }
        return recognizer.supportsOnDeviceRecognition
    }

    private func activate() throws {
        guard !active else { return }
        #if compiler(>=6.2)
        try session.setCategory(.playAndRecord, mode: .default, options: [.allowBluetoothHFP])
        #else
        try session.setCategory(.playAndRecord, mode: .default, options: [.allowBluetooth])
        #endif
        try session.setActive(true)
        active = true
    }

    private func stopCapture() {
        guard let engine else { return }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        self.engine = nil
    }

    func stop(keepingSession: Bool = false) {
        recognition = nil
        listeningTurn = nil
        currentRequest = nil
        finished = nil
        utterance = nil
        timer?.invalidate()
        timer = nil
        stopCapture()
        task?.cancel()
        task = nil
        if synthesizer.isSpeaking { synthesizer.stopSpeaking(at: .immediate) }
        if active && !keepingSession {
            do { try session.setActive(false, options: .notifyOthersOnDeactivation) }
            catch { NSLog("Mercury could not release the car audio session (%ld)", (error as NSError).code) }
            active = false
        }
    }

    // Keep one local diagnostic. No transcript, audio, route UID or device name.
    private func record(_ outcome: String) {
        let route = session.currentRoute.inputs.first?.portType.rawValue ?? "no input"
        let time = Date().formatted(date: .omitted, time: .standard)
        let level = pause.peak > 0 ? "\(Int(20 * log10(pause.peak))) dBFS" : "silent"
        let label = pause.turn == .dictation ? "Message" : "Confirmation"
        let detail = "\(time) · \(label) · \(route) · \(pause.buffers) buffers · \(level) · \(outcome)"
        UserDefaults.standard.set(detail, forKey: Self.diagnosticKey)
    }

    func noteInterruption() {
        if listeningTurn != nil { record("Audio session interrupted. Nothing sent.") }
    }

    private func finishRecognition(_ result: Result<String, Error>, diagnostic: String? = nil) {
        guard let callback = recognition else { return }
        switch result {
        case .success: record("Recognized")
        case let .failure(error): record(diagnostic ?? error.localizedDescription)
        }
        stop()
        callback(result)
    }

    @available(iOS 17, *)
    func listen(_ purpose: CarSpeechTurn, session target: VoiceSession?, ready: @escaping () -> Void,
                _ callback: @escaping (Result<String, Error>) -> Void) throws {
        stop(keepingSession: true)
        let mode = CarSpeechMode(allowOnline: Self.allowOnline)
        pause = CarSpeechPause(purpose)
        defer { if listeningTurn == nil { stop() } }
        guard AVAudioApplication.shared.recordPermission == .granted, SFSpeechRecognizer.authorizationStatus() == .authorized,
              let recognizer else {
            record("Check microphone and speech permissions.")
            throw VoiceFailure("Voice unavailable. Check Mercury Remote voice setup when parked.")
        }
        do {
            try mode.validate(supportsLocal: recognizer.supportsOnDeviceRecognition)
            guard recognizer.isAvailable else { throw VoiceFailure("Apple speech recognition is unavailable.") }
            try activate()
            let port: AVAudioSession.Port = Self.phoneMic ? .builtInMic : .carAudio
            let preferred = session.availableInputs?.first { $0.portType == port }
            if Self.phoneMic && preferred == nil { throw VoiceFailure("iPhone microphone unavailable.") }
            preferredID = preferred?.uid
            if preferredID != session.preferredInput?.uid || (preferredID != nil && !routed) {
                try session.setPreferredInput(preferred)
            }
        } catch {
            let failure = (error as? VoiceFailure) ?? VoiceFailure("Microphone route unavailable.")
            record("\(failure.localizedDescription) (\((error as NSError).code))")
            throw failure
        }

        let turn = UUID()
        listeningTurn = turn
        recognition = callback
        startup = CarMicStartup(at: ProcessInfo.processInfo.systemUptime)
        timer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.listeningTurn == turn else { return }
                let now = ProcessInfo.processInfo.systemUptime
                if self.engine != nil || self.task == nil {
                    let running = self.engine?.isRunning == true && self.inputID == self.session.currentRoute.inputs.first?.uid
                    switch self.startup.step(at: now, routed: self.routed, running: running, lastBuffer: self.pause.lastBuffer) {
                    case .start, .restart:
                        self.stopCapture()
                        self.startCapture(mode, target: target, recognizer: recognizer, ready: ready)
                    case .unavailable:
                        let issue = self.routed ? "No microphone audio reached Mercury." : "Requested microphone unavailable."
                        self.finishRecognition(.failure(VoiceFailure(issue + " Nothing sent.")))
                    case .interrupted:
                        self.finishRecognition(.failure(VoiceFailure("Microphone interrupted. Nothing sent.")))
                    case .wait: break
                    }
                }
                guard self.listeningTurn == turn, self.task != nil else { return }
                switch self.pause.step(at: now) {
                case .listen: break
                case .timeout: self.finishRecognition(.failure(VoiceFailure(self.pause.failure)))
                case .finishAudio:
                    self.stopCapture()
                    self.currentRequest?.endAudio()
                }
            }
        }
    }

    private var routed: Bool {
        guard session.isInputAvailable, let port = session.currentRoute.inputs.first else { return false }
        return preferredID == nil || port.uid == preferredID
    }

    private func startCapture(_ mode: CarSpeechMode, target: VoiceSession?, recognizer: SFSpeechRecognizer,
                              ready: @escaping () -> Void) {
        currentRequest = nil
        inputID = session.currentRoute.inputs.first?.uid
        let engine = AVAudioEngine()
        let node = engine.inputNode
        let format = node.outputFormat(forBus: 0)
        guard format.channelCount > 0, format.sampleRate > 0 else { return }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = !mode.allowOnline
        request.shouldReportPartialResults = true
        request.contextualStrings = mode.vocabulary(for: pause.turn, session: target)
        request.taskHint = pause.turn == .dictation ? .dictation : .unspecified
        node.installTap(onBus: 0, bufferSize: 1024, format: nil) { [weak self] buffer, _ in
            guard buffer.frameLength > 0 else { return }
            request.append(buffer)
            let level = Self.level(buffer)
            Task { @MainActor [weak self] in
                guard let self, self.currentRequest === request, self.engine != nil else { return }
                let now = ProcessInfo.processInfo.systemUptime
                if self.task == nil {
                    guard self.routed, self.inputID == self.session.currentRoute.inputs.first?.uid else { return }
                    self.pause = CarSpeechPause(self.pause.turn, at: now)
                    self.recognize(request, with: recognizer)
                    ready()
                }
                self.pause.sample(rms: level, at: now)
            }
        }
        self.engine = engine
        currentRequest = request
        engine.prepare()
        do { try engine.start() }
        catch {
            currentRequest = nil
            stopCapture()
            record("Microphone start failed (\((error as NSError).code))")
        }
    }

    private nonisolated static func level(_ buffer: AVAudioPCMBuffer) -> Float {
        guard let channels = buffer.floatChannelData else { return 0 }
        var peak: Float = 0
        for channel in 0..<Int(buffer.format.channelCount) {
            var rms: Float = 0
            vDSP_rmsqv(channels[channel], vDSP_Stride(buffer.stride), &rms, vDSP_Length(buffer.frameLength))
            if rms.isFinite { peak = max(peak, rms) }
        }
        return peak
    }

    private func recognize(_ request: SFSpeechAudioBufferRecognitionRequest, with recognizer: SFSpeechRecognizer) {
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            Task { @MainActor in
                guard let self, self.currentRequest === request else { return }
                if let error = error as NSError? {
                    let issue = self.pause.peak == 0 ? self.pause.failure : "Apple speech recognition stopped. Nothing sent."
                    self.finishRecognition(.failure(VoiceFailure(issue)), diagnostic: "\(issue) \(error.domain) \(error.code)")
                    return
                }
                guard let result else { return }
                do {
                    if let words = try self.pause.transcript(result.bestTranscription.formattedString,
                        final: result.isFinal, at: ProcessInfo.processInfo.systemUptime) {
                        self.finishRecognition(.success(words))
                    }
                } catch { self.finishRecognition(.failure(error)) }
            }
        }
    }

    private var currentRequest: SFSpeechAudioBufferRecognitionRequest?

    func speak(_ text: String, then completion: @escaping () -> Void) throws {
        stop()
        try activate()
        synthesizer.delegate = self
        let phrase = AVSpeechUtterance(string: text)
        phrase.voice = AVSpeechSynthesisVoice(language: "en-US")
        utterance = phrase
        finished = completion
        synthesizer.speak(phrase)
        // On interruption or synthesis failure, close the voice template without
        // advancing to microphone capture or confirmation.
        let identity = ObjectIdentifier(phrase)
        timer = Timer.scheduledTimer(withTimeInterval: 75, repeats: false) { [weak self] _ in
            Task { @MainActor in
                guard let self, let current = self.utterance, ObjectIdentifier(current) == identity else { return }
                self.stop()
                self.onInterruption?()
            }
        }
    }

    var onInterruption: (() -> Void)?

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel phrase: AVSpeechUtterance) {
        Task { @MainActor [weak self] in
            guard let self, self.utterance === phrase else { return }
            self.stop()
            self.onInterruption?()
        }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish phrase: AVSpeechUtterance) {
        Task { @MainActor [weak self] in
            guard let self, self.utterance === phrase else { return }
            let completion = self.finished
            // Keep the car route warm when a spoken prompt leads directly to recording.
            self.stop(keepingSession: true)
            completion?()
            if self.listeningTurn == nil && self.utterance == nil { self.stop() }
        }
    }
}
#endif
