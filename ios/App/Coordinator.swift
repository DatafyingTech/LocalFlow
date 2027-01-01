import Combine
import UIKit

/// One finished dictation on the main screen. The text is only in memory: it goes when the app does.
struct Said: Identifiable, Equatable {
    let id: UUID
    let text: String
    let made: Date
    /// It went into a field of this app, so nobody has to report that it arrived.
    var here = false
}

/// Shows what the dot shows outside the app: Live Activity, Dynamic Island and Control Center.
@MainActor
protocol Outside: AnyObject {
    func show(_ state: DotState, until: Date?)
    func end()
}

/// Owns the microphone session and the recording, takes what the keyboard asks for and tells it how things are.
/// What OverlayService is on Android, without the window.
@MainActor
final class Coordinator: ObservableObject {
    /// Sounds, as on Android.
    enum Cue { case hold, handsfree, sent, failed }
    /// A card on the main screen that the user has to see to first.
    enum Wish { case model, pc, microphone }

    static let longest = 20 * 60.0, shortest = 0.25, doneFor = 0.7, errorFor = 2.5, levelEvery = 0.08

    @Published private(set) var state = DotState.asleep
    @Published private(set) var level: Float = 0
    /// Why the red mark is there, "" when it is not.
    @Published private(set) var message = ""
    /// The microphone is ready for the keyboard.
    @Published private(set) var listening = false
    /// When that ends by itself.
    @Published private(set) var until: Date?
    @Published private(set) var said: [Said] = []
    @Published var wish: Wish?

    var toast: (String) -> Void = { _ in }
    var cue: (Cue) -> Void = { _ in }
    /// Asks iOS not to stop the app while something is written down; the result ends that.
    var keepAwake: () -> () -> Void = { {} }
    var now: () -> Date = Date.init
    /// Calls `tick` after so many seconds. Tests call it themselves.
    var later: (Double, @escaping @MainActor () -> Void) -> Void = { seconds, then in
        Task { @MainActor in
            try? await Task.sleep(for: .seconds(seconds))
            then()
        }
    }

    private struct Take {
        let id: UUID
        let audio: GrowingRecording
        var lineBreaks = true
        /// Where the text goes when it is not for the keyboard.
        var answer: ((Dictated) -> Void)?
        /// Why it did not get through.
        var why = ""
    }

    private let settings: AppSettings
    private let speech: Speech
    private let mic: Microphone
    private let mailbox: Mailbox
    private let outside: Outside?
    private var take: Take?
    /// On its way to text.
    private var writing: Take?
    /// It did not get through and is kept, so that it can be sent again.
    private var kept: Take?
    /// Will record as soon as the microphone is ready.
    private var starting: UUID?
    /// The one before: nil when nothing was delivered for it.
    private var previous: UUID??
    /// What the dot shows while nothing goes on: ready, or that the PC is still loading or paused.
    private var pc = DotState.ready
    /// Somebody else has the microphone, a call for example.
    private var away = false
    private var opening: Task<Bool, Never>?
    private var usedAt = Date.distantPast
    private var resetAt: Date?
    private var levelAt = Date.distantPast
    private var loudest: Float = 0
    private var ticking = false

    init(settings: AppSettings, speech: Speech, mic: Microphone, mailbox: Mailbox, outside: Outside? = nil) {
        self.settings = settings
        self.speech = speech
        self.mic = mic
        self.mailbox = mailbox
        self.outside = outside
        mic.events = { [weak self] in self?.heard($0) }
        mailbox.commands { [weak self] in self?.obey($0) }
        settings.listening = false
        outside?.end()                                       // whatever an app that was killed has left behind
        publish()
    }

    private var resting: DotState { listening && !away ? pc : .asleep }
    private func rest() { set(kept == nil ? resting : .error, message: kept?.why ?? "") }

    // ---------------------------------------------------------------- the session
    /// Gets the microphone ready and keeps it so. False when it could not; the user has been told why.
    @discardableResult
    func listen() async -> Bool {
        if listening && !away {
            use()
            return true
        }
        if let opening { return await opening.value }
        let task = Task { await open() }
        opening = task
        defer { opening = nil }
        return await task.value
    }

    private func open() async -> Bool {
        if mic.permission == .unasked { _ = await mic.ask() }
        guard mic.permission == .granted else {
            wish = .microphone
            fail("LocalFlow needs the microphone")
            return false
        }
        settings.listening = true
        outside?.show(.ready, until: nil)                    // before the microphone: iOS wants to see it first
        do { try mic.open() } catch {
            stopListening()
            fail("Microphone is busy or unavailable")
            return false
        }
        listening = true
        away = false
        use()
        speech.warm()
        rest()
        tickOn()
        return true
    }

    func stopListening() {
        if take != nil { cancel() }
        mic.close()
        listening = false
        away = false
        until = nil
        settings.listening = false
        if writing == nil { set(resting) }
        outside?.end()
    }

    /// The time until the microphone goes off starts again.
    func use() {
        usedAt = now()
        until = listening ? idle.map { usedAt.addingTimeInterval($0) } : nil
    }

    private var idle: TimeInterval? {
        #if DEBUG
        let minutes = UserDefaults.standard.double(forKey: "listenMinutes")
        if minutes > 0 { return minutes * 60 }
        #endif
        return settings.idle.seconds
    }

    private func tickOn() {
        guard !ticking else { return }
        ticking = true
        later(1) { [weak self] in
            self?.ticking = false
            self?.tick()
        }
    }

    /// Every second while there is something to look after.
    func tick() {
        if let resetAt, now() >= resetAt { set(resting) }
        if let take, take.audio.seconds >= Self.longest { finish(take.id) }
        if listening {
            mic.check()
            outside?.show(state, until: until)
            if take == nil && writing == nil, let until, now() >= until { stopListening() }
        }
        if listening || writing != nil || resetAt != nil {
            tickOn()
        }
    }

    /// What the PC says about itself.
    func pcSays(_ state: PcState) {
        let was = resting
        pc = switch state {
        case .ready: .ready
        case .loading: .loading
        case .paused: .paused
        }
        if self.state == was && resting != was { set(resting) }
    }

    // ---------------------------------------------------------------- commands
    private func obey(_ command: Command) {
        #if DEBUG
        Demo.note("\(command.kind.rawValue) arrived \(Int(1000 * Date().timeIntervalSince(command.sent))) ms after it was sent")
        #endif
        switch command.kind {
        case .start: start(command.recording, handsfree: command.handsfree)
        case .finish: finish(command.recording, lineBreaks: command.lineBreaks)
        case .cancel: cancel(command.recording)
        case .retry: retry(command.recording, lineBreaks: command.lineBreaks)
        }
    }

    /// `answer`: gets the text instead of the keyboard, for the dot on the app's own screen.
    func start(_ id: UUID, handsfree: Bool, answer: ((Dictated) -> Void)? = nil) {
        guard take == nil, writing == nil else { return }
        guard speech.available() else {
            // Nobody to write it down. Do not record; the card where that is set up is next.
            let needsPc = settings.place == .pc
            wish = needsPc ? .pc : .model
            fail(needsPc ? "LocalFlow is not connected to your PC yet" : "The speech model is not on this phone yet")
            return
        }
        guard listening && !away else {
            starting = id
            Task {
                let ready = await listen()
                guard starting == id else { return }         // let go or thrown away in the meantime
                starting = nil
                if ready { start(id, handsfree: handsfree, answer: answer) }
            }
            return
        }
        if let kept { speech.drop(kept.audio) }
        let audio = GrowingRecording(handsfree: handsfree, lastInsert: lastInsert)
        take = Take(id: id, audio: audio, answer: answer)
        mic.record(into: audio)
        speech.begin(audio)
        use()
        level = 0
        loudest = 0
        set(handsfree ? .handsfree : .listening)
        cue(handsfree ? .handsfree : .hold)
    }

    func finish(_ id: UUID, lineBreaks: Bool = true) {
        if starting == id { starting = nil }
        guard var ended = take, ended.id == id else { return }
        ended.lineBreaks = lineBreaks
        let take = ended
        self.take = nil
        writing = take
        set(.processing)
        let sleep = keepAwake()
        Task {
            await mic.stop()
            take.audio.close()
            #if DEBUG
            Demo.note(String(format: "%.2f s recorded", take.audio.seconds))
            Demo.keep(take.audio)
            #endif
            if take.audio.seconds < Self.shortest {
                speech.drop(take.audio)
                writing = nil
                deliver(Dictated(recording: id, text: "", empty: true), take)
                rest()
            } else {
                await write(take)
            }
            sleep()
        }
    }

    /// Throws the running recording away, or the one that is kept.
    func cancel(_ id: UUID? = nil) {
        if id == nil || starting == id { starting = nil }
        guard let gone = take ?? (writing == nil ? kept : nil), id == nil || gone.id == id else { return }
        mic.discard()
        gone.audio.close()
        speech.drop(gone.audio)
        if let kept, kept.id != gone.id { speech.drop(kept.audio) }
        take = nil
        kept = nil
        use()
        set(resting)
        cue(.failed)
    }

    func retry(_ id: UUID? = nil, lineBreaks: Bool = true) {
        guard take == nil, writing == nil, var back = kept, id == nil || back.id == id else { return }
        back.lineBreaks = lineBreaks
        let again = back
        toast("Sending your last recording again…")
        writing = again
        set(.processing)
        let sleep = keepAwake()
        Task {
            await write(again)
            sleep()
        }
    }

    // ---------------------------------------------------------------- the microphone
    private func heard(_ event: MicEvent) {
        switch event {
        case .level(let rms):
            guard take != nil else { return }
            loudest = max(loudest, DotArt.loudness(rms))
            guard now().timeIntervalSince(levelAt) >= Self.levelEvery else { return }
            levelAt = now()
            level = loudest
            loudest = 0
            publish()
        case .lost:
            away = true
            if let take {
                toast("The microphone stopped. Sending what it heard so far")
                finish(take.id)
            } else if writing == nil {
                set(resting)
            }
        case .back:
            away = false
            if state == .asleep { set(resting) }
        }
    }

    // ---------------------------------------------------------------- text
    private func write(_ take: Take) async {
        do {
            #if DEBUG
            if UserDefaults.standard.bool(forKey: "failNext") && !failedOnce {
                failedOnce = true
                throw SpeechError.noAnswer("The PC is offline or asleep")
            }
            #endif
            let result = try await speech.dictate(take.audio, lineBreaks: take.lineBreaks)
            speech.drop(take.audio)
            writing = nil
            kept = nil
            if result.incomplete { toast("Part of that could not be understood and is missing") }
            let empty = result.empty || result.text.isEmpty
            deliver(Dictated(recording: take.id, text: result.text, pressEnter: result.pressEnter && settings.pressEnter,
                             empty: empty, incomplete: result.incomplete, made: now()), take)
            previous = .some(empty ? nil : take.id)
            use()
            if empty { return set(resting) }
            settings.hasDictated = true
            said = Array(([Said(id: take.id, text: result.text, made: now(), here: take.answer != nil)] + said).prefix(15))
            pc = .ready                                      // whatever the PC said before, it works now
            set(.done, for: Self.doneFor)
            cue(.sent)
        } catch {
            previous = .some(nil)
            let problem = error as? SpeechError ?? .failed("Unexpected error")
            writing = nil
            // When sending it again may work, the audio stays until a retry or a new recording.
            kept = problem.retryable ? take : nil
            var why = problem.message
            if kept == nil { speech.drop(take.audio) } else if !why.contains("tap to retry") { why += ". Tap the dot to retry" }
            kept?.why = why
            use()
            fail(why)
            cue(.failed)
        }
    }

    #if DEBUG
    private var failedOnce = false
    #endif

    private func deliver(_ result: Dictated, _ take: Take) {
        if let answer = take.answer { answer(result) } else { mailbox.deliver(result) }
    }

    private var lastInsert: String? {
        guard let before = previous else { return nil }
        guard let id = before else { return "none" }
        if said.contains(where: { $0.id == id && $0.here }) { return "commit" }
        return mailbox.insertions.first { $0.recording == id }?.wire ?? "none"
    }

    func forgetSaid() { said = [] }

    // ---------------------------------------------------------------- how it is
    /// The red mark and a word about it. It stays for as long as there is a recording to send again.
    private func fail(_ why: String) {
        toast(why)
        set(.error, message: why, for: kept == nil ? Self.errorFor : nil)
    }

    /// Tapping the red mark: the reason once more, then away with it. A recording that is kept is sent again.
    func askWhy() {
        if kept != nil { return retry() }
        if !message.isEmpty { toast(message) }
        set(resting)
    }

    private func set(_ new: DotState, message: String = "", for seconds: Double? = nil) {
        state = new
        self.message = message
        if new != .listening && new != .handsfree { level = 0 }
        resetAt = seconds.map { now().addingTimeInterval($0) }
        if let seconds {
            later(seconds) { [weak self] in
                guard let self, let resetAt, now() >= resetAt.addingTimeInterval(-0.05) else { return }
                set(resting)
            }
        }
        publish()
        if listening { outside?.show(new, until: until) }
    }

    private func publish() {
        // The tick is a promise that the text is in the field, and only the keyboard can see that.
        mailbox.publish(Status(state: state == .done ? resting : state, beat: now(), recording: (take ?? writing ?? kept)?.id,
                               level: level, message: message))
    }
}
