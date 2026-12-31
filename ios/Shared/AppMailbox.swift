import Foundation

/// The app's side of the mailbox: says what it is doing, hands out texts, takes commands from the keyboard.
/// May be called on any thread.
final class AppMailbox {
    private let letters: Letters
    private let queue = DispatchQueue(label: "localflow.mailbox")
    private var status = Status()
    private var written = Date.distantPast
    private var beat: DispatchSourceTimer?
    private var bell: Bell?
    private var take: (@MainActor (Command) -> Void)?
    private var begun: [UUID] = [], over: [UUID] = [], done: [Command] = []

    static let beatEvery: TimeInterval = 1.5

    /// Nil when this copy of LocalFlow was signed so that its parts cannot reach each other: AppGroup.missing.
    convenience init?() {
        guard let store = Stores.shared else { return nil }
        self.init(store: store)
    }

    init(store: Store, now: @escaping () -> Date = { Date() }) {
        letters = Letters(store: store, now: now)
        letters.status = status                                // whatever an app that was killed had said last
        Bell.ring(.toKeyboard)
    }

    deinit { beat?.cancel() }

    /// When the keyboard was last on screen with Full Access; nil when never.
    var keyboardSeen: Date? { letters.seen }

    /// What the keyboard has typed, the newest first, at most 15: which recording, when, and whether the text was
    /// seen to arrive. A recording that is not in here was not typed.
    var insertions: [Letters.Insertion] { letters.insertions }

    /// Those that were seen to arrive.
    var typed: [UUID] { insertions.filter(\.confirmed).map(\.recording) }

    /// Tells what the dot has to show. It is repeated by itself until the state is `.asleep`.
    func publish(_ next: Status) {
        queue.async { [self] in
            var quiet = next
            quiet.level = status.level
            quiet.beat = status.beat
            let onlyLevel = quiet == status
            status = next
            if onlyLevel, letters.now().timeIntervalSince(written) < letters.store.pace { return }
            write()
            if next.state == .asleep { stopBeat() } else { startBeat() }
        }
    }

    func deliver(_ result: Dictated) {
        queue.async { [self] in
            letters.put(result)
            Bell.ring(.toKeyboard)
        }
    }

    /// [take] gets every command once, in the order they were sent.
    func commands(_ take: @escaping @MainActor (Command) -> Void) {
        queue.async { [self] in
            self.take = take
            look()
        }
        bell = Bell(.toApp) { [weak self] in self?.queue.async { self?.look() } }
    }

    /// For tests: waits until everything so far has been done.
    func settle() { queue.sync {} }

    private func write() {
        written = letters.now()
        status.beat = written
        letters.status = status
        Bell.ring(.toKeyboard)
    }

    private func startBeat() {
        guard beat == nil else { return }
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + Self.beatEvery, repeating: Self.beatEvery, leeway: .milliseconds(200))
        timer.setEventHandler { [weak self] in
            guard let self else { return }
            write()
            look()                                             // a ring may have been lost
            _ = letters.results()                              // texts that nobody fetched go
        }
        timer.resume()
        beat = timer
    }

    private func stopBeat() {
        beat?.cancel()
        beat = nil
    }

    private func look() {
        guard let take else { return }
        let batch = letters.takeCommands()
        let cancelled = Set(batch.filter { $0.kind == .cancel }.map(\.recording))
        for command in batch where wanted(command, cancelled) {
            DispatchQueue.main.async { MainActor.assumeIsolated { take(command) } }
        }
    }

    private func wanted(_ command: Command, _ cancelled: Set<UUID>) -> Bool {
        func remember<T>(_ thing: T, in list: inout [T]) {
            list.append(thing)
            if list.count > 50 { list.removeFirst() }
        }
        if done.contains(command) { return false }
        remember(command, in: &done)
        let id = command.recording
        if command.kind == .start {
            if begun.contains(id) || over.contains(id) || cancelled.contains(id) { return false }
            remember(id, in: &begun)
        } else if command.kind != .retry {
            remember(id, in: &over)
        }
        return true
    }
}
