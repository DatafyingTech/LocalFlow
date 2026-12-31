import Foundation

/// Who turns speech into text. `either`: the PC while it answers, otherwise this phone.
enum SpeechPlace: String, CaseIterable, Sendable { case phone = "PHONE", pc = "PC", either = "EITHER" }

/// What the engine reads of the user's settings, at the moment it needs them and on any thread.
protocol SpeechSettings: AnyObject, Sendable {
    var place: SpeechPlace { get }
    var speechModel: SpeechModel { get }
    /// "" until a PC is connected.
    var serverUrl: String { get }
    var token: String { get }
}

extension SpeechSettings {
    var hasPc: Bool { !serverUrl.isEmpty && !token.isEmpty }
}
