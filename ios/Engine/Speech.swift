import Foundation

/// A recording while it grows: 16 kHz, one channel, 16-bit samples. Thread-safe.
protocol Recording: AnyObject, Sendable {
    /// The samples from the `first`th on, little-endian.
    func since(_ first: Int) -> Data
}

enum SpeechError: Error, Equatable {
    case modelMissing, notUnderstood, busy, noAnswer(String), failed(String)
}

struct Dictation: Equatable, Sendable {
    var text = "", raw = ""
    var pressEnter = false, empty = true, incomplete = false
    var audioSeconds = 0.0, totalMs = 0.0
}

/// Whoever turns speech into text: this iPhone, or LocalFlow on the PC. The same as PhoneSpeech on Android.
protocol Speech: AnyObject, Sendable {
    func available() -> Bool
    /// Somebody is likely to dictate soon. Returns at once.
    func warm()
    /// A recording has begun; it is listened to while it grows. Returns at once.
    func begin(_ recording: Recording)
    /// Nobody wants the text of that recording any more.
    func drop(_ recording: Recording)
    /// The text of a complete recording.
    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation
    /// Gives the memory back.
    func close()
}
