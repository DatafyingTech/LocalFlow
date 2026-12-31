import Foundation
import SherpaOnnx

/// The speech model and the voice detector in memory. What Python calls, see `Rules`.
final class Recognizer: @unchecked Sendable {
    struct Heard {
        var text: String
        /// When each word began; nil when the model does not say.
        var starts: [Float]?
    }

    static let frame = 512
    let model: SpeechModel
    private let lock = NSLock()
    private var recognizer: OpaquePointer?
    private var detector: OpaquePointer?

    init(_ model: SpeechModel, detector: URL, from dir: URL? = nil) throws {
        let dir = dir ?? model.dir
        self.model = model
        // The library ends the app over some damaged files, so the small ones that it reads by itself are checked first.
        for part in model.files where part.size < 64 << 20 {
            let file = dir.appendingPathComponent(part.name)
            if (try? SpeechModel.sha256(file)) != part.sha256 {
                ModelDownload.damaged(model, file)
                throw SpeechError.modelMissing
            }
        }
        // Without this the library keeps a second, rearranged copy of the weights: 900 MB.
        let options = FileManager.default.temporaryDirectory.appendingPathComponent("ort.config")
        try "SessionConfig.session.disable_prepacking=1\n".write(to: options, atomically: true, encoding: .utf8)

        var strings: [UnsafeMutablePointer<CChar>?] = []
        defer { strings.forEach { free($0) } }
        func c(_ s: String) -> UnsafePointer<CChar>? {
            strings.append(strdup(s))
            return UnsafePointer(strings.last!)
        }
        func path(_ name: String) -> UnsafePointer<CChar>? { c(dir.appendingPathComponent(name).path) }

        var config = SherpaOnnxOfflineRecognizerConfig()
        config.feat_config.sample_rate = Int32(Wav.rate)
        config.feat_config.feature_dim = 80
        config.decoding_method = c("greedy_search")
        config.model_config.tokens = path("tokens.txt")
        config.model_config.num_threads = 4
        config.model_config.provider = c("cpu:\(options.path)")
        switch model {
        case .accurate:
            config.model_config.cohere_transcribe.encoder = path("encoder.int8.onnx")
            config.model_config.cohere_transcribe.decoder = path("decoder.int8.onnx")
            config.model_config.cohere_transcribe.language = c("en")
            config.model_config.cohere_transcribe.use_punct = 1
            config.model_config.cohere_transcribe.use_itn = 1
        case .fast:
            config.model_config.transducer.encoder = path("encoder.int8.onnx")
            config.model_config.transducer.decoder = path("decoder.int8.onnx")
            config.model_config.transducer.joiner = path("joiner.int8.onnx")
            config.model_config.model_type = c("nemo_transducer")
        }
        recognizer = SherpaOnnxCreateOfflineRecognizer(&config)

        var voice = SherpaOnnxVadModelConfig()
        voice.silero_vad.model = c(detector.path)
        voice.silero_vad.window_size = Int32(Self.frame)
        voice.num_threads = 1
        voice.provider = c("cpu")
        self.detector = SherpaOnnxCreateVoiceActivityDetector(&voice, 30)
        if recognizer == nil || self.detector == nil {
            close()
            throw SpeechError.failed("the speech model could not be loaded")
        }
    }

    deinit { close() }

    /// Nil when it did not work or has been closed.
    func transcribe(_ samples: UnsafePointer<Float>, _ count: Int) -> Heard? {
        lock.withLock {
            guard let recognizer, let stream = SherpaOnnxCreateOfflineStream(recognizer) else { return nil }
            defer { SherpaOnnxDestroyOfflineStream(stream) }
            SherpaOnnxAcceptWaveformOffline(stream, Int32(Wav.rate), samples, Int32(count))
            guard LocalFlowDecode(recognizer, stream) == 1, let result = SherpaOnnxGetOfflineStreamResult(stream) else { return nil }
            defer { SherpaOnnxDestroyOfflineRecognizerResult(result) }
            let r = result.pointee
            let tokens = (0..<Int(r.count)).map { i in r.tokens_arr?[i].map { String(cString: $0) } ?? "" }
            let times = r.timestamps.map { Array(UnsafeBufferPointer(start: $0, count: Int(r.count))) } ?? []
            return Heard(text: r.text.map { String(cString: $0) }?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "",
                         starts: Self.starts(tokens, times))
        }
    }

    /// How sure the detector is of a voice in every 512 samples.
    func voice(_ samples: UnsafePointer<Float>, frames: Int, into out: UnsafeMutablePointer<Float>) -> Bool {
        lock.withLock {
            guard let detector else { return false }
            SherpaOnnxVoiceActivityDetectorReset(detector)
            for i in 0..<frames {
                out[i] = LocalFlowVoice(detector, samples + i * Self.frame, Int32(Self.frame))
                if out[i] < 0 { return false }
            }
            return true
        }
    }

    /// Waits for what is being transcribed.
    func close() {
        lock.withLock {
            if let recognizer { SherpaOnnxDestroyOfflineRecognizer(recognizer) }
            if let detector { SherpaOnnxDestroyVoiceActivityDetector(detector) }
            recognizer = nil
            detector = nil
        }
    }

    /// A piece that begins with a space begins a word.
    static func starts(_ tokens: [String], _ times: [Float]) -> [Float]? {
        guard !tokens.isEmpty, tokens.count == times.count else { return nil }
        return tokens.indices.filter { $0 == 0 || tokens[$0].hasPrefix(" ") || tokens[$0].hasPrefix("\u{2581}") }.map { times[$0] }
    }
}
