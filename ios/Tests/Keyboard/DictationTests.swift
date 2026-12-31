import XCTest

@MainActor final class DictationTests: XCTestCase {
    /// A text field and an app, both under the test's control.
    private final class Desk: DictationField {
        var id: UUID? = UUID()
        var takesLineBreaks = true
        var typed: [String] = [], entered = 0, opened = 0, arrives = true
        func type(_ text: String) async -> Bool {
            typed.append(text)
            return arrives
        }
        func enter() async { entered += 1 }
        func openApp() { opened += 1 }
        func feel() {}
    }

    private var folder: URL!, store: FileStore!, letters: Letters!
    private var time = Date()
    private var desk: Desk!, keys: Dictation!

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        store = FileStore(folder)
        time = Date()
        letters = Letters(store: store, now: { [unowned self] in time })
        desk = Desk()
        keys = keyboard()
        say(.ready)
        keys.appear()
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: folder) }

    private func keyboard() -> Dictation {
        Dictation(box: KeyboardMailbox(store: store, now: { [unowned self] in time }), field: desk, now: { [unowned self] in time })
    }

    private func say(_ state: DotState, _ id: UUID? = nil, _ message: String = "") {
        letters.status = Status(state: state, beat: time, recording: id, message: message)
    }

    private func deliver(_ id: UUID, _ text: String, enter: Bool = false, incomplete: Bool = false) {
        letters.put(Dictated(recording: id, text: text, pressEnter: enter, empty: text.isEmpty, incomplete: incomplete, made: time))
    }

    /// Lets the typing finish.
    private func settle() async {
        for _ in 0..<20 { await Task.yield() }
        try? await Task.sleep(nanoseconds: 20_000_000)
    }

    /// Taps the dot and lets the app begin; the recording's id.
    private func begin() -> UUID {
        keys.tap()
        let id = letters.takeCommands().last { $0.kind == .start }!.recording
        say(.handsfree, id)
        keys.look()
        return id
    }

    func testTapTalkTapAndTheTextIsTypedOnce() async {
        XCTAssertEqual(keys.state, .ready)
        keys.tap()
        XCTAssertEqual(keys.state, .handsfree)                  // at once, not only when the app has answered
        let start = letters.takeCommands()
        XCTAssertEqual(start.map(\.kind), [.start])
        XCTAssertTrue(start[0].handsfree)
        let id = start[0].recording
        say(.handsfree, id)
        keys.look()
        keys.tap(.tick)
        XCTAssertEqual(keys.state, .processing)
        XCTAssertEqual(letters.takeCommands().map(\.recording), [id])
        deliver(id, "Hello.")
        keys.look()
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
        XCTAssertEqual(keys.state, .done)
        XCTAssertEqual(letters.insertions, [Letters.Insertion(recording: id, at: time, confirmed: true)])
        XCTAssertTrue(letters.results().isEmpty)
        time += 1
        say(.ready)
        keys.look()
        XCTAssertEqual(keys.state, .ready)
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testHoldIsPushToTalkAndTheCrossThrowsAway() {
        XCTAssertTrue(keys.hold())
        XCTAssertEqual(keys.state, .listening)
        let start = letters.takeCommands()
        XCTAssertFalse(start[0].handsfree)
        keys.letGo(.middle)
        XCTAssertEqual(letters.takeCommands().map(\.kind), [.finish])
        deliver(start[0].recording, "")                         // nothing was said
        keys.look()
        XCTAssertEqual(keys.state, .ready)

        XCTAssertTrue(keys.hold())
        let id = letters.takeCommands()[0].recording
        say(.listening, id)
        keys.look()
        keys.letGo(.cross)
        XCTAssertEqual(letters.takeCommands().map(\.kind), [.cancel])
        XCTAssertEqual(keys.state, .ready)                      // though the app has not noticed yet
        keys.look()
        XCTAssertEqual(keys.state, .ready)
    }

    func testTheCrossEndsHandsFreeToo() {
        _ = begin()
        keys.tap(.cross)
        XCTAssertEqual(letters.takeCommands().map(\.kind), [.cancel])
        XCTAssertEqual(keys.state, .ready)
    }

    func testATextNeverGoesIntoAnotherField() async {
        let id = begin()
        keys.tap(.tick)
        let first = desk.id
        desk.id = UUID()
        deliver(id, "A secret.")
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, [])
        XCTAssertEqual(keys.offer?.text, "A secret.")
        keys.look()
        XCTAssertEqual(keys.offer?.text, "A secret.")
        XCTAssertEqual(keys.state, .ready)
        keys.insertOffer()                                      // unless the user asks for it
        await settle()
        XCTAssertEqual(desk.typed, ["A secret."])
        XCTAssertNil(keys.offer)
        XCTAssertNotEqual(desk.id, first)
    }

    func testBackInTheFieldItIsTypedByItself() async {
        let id = begin()
        keys.tap(.tick)
        let first = desk.id
        desk.id = UUID()
        deliver(id, "Hello.")
        keys.look()
        desk.id = first
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testAnOfferCanBeThrownAwayAndGoesByItself() {
        let id = begin()
        keys.tap(.tick)
        desk.id = UUID()
        deliver(id, "Hello.")
        keys.look()
        keys.dismiss()
        XCTAssertNil(keys.offer)
        XCTAssertTrue(letters.results().isEmpty)
        let other = UUID()
        deliver(other, "From the Action button")
        keys.look()
        XCTAssertEqual(keys.offer?.recording, other)
        time += 301
        say(.ready)
        keys.look()
        XCTAssertNil(keys.offer)
    }

    func testAKeyboardThatIOSStartedAgainGoesOn() async {
        let id = begin()
        keys = keyboard()
        keys.appear()
        XCTAssertEqual(keys.state, .handsfree)
        keys.tap(.tick)
        XCTAssertEqual(letters.takeCommands().map(\.recording), [id])
        keys = keyboard()
        deliver(id, "Hello.")
        keys.appear()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testAHiddenKeyboardDoesNotType() async {
        let id = begin()
        keys.tap(.tick)
        keys.disappear()
        deliver(id, "Hello.")
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, [])
        keys.appear()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testTwoKeyboardsTypeATextOnce() async {
        let id = begin()
        keys.tap(.tick)
        let other = keyboard()
        other.appear()
        deliver(id, "Hello.")
        other.look()
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testARecordingFromElsewhereCanBeFinishedHere() async {
        let id = UUID()
        say(.handsfree, id)
        keys.look()
        XCTAssertTrue(keys.recording)
        keys.tap(.tick)
        XCTAssertEqual(letters.takeCommands().map(\.recording), [id])
        deliver(id, "Hello.")
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testAsleepATapOpensTheApp() {
        say(.asleep)
        keys.look()
        XCTAssertEqual(keys.state, .asleep)
        XCTAssertFalse(keys.hold())
        keys.tap()
        XCTAssertEqual(desk.opened, 1)
        XCTAssertTrue(letters.takeCommands().isEmpty)
    }

    func testAnAppThatDoesNotAnswer() {
        keys.tap()
        let id = letters.takeCommands()[0].recording
        time += 3
        say(.ready)
        keys.look()
        XCTAssertEqual(keys.state, .error)
        XCTAssertEqual(keys.note, Dictation.noAnswer)
        XCTAssertEqual(letters.takeCommands(), [Command(kind: .cancel, recording: id, handsfree: true, sent: time)])
        time += 3
        say(.ready)
        keys.look()
        XCTAssertEqual(keys.state, .ready)
    }

    func testAnAppThatIsKilledWhileItRecords() {
        _ = begin()
        time += 6
        keys.look()
        XCTAssertEqual(keys.state, .error)
        XCTAssertEqual(keys.note, Dictation.closed)
        time += 7
        keys.look()
        XCTAssertEqual(keys.state, .asleep)
    }

    func testAnAppThatWasStartedAgainKnowsNothingOfTheRecording() {
        _ = begin()
        keys.tap(.tick)
        for _ in 0..<4 {
            time += 1
            say(.ready)
            keys.look()
        }
        XCTAssertEqual(keys.note, Dictation.lost)
        XCTAssertEqual(keys.state, .error)
    }

    func testRetry() async {
        let id = begin()
        keys.tap(.tick)
        say(.processing, id)
        keys.look()
        time += 1
        say(.error, id, "The PC is offline or asleep")
        keys.look()
        XCTAssertEqual(keys.state, .error)
        XCTAssertTrue(keys.canRetry)
        XCTAssertEqual(keys.note, "The PC is offline or asleep. Tap the dot to retry")
        time += 60
        say(.error, id, "The PC is offline or asleep")
        keys.look()
        XCTAssertTrue(keys.canRetry)                            // it stays for as long as the recording does
        _ = letters.takeCommands()
        desk.takesLineBreaks = false
        keys.tap()
        XCTAssertEqual(keys.state, .processing)
        let retry = letters.takeCommands()
        XCTAssertEqual(retry.map(\.kind), [.retry])
        XCTAssertFalse(retry[0].lineBreaks)
        time += 0.2
        keys.look()                                             // the app has not come to it yet
        XCTAssertEqual(keys.state, .processing)
        say(.processing, id)
        keys.look()
        deliver(id, "Hello.")
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testAMicrophoneThatDoesNotStart() {
        keys.tap()
        time += 0.5
        say(.error, nil, "Microphone is busy or unavailable")
        keys.look()
        XCTAssertEqual(keys.state, .error)
        XCTAssertFalse(keys.canRetry)
        XCTAssertEqual(keys.note, "Microphone is busy or unavailable")
    }

    func testEnterIsPressedOnceAndOnlyWhenAsked() async {
        var id = begin()
        keys.tap(.tick)
        deliver(id, "Hello.", enter: true)
        keys.look()
        await settle()
        XCTAssertEqual(desk.entered, 1)
        time += 1
        say(.ready)
        keys.look()
        id = begin()
        keys.tap(.tick)
        deliver(id, "Bye.")
        keys.look()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello.", "Bye."])
        XCTAssertEqual(desk.entered, 1)
    }

    func testNoTickWhenNobodySawTheTextArrive() async {
        desk.arrives = false
        let id = begin()
        keys.tap(.tick)
        deliver(id, "Hello.")
        keys.look()
        await settle()
        XCTAssertNotEqual(keys.state, .done)
        XCTAssertEqual(keys.offer?.text, "Hello.")
        XCTAssertEqual(keys.note, Dictation.unseen)
        XCTAssertEqual(letters.insertions.map(\.wire), ["unconfirmed"])
        desk.arrives = true
        keys.insertOffer()
        await settle()
        XCTAssertEqual(desk.typed, ["Hello.", "Hello."])
        XCTAssertEqual(letters.insertions.map(\.wire), ["commit"])
        XCTAssertNil(keys.offer)
    }

    func testAPartIsMissing() async {
        let id = begin()
        keys.tap(.tick)
        deliver(id, "Hello.", incomplete: true)
        keys.look()
        await settle()
        XCTAssertEqual(keys.note, Dictation.partMissing)
        XCTAssertEqual(desk.typed, ["Hello."])
    }

    func testWithoutFullAccessItSaysHowToSwitchItOn() {
        keys = Dictation(box: nil, field: desk, now: { [unowned self] in time })
        keys.access = .notAllowed
        keys.appear()
        XCTAssertEqual(keys.note, Dictation.askForAccess)
        keys.tap()
        XCTAssertFalse(keys.hold())
        XCTAssertEqual(desk.opened, 0)
    }
}
