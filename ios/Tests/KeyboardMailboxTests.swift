import XCTest
@testable import LocalFlow

final class KeyboardMailboxTests: XCTestCase {
    private var folder: URL!
    private var time = Date()

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        time = Date()
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    private func store() -> FileStore { FileStore(folder)! }
    private func app() -> AppMailbox { AppMailbox(store: store(), now: { [unowned self] in time }) }
    private func keyboard() -> KeyboardMailbox { KeyboardMailbox(store: store(), now: { [unowned self] in time }) }
    private func command(_ kind: Command.Kind, _ id: UUID) -> Command { Command(kind: kind, recording: id, sent: time) }

    private final class Heard { var all: [Command] = [] }

    private func listen(_ app: AppMailbox) -> Heard {
        let heard = Heard()
        app.commands { heard.all.append($0) }
        return heard
    }

    /// Lets the bells ring and the queues run empty.
    private func pass(_ app: AppMailbox, _ seconds: TimeInterval = 0.15) {
        app.settle()
        RunLoop.main.run(until: Date().addingTimeInterval(seconds))
        app.settle()
        RunLoop.main.run(until: Date().addingTimeInterval(0.02))
    }

    func testCommandsArriveOnceAndInOrder() {
        let app = app(), heard = listen(app), keys = keyboard(), id = UUID()
        keys.send(command(.start, id))
        keys.send(command(.finish, id))
        pass(app)
        XCTAssertEqual(heard.all.map(\.kind), [.start, .finish])
        XCTAssertEqual(heard.all.map(\.recording), [id, id])
        pass(app)
        XCTAssertEqual(heard.all.count, 2)
    }

    func testCommandsSentBeforeTheAppListensAreNotLost() {
        let keys = keyboard(), id = UUID()
        keys.send(command(.start, id))
        let app = app(), heard = listen(app)
        pass(app)
        XCTAssertEqual(heard.all.map(\.kind), [.start])
    }

    func testAnOldStartDoesNotRecordWhenTheAppWakesUp() {
        let keys = keyboard()
        keys.send(command(.start, UUID()))
        time += 11
        let app = app(), heard = listen(app)
        pass(app)
        XCTAssertTrue(heard.all.isEmpty)
        XCTAssertTrue(store().names().filter { $0.hasPrefix("command") }.isEmpty)
    }

    func testACommandFromTheFutureIsNotObeyed() {
        let keys = keyboard()
        keys.send(command(.start, UUID()))
        time -= 3600                                            // the clock was set back
        let app = app(), heard = listen(app)
        pass(app)
        XCTAssertTrue(heard.all.isEmpty)
    }

    func testARecordingThatWasCancelledNeverBegins() {
        let keys = keyboard(), id = UUID()
        keys.send(command(.start, id))
        keys.send(command(.cancel, id))
        let app = app(), heard = listen(app)
        pass(app)
        XCTAssertEqual(heard.all.map(\.kind), [.cancel])
        keys.send(command(.start, id))
        pass(app)
        XCTAssertEqual(heard.all.map(\.kind), [.cancel])
    }

    func testAStartThatOvertakesNothingAfterItsFinish() {
        let app = app(), heard = listen(app), keys = keyboard(), id = UUID()
        keys.send(command(.finish, id))
        pass(app)
        keys.send(command(.start, id))                          // nobody would ever end this one
        pass(app)
        XCTAssertEqual(heard.all.map(\.kind), [.finish])
    }

    func testTheSameCommandTwiceCountsOnceButRetryCanBeRepeated() {
        let app = app(), heard = listen(app), keys = keyboard(), id = UUID()
        let start = command(.start, id)
        keys.send(start)
        keys.send(start)
        pass(app)
        keys.send(command(.retry, id))
        pass(app)
        time += 1
        keys.send(command(.retry, id))
        pass(app)
        XCTAssertEqual(heard.all.map(\.kind), [.start, .retry, .retry])
    }

    func testATextIsTakenByOneKeyboardOnly() {
        let app = app(), id = UUID()
        app.deliver(Dictated(recording: id, text: "Hello", made: time))
        app.settle()
        XCTAssertEqual(race(for: id) { self.store() }, 1)
        XCTAssertTrue(keyboard().waiting().isEmpty)
        for _ in 0..<50 {                                       // the file system alone lets two win now and then
            let id = UUID()
            app.deliver(Dictated(recording: id, text: "Hello", made: time))
            app.settle()
            XCTAssertEqual(race(for: id) { self.store() }, 1)
        }
    }

    private func race(for id: UUID, _ store: @escaping () -> Store) -> Int {
        let winners = Tally()
        DispatchQueue.concurrentPerform(iterations: 40) { _ in
            if KeyboardMailbox(store: store()).take(id) != nil { winners.add() }
        }
        return winners.count
    }

    private final class Tally: @unchecked Sendable {
        private let lock = NSLock()
        private(set) var count = 0
        func add() { lock.withLock { count += 1 } }
    }

    func testATextIsGoneAfterFiveMinutes() {
        let app = app(), id = UUID()
        app.deliver(Dictated(recording: id, text: "Hello", made: time))
        app.settle()
        time += 299
        XCTAssertEqual(keyboard().waiting().map(\.text), ["Hello"])
        time += 2
        XCTAssertNil(keyboard().take(id))
        XCTAssertTrue(keyboard().waiting().isEmpty)
        XCTAssertTrue(store().names().filter { $0.hasPrefix("result") }.isEmpty)
    }

    func testAnAppThatIsKilledIsNoticedAndOneThatStartsAgainDoesNotLookBusy() {
        let id = UUID()
        var first: AppMailbox? = app()
        first?.publish(Status(state: .handsfree, recording: id))
        first?.settle()
        XCTAssertEqual(keyboard().status?.alive(time), true)
        XCTAssertEqual(keyboard().status?.recording, id)
        first = nil
        time += 6
        XCTAssertEqual(keyboard().status?.alive(time), false)
        let second = app()
        XCTAssertEqual(keyboard().status?.state, .asleep)
        XCTAssertNil(keyboard().status?.recording)
        second.settle()
    }

    func testTheBeatGoesOnByItselfUntilTheAppSleeps() {
        let app = app()
        app.publish(Status(state: .ready))
        app.settle()
        time += 60
        XCTAssertEqual(keyboard().status?.alive(time), false)
        pass(app, 2)
        XCTAssertEqual(keyboard().status?.alive(time), true)
        app.publish(Status(state: .asleep))
        app.settle()
        XCTAssertEqual(keyboard().status?.alive(time), false)
    }

    func testAChangeOfLoudnessAloneIsNotWrittenEveryTime() {
        let app = app()
        app.publish(Status(state: .handsfree, level: 0.1))
        app.publish(Status(state: .handsfree, level: 0.2))
        app.settle()
        XCTAssertEqual(keyboard().status?.level, 0.1)
        time += 0.1
        app.publish(Status(state: .handsfree, level: 0.3))
        app.publish(Status(state: .processing, level: 0))       // but everything else is
        app.settle()
        XCTAssertEqual(keyboard().status?.state, .processing)
    }

    func testTheBellIsHeard() {
        let app = app(), keys = keyboard()
        let rang = expectation(description: "bell")
        rang.assertForOverFulfill = false
        keys.listen { rang.fulfill() }
        app.publish(Status(state: .ready))
        wait(for: [rang], timeout: 3)
    }

    func testHalfAFileIsNoLetter() throws {
        let store = store()
        store.put(Data("{\"kind\":\"sta".utf8), as: "command-1")
        store.put(Data("{".utf8), as: "result-1")
        store.put(Data("{".utf8), as: "status")
        let app = app(), heard = listen(app)
        pass(app)
        XCTAssertTrue(heard.all.isEmpty)
        XCTAssertTrue(keyboard().waiting().isEmpty)
        XCTAssertEqual(keyboard().status?.state, .asleep)
    }

    func testTheKeychainDoesTheSameWhereThereIsNoGroup() throws {
        let store = KeychainStore(service: "test " + UUID().uuidString)
        try XCTSkipUnless(store.works(), "this simulator does not let the app use the keychain")
        let id = UUID()
        let app = AppMailbox(store: store), keys = KeyboardMailbox(store: store)
        let heard = listen(app)
        keys.send(Command(kind: .start, recording: id))
        pass(app)
        XCTAssertEqual(heard.all.map(\.recording), [id])
        app.publish(Status(state: .ready))
        app.deliver(Dictated(recording: id, text: "Hello"))
        app.settle()
        XCTAssertEqual(keys.status?.alive(), true)
        XCTAssertEqual(keys.take(id)?.text, "Hello")
        XCTAssertNil(keys.take(id))
        app.deliver(Dictated(recording: id, text: "Hello"))
        app.settle()
        XCTAssertEqual(race(for: id) { store }, 1)
        store.names().forEach { store.remove($0) }
    }

    // ---------------------------------------------------------------- the group's name
    private func profile(_ groups: [String]) throws -> Data {
        let list = try PropertyListSerialization.data(
            fromPropertyList: ["Name": "x", "Entitlements": ["com.apple.security.application-groups": groups]], format: .xml, options: 0)
        return Data([0x30, 0x82, 0x00, 0xFF]) + list + Data([0xA0, 0x00, 0x31])
    }

    func testAGroupThatWasRenamedIsFound() throws {
        let own = "group.tech.datafying.localflow", new = own + ".TEAM123456"
        XCTAssertEqual(AppGroup.candidates(info: ["LocalFlowGroup": own], profile: nil), [own])
        XCTAssertEqual(
            AppGroup.candidates(info: ["LocalFlowGroup": own, "ALTAppGroups": ["group.com.other.TEAM123456", new]], profile: nil),
            [new, own, "group.com.other.TEAM123456"])
        XCTAssertEqual(AppGroup.candidates(info: ["LocalFlowGroup": own], profile: try profile(["group.other", new])), [new, own, "group.other"])
        XCTAssertEqual(AppGroup.candidates(info: [:], profile: Data("no list in here".utf8)), [])
        XCTAssertEqual(AppGroup.groups(inProfile: try profile([])), [])
    }

    func testTheSimulatorHasTheGroup() {
        XCTAssertEqual(AppGroup.id, "group.tech.datafying.localflow")
        XCTAssertNotNil(AppGroup.defaults)
    }
}
