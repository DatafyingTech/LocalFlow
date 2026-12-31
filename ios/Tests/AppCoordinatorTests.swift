import XCTest
@testable import LocalFlow

@MainActor
private final class TestMicrophone: Microphone {
    var events: (@MainActor (MicEvent) -> Void)?
    var permission = MicPermission.granted
    var allows = true, breaks = false, isOpen = false
    var recording: GrowingRecording?
    func ask() async -> Bool {
        permission = allows ? .granted : .denied
        return allows
    }
    func open() throws {
        if breaks { throw PhoneMicrophone.Unavailable() }
        isOpen = true
    }
    func close() { isOpen = false; recording = nil }
    func record(into recording: GrowingRecording) { self.recording = recording }
    func stop() async { recording = nil }
    func discard() { recording = nil }
    func check() {}

    func hear(seconds: Double) {
        let samples = [Int16](repeating: 1000, count: Int(seconds * 16_000))
        samples.withUnsafeBufferPointer { recording?.add($0) }
        events?(.level(0.03))
    }
}

private final class TestSpeech: Speech, @unchecked Sendable {
    var ready = true, answer: Result<Dictation, SpeechError> = .success(Dictation(text: "Hello.", raw: "hello", empty: false))
    var begun = 0, dropped = 0, asked = 0, bytes = 0, breaks: [Bool] = [], before: [String?] = []
    func available() -> Bool { ready }
    func warm() {}
    func begin(_ recording: Recording) { begun += 1; before.append((recording as? GrowingRecording)?.lastInsert) }
    func drop(_ recording: Recording) { dropped += 1 }
    func close() {}
    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation {
        asked += 1
        breaks.append(lineBreaks)
        bytes = recording.since(0).count
        return try answer.get()
    }
}

@MainActor
private final class TestOutside: Outside {
    var states: [DotState] = [], ended = 0
    func show(_ state: DotState, until: Date?) { states.append(state) }
    func end() { ended += 1 }
}

@MainActor
final class AppCoordinatorTests: XCTestCase {
    private var mic = TestMicrophone(), speech = TestSpeech(), mailbox = MemoryMailbox(), outside = TestOutside()
    private var settings: AppSettings!, coordinator: Coordinator!
    private var clock = Date(timeIntervalSince1970: 1_000_000)
    private var toasts: [String] = []

    override func setUp() async throws {
        let store = UserDefaults(suiteName: "coordinator-test")!
        store.removePersistentDomain(forName: "coordinator-test")
        settings = AppSettings(store: store, keychain: Keychain(service: "coordinator-test"))
        coordinator = Coordinator(settings: settings, speech: speech, mic: mic, mailbox: mailbox, outside: outside)
        coordinator.now = { [unowned self] in clock }
        coordinator.later = { _, _ in }                       // the tests call tick() themselves
        coordinator.toast = { [unowned self] in toasts.append($0) }
    }

    private func pass(_ seconds: Double) {
        clock += seconds
        coordinator.tick()
    }

    private func wait(for state: DotState, _ line: UInt = #line) async {
        for _ in 0 ..< 200 where coordinator.state != state { try? await Task.sleep(for: .milliseconds(10)) }
        XCTAssertEqual(coordinator.state, state, line: line)
    }

    private func dictate(_ id: UUID = UUID(), handsfree: Bool = false, seconds: Double = 1) {
        mailbox.send(Command(kind: .start, recording: id, handsfree: handsfree))
        mic.hear(seconds: seconds)
        mailbox.send(Command(kind: .finish, recording: id, lineBreaks: false))
    }

    func testADictationFromTheKeyboard() async {
        XCTAssertEqual(mailbox.statuses.last?.state, .asleep, "a new app says at once that it does not listen")
        await coordinator.listen()
        XCTAssertEqual(coordinator.state, .ready)
        let id = UUID()
        mailbox.send(Command(kind: .start, recording: id, handsfree: true))
        XCTAssertEqual(coordinator.state, .handsfree)
        XCTAssertEqual(mailbox.statuses.last?.recording, id)
        mic.hear(seconds: 2)
        XCTAssertGreaterThan(mailbox.statuses.last?.level ?? 0, 0.5)
        mailbox.send(Command(kind: .finish, recording: id, lineBreaks: false))
        XCTAssertEqual(coordinator.state, .processing)
        await wait(for: .done)
        XCTAssertEqual(mailbox.results.map(\.text), ["Hello."])
        XCTAssertEqual(mailbox.results.first?.recording, id)
        XCTAssertEqual(speech.bytes, 64_000)
        XCTAssertEqual(speech.breaks, [false])
        XCTAssertEqual(mailbox.statuses.last?.state, .ready, "the tick is the keyboard's to show")
        pass(0.8)
        XCTAssertEqual(coordinator.state, .ready)
        XCTAssertEqual(coordinator.said.map(\.text), ["Hello."])
    }

    func testNothingIsKeptOutsideADictation() async {
        await coordinator.listen()
        mic.hear(seconds: 5)
        XCTAssertNil(mic.recording)
        XCTAssertEqual(speech.begun, 0)
        dictate()
        await wait(for: .done)
        XCTAssertNil(mic.recording)
        XCTAssertEqual(speech.bytes, 32_000)
    }

    func testTheMicrophoneGoesOffAfterTheChosenTime() async {
        settings.idle = .fiveMinutes
        await coordinator.listen()
        pass(200)
        dictate()
        await wait(for: .done)
        pass(299)
        XCTAssertTrue(mic.isOpen, "the time starts again with every dictation")
        pass(2)
        XCTAssertFalse(mic.isOpen)
        XCTAssertEqual(mailbox.statuses.last?.state, .asleep)
        XCTAssertFalse(settings.listening)
        XCTAssertGreaterThan(outside.ended, 0)
    }

    func testItNeverGoesOffInTheMiddleOrWhenItShouldStayOn() async {
        settings.idle = .fiveMinutes
        await coordinator.listen()
        let id = UUID()
        coordinator.start(id, handsfree: true)
        pass(600)
        XCTAssertEqual(coordinator.state, .handsfree)
        coordinator.cancel(id)
        settings.idle = .never
        coordinator.use()
        pass(100_000)
        XCTAssertTrue(mic.isOpen)
        XCTAssertNil(coordinator.until)
    }

    func testAFailedRecordingIsKeptAndSentAgain() async {
        speech.answer = .failure(.noAnswer("The PC is offline or asleep"))
        await coordinator.listen()
        let id = UUID()
        dictate(id)
        await wait(for: .error)
        XCTAssertEqual(mailbox.statuses.last?.recording, id)
        XCTAssertEqual(mailbox.statuses.last?.message, "The PC is offline or asleep. Tap the dot to retry")
        pass(60)
        XCTAssertEqual(coordinator.state, .error, "the mark stays while a recording is kept")
        speech.answer = .success(Dictation(text: "At last.", empty: false))
        mailbox.send(Command(kind: .retry, recording: id))
        await wait(for: .done)
        XCTAssertEqual(mailbox.results.last?.text, "At last.")
        XCTAssertEqual(speech.bytes, 32_000)
    }

    func testAKeptRecordingOutlastsTheSessionButNotACancel() async {
        speech.answer = .failure(.busy)
        await coordinator.listen()
        dictate()
        await wait(for: .error)
        coordinator.stopListening()
        await coordinator.listen()
        XCTAssertEqual(coordinator.state, .error)
        XCTAssertEqual(coordinator.message, "PC busy, tap to retry")
        coordinator.cancel()
        XCTAssertEqual(coordinator.state, .ready)
        XCTAssertNil(mailbox.statuses.last?.recording)
    }

    func testWhatCannotWorkLaterIsNotKept() async {
        speech.answer = .failure(.notUnderstood)
        await coordinator.listen()
        dictate()
        await wait(for: .error)
        XCTAssertNil(mailbox.statuses.last?.recording)
        pass(2.6)
        XCTAssertEqual(coordinator.state, .ready)
    }

    func testAnAccidentalTapSendsNothing() async {
        await coordinator.listen()
        dictate(seconds: 0.1)
        await wait(for: .ready)
        XCTAssertEqual(speech.asked, 0)
        XCTAssertEqual(mailbox.results.last?.empty, true)
    }

    func testCancelThrowsTheRecordingAway() async {
        await coordinator.listen()
        let id = UUID()
        coordinator.start(id, handsfree: true)
        mic.hear(seconds: 3)
        mailbox.send(Command(kind: .cancel, recording: UUID()))
        XCTAssertEqual(coordinator.state, .handsfree, "that was about another recording")
        mailbox.send(Command(kind: .cancel, recording: id))
        XCTAssertEqual(coordinator.state, .ready)
        XCTAssertEqual(speech.asked, 0)
        XCTAssertEqual(speech.dropped, 1)
    }

    func testASecondStartDoesNotEndTheFirstRecording() async {
        await coordinator.listen()
        let id = UUID()
        coordinator.start(id, handsfree: true)
        mailbox.send(Command(kind: .start, recording: UUID()))
        XCTAssertEqual(mailbox.statuses.last?.recording, id)
    }

    func testWithoutAModelItSaysSoInsteadOfRecording() async {
        speech.ready = false
        await coordinator.listen()
        mailbox.send(Command(kind: .start, recording: UUID()))
        XCTAssertEqual(coordinator.state, .error)
        XCTAssertEqual(coordinator.wish, .model)
        XCTAssertNil(mailbox.statuses.last?.recording)
        settings.place = .pc
        pass(3)
        mailbox.send(Command(kind: .start, recording: UUID()))
        XCTAssertEqual(coordinator.message, "LocalFlow is not connected to your PC yet")
        XCTAssertEqual(coordinator.wish, .pc)
    }

    func testADeniedOrBusyMicrophone() async {
        mic.permission = .unasked
        mic.allows = false
        var ready = await coordinator.listen()
        XCTAssertFalse(ready)
        XCTAssertEqual(coordinator.wish, .microphone)
        mic.permission = .granted
        mic.breaks = true
        ready = await coordinator.listen()
        XCTAssertFalse(ready)
        XCTAssertEqual(coordinator.message, "Microphone is busy or unavailable")
        XCTAssertFalse(settings.listening)
        pass(3)
        XCTAssertEqual(coordinator.state, .asleep)
    }

    func testACallSendsWhatWasHeardAndItGoesOnAfterwards() async {
        await coordinator.listen()
        let id = UUID()
        coordinator.start(id, handsfree: true) { _ in }
        mic.hear(seconds: 2)
        mic.events?(.lost)
        await wait(for: .done)
        XCTAssertTrue(toasts.contains("The microphone stopped. Sending what it heard so far"))
        pass(1)
        XCTAssertEqual(mailbox.statuses.last?.state, .asleep, "a tap on the dot has to open the app now")
        mic.events?(.back)
        XCTAssertEqual(coordinator.state, .ready)
    }

    func testTheLongestRecordingEndsByItself() async {
        await coordinator.listen()
        coordinator.start(UUID(), handsfree: true)
        mic.hear(seconds: Coordinator.longest)
        pass(1)
        await wait(for: .done)
    }

    func testLettingGoBeforeTheMicrophoneIsReadyRecordsNothing() async {
        mic.permission = .unasked
        let id = UUID()
        coordinator.start(id, handsfree: false)
        coordinator.finish(id)
        await wait(for: .ready)
        try? await Task.sleep(for: .milliseconds(50))
        XCTAssertEqual(coordinator.state, .ready)
        XCTAssertNil(mic.recording)
    }

    func testThePcHearsHowTheTextBeforeWasDelivered() async {
        await coordinator.listen()
        let first = UUID()
        dictate(first)
        await wait(for: .done)
        mailbox.insertions = [Letters.Insertion(recording: first, at: clock, confirmed: false)]
        pass(1)
        dictate()
        await wait(for: .done)
        mailbox.insertions = [Letters.Insertion(recording: coordinator.said[0].id, at: clock, confirmed: true)]
        pass(1)
        speech.answer = .success(Dictation())
        dictate()
        await wait(for: .ready)
        dictate()
        await wait(for: .ready)
        XCTAssertEqual(speech.before, [nil, "unconfirmed", "commit", "none"])
    }

    func testPressEnterCanBeSwitchedOff() async {
        speech.answer = .success(Dictation(text: "Send it.", pressEnter: true, empty: false))
        await coordinator.listen()
        dictate()
        await wait(for: .done)
        XCTAssertEqual(mailbox.results.last?.pressEnter, true)
        settings.pressEnter = false
        pass(1)
        dictate()
        await wait(for: .done)
        XCTAssertEqual(mailbox.results.last?.pressEnter, false)
    }

    func testThePcThatIsLoadingShowsOnTheRestingDot() async {
        await coordinator.listen()
        coordinator.pcSays(.loading)
        XCTAssertEqual(coordinator.state, .loading)
        coordinator.pcSays(.paused)
        XCTAssertEqual(coordinator.state, .paused)
        coordinator.pcSays(.ready)
        XCTAssertEqual(coordinator.state, .ready)
    }
}
