#if os(iOS)
import AVFoundation
import Accelerate
import Speech

/// One push-to-talk turn. Only the audio tap runs off the main actor, appending
/// buffers directly to Apple's recognition request. No recording is saved.
@MainActor
final class CarVoiceAudio: NSObject, AVSpeechSynthesizerDelegate {
    static var allowOnline: Bool {
        get { UserDefaults.standard.bool(forKey: "mercury-remote.allowAppleSpeechNetwork") }
        set { UserDefaults.standard.set(newValue, forKey: "mercury-remote.allowAppleSpeechNetwork") }
    }

    private let engine = AVAudioEngine()
    private let synthesizer = AVSpeechSynthesizer()
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let session = AVAudioSession.sharedInstance()
    private var task: SFSpeechRecognitionTask?
    private var tapInstalled = false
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
        _ = try await authorizeSpeech()
        return "Microphone and on-device English speech recognition are ready."
    }

    static func authorizeSpeech() async throws -> String {
        let permission = await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
        }
        guard permission == .authorized else { throw VoiceFailure("Allow speech recognition in iPhone Settings.") }
        guard SFSpeechRecognizer(locale: Locale(identifier: "en-US"))?.supportsOnDeviceRecognition == true else {
            throw VoiceFailure("Download English (US) dictation in iPhone Settings.")
        }
        return "Watch voice is ready. Allow microphone access on the Watch when prompted."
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
        guard tapInstalled else { return }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        tapInstalled = false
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
        guard AVAudioApplication.shared.recordPermission == .granted, SFSpeechRecognizer.authorizationStatus() == .authorized,
              let recognizer, recognizer.isAvailable, recognizer.supportsOnDeviceRecognition else {
            stop()
            throw VoiceFailure("Voice unavailable. Check Mercury Remote voice setup when parked.")
        }
        try activate()
        let node = engine.inputNode
        let format = node.outputFormat(forBus: 0)
        guard format.channelCount > 0, format.sampleRate > 0 else {
            stop()
            throw VoiceFailure("Car microphone unavailable.")
        }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = purpose == .confirmation || !Self.allowOnline
        request.shouldReportPartialResults = true
        // Online recognition must not add host or session names to the audio request.
        request.contextualStrings = purpose.vocabulary(for: request.requiresOnDeviceRecognition ? target : nil)
        request.taskHint = purpose == .dictation ? .dictation : .unspecified
        let turn = UUID()
        listeningTurn = turn
        pause = CarSpeechPause(purpose)
        node.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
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
        tapInstalled = true
        do { try engine.start() } catch { stop(); throw error }
        recognition = callback
        currentRequest = request
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            Task { @MainActor in
                guard let self, self.listeningTurn == turn else { return }
                if let result, result.isFinal {
                    self.finishRecognition(.success(result.bestTranscription.formattedString))
                } else if error != nil {
                    self.finishRecognition(.failure(VoiceFailure("Didn’t catch that. Please try again.")))
                } else if let result, !result.bestTranscription.formattedString.isEmpty {
                    self.pause.heardWords(at: ProcessInfo.processInfo.systemUptime)
                }
            }
        }
        let deadline = ProcessInfo.processInfo.systemUptime + (purpose == .confirmation ? 15 : 45)
        timer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.listeningTurn == turn else { return }
                let now = ProcessInfo.processInfo.systemUptime
                if now >= deadline {
                    self.finishRecognition(.failure(VoiceFailure("Listening timed out. Nothing sent.")))
                } else if self.tapInstalled && self.pause.isQuiet(at: now) {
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
