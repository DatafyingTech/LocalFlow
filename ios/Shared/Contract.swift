import Foundation

/// What the dot shows. The same states as on Android and the PC.
enum DotState: String, Codable, CaseIterable, Sendable {
    /// The app is not listening for the keyboard: a tap has to open it first.
    case asleep
    case loading, ready, listening, handsfree, processing, done, error, paused
}

/// What the app tells the keyboard and the widget. Never contains audio or a password.
struct Status: Codable, Equatable, Sendable {
    var state: DotState = .asleep
    /// Written at least every two seconds while the app listens for the keyboard; older means the app is gone.
    var beat: Date = .distantPast
    /// The recording that `state` is about.
    /// Together with `.error` it means that the audio is kept: `retry` sends it again.
    var recording: UUID?
    /// Loudness by ear (DotArt.loudness), from 0 to 1, for the moving dot.
    var level: Float = 0
    /// Something to tell the user, "" when there is nothing.
    var message = ""

    func alive(_ now: Date = Date()) -> Bool { state != .asleep && now.timeIntervalSince(beat) < 5 }
}

/// What the keyboard asks of the app.
struct Command: Codable, Equatable, Sendable {
    enum Kind: String, Codable, Sendable { case start, finish, cancel, retry }
    var kind: Kind
    /// Made up by the keyboard at `start`; the later commands and the result carry the same one.
    var recording: UUID
    var handsfree = false
    /// Whether the text field takes line breaks; counts at `finish` and `retry`.
    var lineBreaks = true
    var sent = Date()
}

/// The text of one recording. The keyboard types it once and then deletes it.
struct Dictated: Codable, Equatable, Sendable {
    var recording: UUID
    var text: String
    var pressEnter = false
    /// Nothing was said.
    var empty = false
    /// A part could not be understood and is missing.
    var incomplete = false
    var made = Date()
}
