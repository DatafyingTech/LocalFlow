import Foundation

// Stand-ins with the names and shapes of ios/Engine (PhoneEngine, ModelDownload, PcClient). They only let this part
// build and be tried by itself: delete this file once the real ones are there.

enum SpeechPlace: String { case phone = "PHONE", pc = "PC", either = "EITHER" }

protocol SpeechSettings: AnyObject, Sendable {
    var place: SpeechPlace { get }
    var speechModel: SpeechModel { get }
    var serverUrl: String { get }
    var token: String { get }
}

enum SpeechModel: String, CaseIterable {
    case accurate = "ACCURATE", fast = "FAST"
    var bytes: Int64 { self == .accurate ? 955_118_093 : 661_329_202 }
}

final class ModelDownload: ObservableObject {
    static let shared = ModelDownload()
    enum State: Equatable { case missing, loading(done: Int64, total: Int64, waiting: Bool), checking, ready, failed(String) }
    var finishEvents: (() -> Void)?
    func state(_ model: SpeechModel) -> State { .missing }
    func start(_ model: SpeechModel, mobileData: Bool) -> String? { "This build has no speech model yet" }
    func cancel(_ model: SpeechModel) {}
    func delete(_ model: SpeechModel) {}
    func onWifi() -> Bool { true }
    static func gigabytes(_ bytes: Int64) -> String { String(format: "%.1f GB", Double(bytes) / 1e9) }
}

enum PcState: Sendable { case ready, loading, paused }

struct PcHealth: Equatable, Sendable {
    var ok = true, version = "", engine = "", gpu = false, llm = "", llmOk = false, ready = false, error = ""
}

enum PcErrorKind: String, Sendable { case unauthorized, unavailable, timeout, noDns, refused, unreachable, network, server, badUrl, phone }

struct PcError: Error {
    var kind: PcErrorKind, message: String, status = 0, causeName = ""
}

final class PcClient {
    init(settings: SpeechSettings) {}
    func health() async throws -> PcHealth { throw PcError(kind: .network, message: "This build cannot reach a PC yet") }
}

final class SpeechChooser: Speech, @unchecked Sendable {
    init(settings: SpeechSettings) {}
    var onPc: (@Sendable (PcState) -> Void)?
    func available() -> Bool { false }
    func warm() {}
    func begin(_ recording: Recording) {}
    func drop(_ recording: Recording) {}
    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation { throw SpeechError.modelMissing }
    func close() {}
}

extension SpeechError {
    var message: String {
        switch self {
        case .modelMissing: "The speech model is not on this phone yet"
        case .notUnderstood: "That could not be understood. Please say it again"
        case .busy: "PC busy, tap to retry"
        case .noAnswer(let why), .failed(let why): why
        }
    }
    var retryable: Bool {
        switch self {
        case .modelMissing, .busy, .noAnswer: true
        case .notUnderstood, .failed: false
        }
    }
}
