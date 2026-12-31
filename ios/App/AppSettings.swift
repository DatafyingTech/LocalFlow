import Foundation

/// How long the microphone stays ready after the last dictation.
enum Idle: Int, CaseIterable, Identifiable {
    case fiveMinutes = 300, fifteenMinutes = 900, oneHour = 3600, never = 0
    var id: Int { rawValue }
    var seconds: TimeInterval? { self == .never ? nil : TimeInterval(rawValue) }
    var name: String {
        switch self {
        case .fiveMinutes: "5 minutes"
        case .fifteenMinutes: "15 minutes"
        case .oneHour: "1 hour"
        case .never: "Until I switch it off"
        }
    }
}

/// All persisted state: UserDefaults of the App Group, which the keyboard can read too, and the Keychain for the token.
/// Keys are stable; do not rename them. Readable on any thread, written on the main thread.
final class AppSettings: ObservableObject, SpeechSettings, @unchecked Sendable {
    private let store: UserDefaults
    private let keychain: Keychain
    private let lock = NSLock()
    private var knownToken: String?

    init(store: UserDefaults = AppGroup.defaults ?? .standard, keychain: Keychain = Keychain()) {
        self.store = store
        self.keychain = keychain
        if !store.bool(forKey: "started") {                 // the Keychain outlives a deleted app
            keychain.write("")
            store.set(true, forKey: "started")
        }
    }

    private func set(_ value: Any?, _ key: String) {
        objectWillChange.send()
        store.set(value, forKey: key)
    }

    private func flag(_ key: String, _ normally: Bool) -> Bool { store.object(forKey: key) as? Bool ?? normally }

    var serverUrl: String {
        get { store.string(forKey: "server_url") ?? "" }
        set { set(Self.normaliseUrl(newValue), "server_url") }
    }

    var token: String {
        get {
            lock.withLock {
                if knownToken == nil { knownToken = keychain.read() }
                return knownToken ?? ""
            }
        }
        set {
            let new = newValue.trimmingCharacters(in: .whitespacesAndNewlines)
            objectWillChange.send()
            lock.withLock { knownToken = new }
            keychain.write(new)
        }
    }

    var hasPc: Bool { !serverUrl.isEmpty && !token.isEmpty }

    /// Who turns speech into text.
    var place: SpeechPlace {
        get { store.string(forKey: "where").flatMap(SpeechPlace.init) ?? .phone }
        set { set(newValue.rawValue, "where") }
    }

    var speechModel: SpeechModel {
        get { store.string(forKey: "speech_model").flatMap(SpeechModel.init) ?? .accurate }
        set { set(newValue.rawValue, "speech_model") }
    }

    var pressEnter: Bool { get { flag("press_enter", true) } set { set(newValue, "press_enter") } }
    /// For the keyboard: an app in the background cannot vibrate.
    var haptics: Bool { get { flag("haptics", true) } set { set(newValue, "haptics") } }
    var sounds: Bool { get { flag("sounds", false) } set { set(newValue, "sounds") } }

    var idle: Idle {
        get { (store.object(forKey: "idle") as? Int).flatMap(Idle.init) ?? .fifteenMinutes }
        set { set(newValue.rawValue, "idle") }
    }

    /// At least one dictation has worked, so nobody needs to be shown the way any more.
    var hasDictated: Bool { get { flag("has_dictated", false) } set { if newValue != hasDictated { set(newValue, "has_dictated") } } }

    /// For the switch in Control Center.
    var listening: Bool { get { flag(ListeningControlKind.key, false) } set { store.set(newValue, forKey: ListeningControlKind.key) } }

    /// Written by the keyboard when it opens with Full Access; without that it cannot write here at all.
    var keyboardSeen: Bool { store.double(forKey: "keyboardSeen") > 0 }

    /// The recordings whose text the keyboard has seen arrive in the field.
    var typed: Set<String> { Set(store.stringArray(forKey: "typed") ?? []) }

    /// Trim, add a scheme if missing, drop a trailing slash.
    static func normaliseUrl(_ raw: String) -> String {
        var url = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if url.isEmpty { return "" }
        if !url.hasPrefix("http://") && !url.hasPrefix("https://") { url = "http://" + url }
        while url.hasSuffix("/") { url.removeLast() }
        return url
    }

    /// The PC tray copies "URL|TOKEN" under Phone setup. Nil when the text is not that shape.
    static func parseSetupLine(_ text: String?) -> (url: String, token: String)? {
        guard let line = text?.split(whereSeparator: \.isNewline).first(where: { $0.contains("|") }) else { return nil }
        let parts = line.split(separator: "|", omittingEmptySubsequences: false).map { $0.trimmingCharacters(in: .whitespaces) }
        guard parts.count == 2, !parts[0].isEmpty, !parts[1].isEmpty else { return nil }
        guard parts[0].hasPrefix("http://") || parts[0].hasPrefix("https://") || parts[0].contains(".") else { return nil }
        return (normaliseUrl(parts[0]), parts[1])
    }
}
