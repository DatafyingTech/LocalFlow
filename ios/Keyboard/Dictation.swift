import Foundation

/// What a dictation needs of the text field and the iPhone around it.
@MainActor protocol DictationField: AnyObject {
    /// Which text field has the cursor; nil when iOS does not say.
    var id: UUID? { get }
    var takesLineBreaks: Bool { get }
    /// Types a text at the cursor. False when nothing showed that it arrived.
    func type(_ text: String) async -> Bool
    func enter()
    func openApp()
    func feel()
}

/// One dictation after the other, as the keyboard sees it: what a finger on the dot asks for, what the app says
/// about it, and where the text goes. The gestures and states are those of OverlayService.kt.
///
/// The text is typed once, and only into the field in which its recording was started. Anywhere else it is
/// offered, to be typed with a tap.
@MainActor final class Dictation {
    let census = Census("dictation")
    enum Access { case full, notAllowed, noLink }
    /// Where on the pill a finger is.
    enum Region { case cross, middle, tick }

    static let doneFor: TimeInterval = 0.7, errorFor: TimeInterval = 2.5, noteFor: TimeInterval = 6
    static let answerWithin: TimeInterval = 2.5, lostAfter: TimeInterval = 3

    private let box: KeyboardMailbox?
    private weak var field: DictationField?
    private let now: () -> Date
    var access = Access.full

    // ---------------------------------------------------------------- what to show
    private(set) var state = DotState.asleep
    private(set) var level: Float = 0
    /// A few words next to the dot, "" for none.
    private(set) var note = ""
    /// A text that waits for a tap.
    private(set) var offer: Dictated?
    /// The recording did not get through and is kept: it can be sent again.
    private(set) var canRetry = false
    var recording: Bool { state == .listening || state == .handsfree }
    var changed: () -> Void = {}

    // ---------------------------------------------------------------- what is going on
    private enum Phase: Equatable { case idle, starting, recording, writing, typing, failed }
    private var phase = Phase.idle
    private var mine: UUID?
    private var home: UUID?                                    // the field it belongs to
    private var handsfree = true
    private var since = Date.distantPast                       // when the phase began
    private var heardOf = Date.distantPast                     // when the app last spoke of this recording
    private var over: [UUID] = []                              // what the app may still show, though it has ended here
    private var visible = false
    private var flash: (state: DotState, until: Date)?
    private var said: (text: String, until: Date)?
    private var again: Dictated?                               // typed, but nobody saw it arrive

    init(box: KeyboardMailbox?, field: DictationField, now: @escaping () -> Date = { Date() }) {
        self.box = box
        self.field = field
        self.now = now
    }

    func appear() {
        visible = true
        if access == .full { box?.wasSeen() }
        look()
    }

    func disappear() {
        visible = false
        if phase == .starting || phase == .recording, !handsfree { finish() }      // the finger is gone too
    }

    // ---------------------------------------------------------------- the finger
    func tap(_ region: Region = .middle) {
        guard access == .full else { return }
        switch state {
        case .asleep: field?.openApp()
        case .ready, .loading, .paused, .done: start(handsfree: true)
        case .handsfree, .listening: if region == .cross { discard() } else { finish() }
        case .error: if canRetry { retry() } else { start(handsfree: true) }
        case .processing: break
        }
    }

    /// The finger rests on the dot: push-to-talk. False when nothing can be recorded now.
    func hold() -> Bool {
        guard access == .full, !recording, state != .processing, state != .asleep else { return false }
        start(handsfree: false)
        return true
    }

    func letGo(_ region: Region) {
        guard phase == .starting || phase == .recording, !handsfree else { return }
        if region == .cross { discard() } else { finish() }
    }

    private func start(handsfree: Bool) {
        let id = UUID()
        (mine, home, self.handsfree) = (id, field?.id, handsfree)
        box?.origin = Letters.Origin(recording: id, field: home, at: now())
        send(.start, id)
        (flash, said, again) = (nil, nil, nil)
        go(.starting)
        field?.feel()
        look()
    }

    func finish() {
        guard let id = takeOver() else { return }
        send(.finish, id)
        go(.writing)
        field?.feel()
        look()
    }

    func discard() {
        guard let id = takeOver() else { return }
        send(.cancel, id)
        forget()
        field?.feel()
        look()
    }

    private func retry() {
        guard let id = takeOver() else { return }
        home = field?.id                                       // it goes to the field that is focused now
        box?.origin = Letters.Origin(recording: id, field: home, at: now())
        send(.retry, id)
        said = nil
        go(.writing)
        field?.feel()
        look()
    }

    /// Types the text that is offered, here.
    func insertOffer() {
        guard phase == .idle || phase == .failed, let wanted = offer else { return }
        let text = again?.recording == wanted.recording ? again : box?.take(wanted.recording)
        again = nil
        said = nil
        guard let text else { return look() }                  // another keyboard was faster, or it is too old
        type(text)
    }

    /// Nobody wants what is offered, or the recording that is kept.
    func dismiss() {
        if canRetry { return discard() }
        if let offer {
            end(offer.recording)
            if again?.recording == offer.recording { again = nil } else { _ = box?.take(offer.recording) }
        }
        said = nil
        look()
    }

    // ---------------------------------------------------------------- the app
    /// The recording that a button is about. One that was started elsewhere (the Action button, a keyboard that
    /// iOS has ended) becomes this keyboard's.
    private func takeOver() -> UUID? {
        if let mine { return mine }
        guard let id = box?.status?.recording else { return nil }
        let origin = box?.origin
        mine = id
        home = origin?.recording == id ? origin?.field : field?.id
        if origin?.recording != id { box?.origin = Letters.Origin(recording: id, field: home, at: now()) }
        return id
    }

    private func send(_ kind: Command.Kind, _ id: UUID) {
        box?.send(Command(kind: kind, recording: id, handsfree: handsfree, lineBreaks: field?.takesLineBreaks ?? true, sent: now()))
    }

    private func go(_ next: Phase) {
        phase = next
        since = now()
        heardOf = since
    }

    private func end(_ id: UUID) {
        over.append(id)
        if over.count > 20 { over.removeFirst() }
    }

    /// This recording is over for the keyboard, whatever the app still says about it.
    private func forget() {
        if let mine { end(mine) }
        mine = nil
        home = nil
        go(.idle)
    }

    /// Looks into the mailbox and works out what to show. Called when the bell rings, and from time to time.
    func look() {
        defer { changed() }
        guard access == .full, let box else {
            (state, level, offer, canRetry) = (.asleep, 0, nil, false)
            note = access == .notAllowed ? Self.askForAccess : Self.noLink
            return
        }
        let status = box.status ?? Status()
        let alive = status.alive(now())
        let texts = box.waiting()
        if phase == .idle, visible { resume(status, alive, texts) }
        if let mine, phase != .typing, phase != .idle { follow(mine, status, alive, texts) }
        show(status, alive, texts)
    }

    /// A keyboard that iOS has started again goes on where the last one stopped.
    private func resume(_ status: Status, _ alive: Bool, _ texts: [Dictated]) {
        guard let origin = box?.origin, !over.contains(origin.recording) else { return }
        if texts.contains(where: { $0.recording == origin.recording }) {
            guard let here = field?.id, here == origin.field else { return }
            (mine, home) = (origin.recording, origin.field)
            go(.writing)
        } else if alive, status.recording == origin.recording {
            (mine, home, handsfree) = (origin.recording, origin.field, true)
            go(status.state == .error ? .failed : status.state == .processing ? .writing : .recording)
        }
    }

    private func follow(_ id: UUID, _ status: Status, _ alive: Bool, _ texts: [Dictated]) {
        if let text = texts.first(where: { $0.recording == id }) {
            guard visible else { return }
            if text.text.isEmpty || text.empty {
                _ = box?.take(id)
                if text.incomplete { say(Self.partMissing) }
                box?.origin = nil
                return forget()
            }
            guard let here = field?.id, here == home else {    // another field: it is offered there
                mine = nil
                return go(.idle)
            }
            if let text = box?.take(id) { type(text) } else { forget() }
            return
        }
        let waited = now().timeIntervalSince(since)
        if alive, status.recording == id {
            heardOf = now()
            switch status.state {
            case .error:
                // What it said about the last attempt does not count for this one.
                if phase == .recording || phase == .failed || waited > 0.6 { phase = .failed }
            case .processing: if phase != .writing { go(.writing) }
            case .listening, .handsfree: if phase == .starting || phase == .failed { phase = .recording }
            default: break
            }
            return
        }
        if alive, status.state == .error, status.recording == nil, waited > 0.4 {
            return fail(status.message)
        }
        if phase == .starting, waited > Self.answerWithin {
            send(.cancel, id)
            return fail(Self.noAnswer)
        }
        if !alive, waited > 1 { return fail(Self.closed) }
        if phase != .starting, now().timeIntervalSince(heardOf) > Self.lostAfter { fail(Self.lost) }
    }

    /// iOS did not open the app from here.
    func doorStuck() {
        guard state == .asleep else { return }
        say(Self.stuck)
        look()
    }

    private func fail(_ message: String) {
        forget()
        flash = (.error, now() + Self.errorFor)
        say(message)
        field?.feel()
    }

    private func say(_ text: String) { said = (text, now() + Self.noteFor) }

    // ---------------------------------------------------------------- typing
    private func type(_ result: Dictated) {
        let target = field?.id
        mine = result.recording
        go(.typing)
        Task {
            let arrived = await field?.type(result.text) ?? false
            if result.pressEnter, field?.id == target { field?.enter() }
            box?.origin = nil
            forget()
            box?.wasTyped(result.recording, confirmed: arrived)
            if arrived {
                flash = (.done, now() + Self.doneFor)
                if result.incomplete { say(Self.partMissing) }
            } else {                                           // most likely it is there, but the tick is a promise
                again = result
                say(Self.unseen)
            }
            field?.feel()
            look()
        }
    }

    // ---------------------------------------------------------------- the picture
    private func show(_ status: Status, _ alive: Bool, _ texts: [Dictated]) {
        if let f = flash, f.until <= now() { flash = nil }
        if let s = said, s.until <= now(), again == nil { said = nil }
        if let old = again, abs(now().timeIntervalSince(old.made)) > Letters.resultsLive { again = nil }

        // A recording with its text here is over as well, though the app may not have said so yet.
        let known = status.recording.map { id in over.contains(id) || texts.contains { $0.recording == id } } ?? false
        canRetry = false
        switch phase {
        case .starting, .recording: state = handsfree ? .handsfree : .listening
        case .writing, .typing: state = .processing
        case .failed: (state, canRetry) = (.error, true)
        case .idle:
            if let flash { state = flash.state }
            else if !alive { state = .asleep }
            else if known || status.state == .done { state = .ready }
            else {
                state = status.state
                canRetry = state == .error && status.recording != nil
            }
        }
        level = alive && recording ? status.level : 0

        // Next to a sentence about something else the button would be misunderstood.
        let elsewhere = said != nil && again == nil || state == .error
        offer = phase == .idle && !elsewhere ? again ?? texts.last { !$0.text.isEmpty && $0.recording != mine } : nil
        if let said { note = said.text }
        else if state == .error { note = canRetry ? Self.withRetry(status.message) : status.message }
        else if offer != nil { note = "" }
        else if state == .asleep { note = Self.asleep }
        else if state == .ready, !status.message.isEmpty, !known { note = status.message }
        else if state == .ready, !known, (box?.typed ?? 0) < 3 { note = Self.howTo }
        else { note = "" }
    }

    static func withRetry(_ why: String) -> String {
        why.isEmpty ? "That did not work. Tap the dot to retry" : why.contains("retry") ? why : why + ". Tap the dot to retry"
    }

    static let askForAccess = "To dictate: Settings › Apps › LocalFlow › Keyboards › Allow Full Access"
    static let noLink = "The keyboard cannot reach the app. Open LocalFlow to see why"
    static let howTo = "Tap the dot and talk, or hold it while you talk"
    static let asleep = "Tap the dot to open LocalFlow, then come back here"
    static let stuck = "Open LocalFlow from the Home Screen, then come back here"
    static let noAnswer = "LocalFlow does not answer. Open it once"
    static let closed = "LocalFlow was closed. Tap the dot to open it"
    static let lost = "That recording was lost. Please say it again"
    static let partMissing = "Part of that could not be understood and is missing"
    static let unseen = "Is the text missing or cut off? Insert it again"
}
