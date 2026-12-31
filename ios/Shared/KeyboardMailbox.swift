import Foundation

/// The keyboard's side of the mailbox. For the main thread.
final class KeyboardMailbox {
    let census = Census("box")
    private let letters: Letters
    private var bell: Bell?

    /// Nil when this copy of LocalFlow was signed so that its parts cannot reach each other: AppGroup.missing.
    convenience init?() {
        guard let store = Stores.shared else { return nil }
        self.init(store: store)
    }

    init(store: Store, now: @escaping () -> Date = { Date() }) { letters = Letters(store: store, now: now) }

    /// Nil when the app has never been opened.
    var status: Status? { letters.status }

    func send(_ command: Command) {
        letters.send(command)
        Bell.ring(.toApp)
    }

    /// The texts that nobody has typed yet, the oldest first.
    func waiting() -> [Dictated] { letters.results() }

    /// Claims a text. Only one caller ever gets it.
    func take(_ recording: UUID) -> Dictated? { letters.take(recording) }

    var origin: Letters.Origin? {
        get { letters.origin }
        set { letters.origin = newValue }
    }

    /// The keyboard is on screen with Full Access.
    func wasSeen() {
        letters.seen = letters.now()
        AppGroup.defaults?.set(letters.now().timeIntervalSince1970, forKey: "keyboardSeen")
    }

    /// The text of that recording was typed; `confirmed` when it has been seen in the field.
    func wasTyped(_ recording: UUID, confirmed: Bool) {
        letters.insertions = [Letters.Insertion(recording: recording, at: letters.now(), confirmed: confirmed)]
            + letters.insertions.filter { $0.recording != recording }
        AppGroup.defaults?.set(letters.insertions.filter(\.confirmed).map(\.recording.uuidString), forKey: "typed")
    }

    var typed: Int { letters.insertions.count }

    func listen(_ heard: @escaping () -> Void) { bell = Bell(.toKeyboard, heard) }
}
