import Foundation

/// The letters in a store and how long each kind is good for. Both mailboxes are built on this.
struct Letters {
    static let resultsLive: TimeInterval = 5 * 60
    /// A recording must begin when the finger asks for it, not whenever the app wakes up.
    static let startsLive: TimeInterval = 10
    static let othersLive: TimeInterval = 2 * 60

    let store: Store
    var now: () -> Date = { Date() }

    private static let status = "status", origin = "origin", seen = "seen", insertions = "insertions", command = "command-", result = "result-"

    private func read<T: Decodable>(_ name: String) -> T? {
        store.get(name).flatMap { try? JSONDecoder().decode(T.self, from: $0) }
    }

    private func write<T: Encodable>(_ value: T, _ name: String) {
        if let data = try? JSONEncoder().encode(value) { store.put(data, as: name) }
    }

    /// A date from the future (the clock was set back) is as good as an old one.
    private func fresh(_ date: Date, _ life: TimeInterval) -> Bool { abs(now().timeIntervalSince(date)) < life }

    // ---------------------------------------------------------------- what the app is doing
    var status: Status? {
        get { read(Self.status) }
        nonmutating set { if let newValue { write(newValue, Self.status) } else { store.remove(Self.status) } }
    }

    /// When the keyboard was last on screen with Full Access.
    var seen: Date? {
        get { read(Self.seen) }
        nonmutating set { if let newValue { write(newValue, Self.seen) } }
    }

    /// What became of a text that the keyboard typed. No text and no app's name in here.
    struct Insertion: Codable, Equatable {
        var recording: UUID, at: Date
        /// The text has been seen in the field; otherwise the app there did not show whether it arrived.
        var confirmed: Bool
        /// `last_insert` in docs/API.md.
        var wire: String { confirmed ? "commit" : "unconfirmed" }
    }

    /// The newest first, at most 15.
    var insertions: [Insertion] {
        get { read(Self.insertions) ?? [] }
        nonmutating set { write(Array(newValue.prefix(15)), Self.insertions) }
    }

    // ---------------------------------------------------------------- commands
    func send(_ command: Command) {
        // Named by a clock that nobody can set, so that they are read in the order they were sent.
        let at = String(format: "%020llu", clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW))
        write(command, Self.command + at + "-" + UUID().uuidString)
    }

    /// Takes everything out that was sent, the oldest first, and leaves out what comes too late.
    func takeCommands() -> [Command] {
        store.names().filter { $0.hasPrefix(Self.command) }.compactMap { name in
            let command: Command? = read(name)
            guard store.remove(name), let command else { return nil }
            return fresh(command.sent, command.kind == .start ? Self.startsLive : Self.othersLive) ? command : nil
        }
    }

    // ---------------------------------------------------------------- results
    func put(_ result: Dictated) { write(result, Self.result + result.recording.uuidString) }

    func results() -> [Dictated] {
        store.names().filter { $0.hasPrefix(Self.result) }.compactMap { name in
            guard let result: Dictated = read(name), fresh(result.made, Self.resultsLive) else {
                store.remove(name)
                return nil
            }
            return result
        }.sorted { $0.made < $1.made }
    }

    /// The text for the one who may type it; nil for everybody who comes later.
    func take(_ recording: UUID) -> Dictated? {
        let name = Self.result + recording.uuidString
        guard let result: Dictated = read(name), store.remove(name) else { return nil }
        return fresh(result.made, Self.resultsLive) ? result : nil
    }

    // ---------------------------------------------------------------- where the text belongs
    /// The field in which a recording was started. iOS may end the keyboard and start it again meanwhile.
    struct Origin: Codable, Equatable { var recording: UUID, field: UUID?, at = Date() }

    var origin: Origin? {
        get { read(Self.origin) }
        nonmutating set { if let newValue { write(newValue, Self.origin) } else { store.remove(Self.origin) } }
    }
}
