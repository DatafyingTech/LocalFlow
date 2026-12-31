import Foundation

/// Dictation through LocalFlow on the PC.
final class PcSpeech: Speech, @unchecked Sendable {
    let client: PcClient
    private let settings: SpeechSettings

    init(settings: SpeechSettings, client: PcClient? = nil) {
        self.settings = settings
        self.client = client ?? PcClient(settings: settings)
    }

    func available() -> Bool { settings.hasPc }
    func warm() { Task { await client.warm() } }
    func begin(_ recording: Recording) {}
    func drop(_ recording: Recording) {}
    func close() {}

    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation {
        try await dictate(recording, lineBreaks: lineBreaks, within: nil)
    }

    func dictate(_ recording: Recording, lineBreaks: Bool, within: Double?) async throws -> Dictation {
        do {
            return try await client.dictate(Wav.build(recording.since(0)), handsfree: recording.handsfree, lastInsert: recording.lastInsert, multiline: lineBreaks, within: within)
        } catch let e as PcError {
            throw e.kind == .timeout ? SpeechError.busy : e.retryable ? .noAnswer(e.message) : .failed(e.message)
        }
    }
}
