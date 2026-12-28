#if os(iOS)
import AVFoundation
import Speech

/// One push-to-talk turn. Only the audio tap runs off the main actor, appending
/// buffers directly to Apple's recognition request. No recording is saved.
@MainActor
final class CarVoiceAudio: NSObject, AVSpeechSynthesizerDelegate {
    private let engine = AVAudioEngine()
    private let synthesizer = AVSpeechSynthesizer()
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let session = AVAudioSession.sharedInstance()
    private var task: SFSpeechRecognitionTask?
    private var tapInstalled = false
    private var active = false
    private var timer: Timer?
    private var silence: Timer?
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
        let permission = await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
        }
        guard permission == .authorized else { throw VoiceFailure("Allow speech recognition in iPhone Settings.") }
        guard SFSpeechRecognizer(locale: Locale(identifier: "en-US"))?.supportsOnDeviceRecognition == true else {
            throw VoiceFailure("Download English (US) dictation in iPhone Settings before using CarPlay voice.")
        }
        return "Microphone and on-device English speech recognition are ready."
    }

    private func activate() throws {
        #if compiler(>=6.2)
        try session.setCategory(.playAndRecord, mode: .default, options: [.duckOthers, .allowBluetoothHFP])
        #else
        try session.setCategory(.playAndRecord, mode: .default, options: [.duckOthers, .allowBluetooth])
        #endif
        try session.setActive(true)
        active = true
    }

    func stop() {
        recognition = nil
        listeningTurn = nil
        currentRequest = nil
        finished = nil
        utterance = nil
        timer?.invalidate()
        silence?.invalidate()
        if tapInstalled {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
            tapInstalled = false
        }
        task?.cancel()
        task = nil
        if synthesizer.isSpeaking { synthesizer.stopSpeaking(at: .immediate) }
        if active {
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
    func listen(_ callback: @escaping (Result<String, Error>) -> Void) throws {
        stop()
        guard AVAudioApplication.shared.recordPermission == .granted, SFSpeechRecognizer.authorizationStatus() == .authorized,
              let recognizer, recognizer.isAvailable, recognizer.supportsOnDeviceRecognition else {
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
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        node.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in request.append(buffer) }
        tapInstalled = true
        do { try engine.start() } catch { stop(); throw error }
        recognition = callback
        let turn = UUID()
        listeningTurn = turn
        currentRequest = request
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            Task { @MainActor in
                guard let self, self.listeningTurn == turn else { return }
                if let result, result.isFinal {
                    self.finishRecognition(.success(result.bestTranscription.formattedString))
                } else if error != nil {
                    self.finishRecognition(.failure(VoiceFailure("Didn’t catch that. Please try again.")))
                } else if result != nil {
                    self.silence?.invalidate()
                    self.silence = Timer.scheduledTimer(withTimeInterval: 1.6, repeats: false) { [weak self] _ in
                        Task { @MainActor in
                            guard let self, self.listeningTurn == turn, self.tapInstalled else { return }
                            self.engine.stop()
                            self.engine.inputNode.removeTap(onBus: 0)
                            self.tapInstalled = false
                            self.currentRequest?.endAudio()
                        }
                    }
                }
            }
        }
        timer = Timer.scheduledTimer(withTimeInterval: 18, repeats: false) { [weak self] _ in
            Task { @MainActor in
                guard self?.listeningTurn == turn else { return }
                self?.finishRecognition(.failure(VoiceFailure("Listening timed out. Nothing sent.")))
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
            self.stop()
            completion?()
        }
    }
}
#endif
