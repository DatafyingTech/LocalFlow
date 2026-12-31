import CryptoKit
import Foundation

/// The speech models that run on the phone: the same files as on Android (SpeechModel.kt), from the same release.
enum SpeechModel: String, CaseIterable, Sendable {
    /// Cohere Transcribe 2.0 Nano, Apache-2.0.
    case accurate = "ACCURATE"
    /// NVIDIA Parakeet TDT 0.6B v2, CC-BY-4.0.
    case fast = "FAST"

    struct Part: Equatable, Sendable {
        let name: String, size: Int64, sha256: String
    }

    var folder: String { self == .accurate ? "cohere-nano" : "parakeet-v2" }

    var files: [Part] {
        switch self {
        case .accurate: [
            Part(name: "encoder.int8.onnx", size: 3_261_242, sha256: "4f7d4153a2555418bbd9a03aed5a2bf594509578a501aee5ddd0e814f561b7f3"),
            Part(name: "encoder.int8.weights", size: 751_697_920, sha256: "57186d12bcb1b3e3ff97b909745f90069754bd10bf3952c380eb68433bb436ca"),
            Part(name: "decoder.int8.onnx", size: 656_523, sha256: "f814e6c791890503365cd8d7a291cc33a54ada5557f146de61f386739a508a93"),
            Part(name: "decoder.int8.weights", size: 199_294_976, sha256: "9ea07152554ea5570e2507e6cb2b5aade9715974d8ce256b05fec30340e711df"),
            Part(name: "tokens.txt", size: 207_432, sha256: "21ab6cd6f8e45f78021764f2e904e66434ff3a82508463a7f0a218eada320899"),
        ]
        case .fast: [
            Part(name: "encoder.int8.onnx", size: 42_502_569, sha256: "742e2e690c0e3c4196a7563c78152828e6c11a8c91f8c9152844ea8541355837"),
            Part(name: "encoder.int8.weights", size: 609_820_416, sha256: "b6678f0e972a038eb45f0f891c3a6be4a810131570e1d4b4702112a7b5aacfbb"),
            Part(name: "decoder.int8.onnx", size: 7_257_753, sha256: "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41"),
            Part(name: "joiner.int8.onnx", size: 1_739_080, sha256: "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428"),
            Part(name: "tokens.txt", size: 9_384, sha256: "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d"),
        ]
        }
    }

    var bytes: Int64 { files.reduce(0) { $0 + $1.size } }
    var dir: URL { Self.home.appendingPathComponent(folder, isDirectory: true) }

    /// Every file is there. A file gets its name only when its checksum was right, see `ModelDownload`.
    var installed: Bool { files.allSatisfy { $0.there(in: dir) } }

    /// Private to the app, not in backups, and gone when the app is deleted.
    static let home: URL = {
        #if DEBUG
        // For tests on the simulator: a folder on the Mac with cohere-nano/ and parakeet-v2/ in it.
        if let path = ProcessInfo.processInfo.environment["LOCALFLOW_MODELS"], !path.isEmpty { return URL(fileURLWithPath: path, isDirectory: true) }
        #endif
        return URL.applicationSupportDirectory.appendingPathComponent("speech", isDirectory: true)
    }()

    static func sha256(_ file: URL) throws -> String {
        let from = try FileHandle(forReadingFrom: file)
        defer { try? from.close() }
        var hash = SHA256()
        while try autoreleasepool(invoking: {
            guard let some = try from.read(upToCount: 1 << 20), !some.isEmpty else { return false }
            hash.update(data: some)
            return true
        }) {}
        return hash.finalize().map { String(format: "%02x", $0) }.joined()
    }
}

extension SpeechModel.Part {
    func there(in dir: URL) -> Bool { dir.appendingPathComponent(name).fileSize == size }
}

extension URL {
    /// 0 when there is no such file.
    var fileSize: Int64 { ((try? FileManager.default.attributesOfItem(atPath: path))?[.size] as? NSNumber)?.int64Value ?? 0 }
}
