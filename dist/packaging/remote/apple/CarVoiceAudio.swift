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
        try session.setCategory(.playAndRecord, mode: .default, options: [.duckOthers, .allowBluetoothHFP])
        #else
        try session.setCategory(.playAndRecord, mode: .default, options: [.duckOthers, .allowBluetooth])
        #endif
        try session.setActive(true)
        active = true
        if let car = session.availableInputs?.first(where: { $0.portType == .carAudio }),
           !session.currentRoute.inputs.contains(where: { $0.uid == car.uid }) {
            do { try session.setPreferredInput(car) }
            catch { NSLog("Mercury using the system microphone route (%ld)", (error as NSError).code) }
        }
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

    private func finishRecognition(_ result: Result<String, Error>) {
        guard let callback = recognition else { return }
        stop()
        callback(result)
    }

    @available(iOS 17, *)
    func listen(_ purpose: CarSpeechTurn, session target: VoiceSession?,
                _ callback: @escaping (Result<String, Error>) -> Void) throws {
        stop(keepingSession: true)
        let mode = CarSpeechMode(allowOnline: Self.allowOnline)
        // On any setup failure release the session retained after the spoken prompt.
        defer { if listeningTurn == nil { stop() } }
        guard AVAudioApplication.shared.recordPermission == .granted, SFSpeechRecognizer.authorizationStatus() == .authorized,
              let recognizer else {
            throw VoiceFailure("Voice unavailable. Check Mercury Remote voice setup when parked.")
        }
        try mode.validate(supportsLocal: recognizer.supportsOnDeviceRecognition)
        guard recognizer.isAvailable else { throw VoiceFailure("Apple speech recognition is unavailable.") }
        try activate()
        // Resolve hardware after the prompt and route selection. A previous
        // engine can still have the format of a different input route.
        let engine = AVAudioEngine()
        let node = engine.inputNode
        let format = node.inputFormat(forBus: 0)
        guard session.isInputAvailable, format.channelCount > 0, format.sampleRate > 0 else {
            throw VoiceFailure("Car microphone unavailable.")
        }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = !mode.allowOnline
        request.shouldReportPartialResults = true
        request.contextualStrings = mode.vocabulary(for: purpose, session: target)
        request.taskHint = purpose == .dictation ? .dictation : .unspecified
        let turn = UUID()
        listeningTurn = turn
        pause = CarSpeechPause(purpose, at: ProcessInfo.processInfo.systemUptime)
        node.installTap(onBus: 0, bufferSize: 1024, format: nil) { [weak self] buffer, _ in
            request.append(buffer)
            guard buffer.frameLength > 0, let samples = buffer.floatChannelData?.pointee else { return }
            var rms: Float = 0
            vDSP_rmsqv(samples, vDSP_Stride(buffer.stride), &rms, vDSP_Length(buffer.frameLength))
            let level = rms
            Task { @MainActor [weak self] in
                guard let self, self.listeningTurn == turn else { return }
                self.pause.sample(rms: level, at: ProcessInfo.processInfo.systemUptime)
            }
        }
        self.engine = engine
        do { try engine.start() } catch { listeningTurn = nil; throw VoiceFailure("Car microphone could not start.") }
        recognition = callback
        currentRequest = request
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            Task { @MainActor in
                guard let self, self.listeningTurn == turn else { return }
                if error != nil {
                    self.finishRecognition(.failure(VoiceFailure(self.pause.failure)))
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
        timer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.listeningTurn == turn else { return }
                switch self.pause.step(at: ProcessInfo.processInfo.systemUptime) {
                case .listen: break
                case .timeout: self.finishRecognition(.failure(VoiceFailure(self.pause.failure)))
                case .finishAudio:
                    self.stopCapture()
                    self.currentRequest?.endAudio()
                }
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
