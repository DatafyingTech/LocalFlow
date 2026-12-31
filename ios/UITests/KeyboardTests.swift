import XCTest

/// The real keyboard, switched on in Settings, typing into another app.
final class KeyboardTests: XCTestCase {
    private var host: XCUIApplication!
    private static var switchedOn = false, tried = false

    override func setUpWithError() throws {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        XCUIDevice.shared.appearance = .light
        if Self.tried, !Self.switchedOn { throw XCTSkip("the keyboard could not be switched on in Settings") }
        Self.tried = true
        if !Self.switchedOn { try switchOn() }
    }

    override func tearDown() {
        if let run = testRun, run.failureCount > 0, let host { note("tree", host.debugDescription) }
        XCUIDevice.shared.orientation = .portrait
        XCUIDevice.shared.appearance = .light
    }

    private func shot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func note(_ name: String, _ text: String) {
        let note = XCTAttachment(string: text)
        note.name = name
        note.lifetime = .keepAlways
        add(note)
    }

    // ---------------------------------------------------------------- Settings
    private func switchOn() throws {
        let settings = XCUIApplication(bundleIdentifier: "com.apple.Preferences")
        settings.terminate()
        settings.launch()
        func tap(_ name: String) {
            let row = settings.descendants(matching: .any).matching(NSPredicate(format: "(label == %@ OR identifier == %@) AND (elementType == 9 OR elementType == 48 OR elementType == 75)", name, name)).firstMatch
            for _ in 0..<8 where !(row.waitForExistence(timeout: 3) && row.isHittable) { settings.swipeUp(velocity: .slow) }
            if !row.isHittable { note("settings " + name, settings.debugDescription); shot("settings " + name) }
            row.tap()
        }
        tap("General")
        tap("Keyboard")
        let list = settings.descendants(matching: .any)["KEYBOARDS"].firstMatch
        XCTAssertTrue(list.waitForExistence(timeout: 5))
        list.tap()
        Thread.sleep(forTimeInterval: 1)
        shot("settings keyboards")
        let ours = settings.cells.matching(NSPredicate(format: "label BEGINSWITH 'LocalFlow'")).firstMatch
        if !ours.waitForExistence(timeout: 2) {
            tap("AddNewKeyboard")
            Thread.sleep(forTimeInterval: 1)
            shot("settings add")
            XCTAssertTrue(ours.waitForExistence(timeout: 5), settings.debugDescription)
            ours.tap()
            Thread.sleep(forTimeInterval: 2)
            shot("settings added")
        }
        XCTAssertTrue(ours.waitForExistence(timeout: 5), settings.debugDescription)
        ours.tap()
        let access = settings.switches.firstMatch
        XCTAssertTrue(access.waitForExistence(timeout: 5))
        if access.value as? String == "0" {
            access.switches.firstMatch.exists ? access.switches.firstMatch.tap() : access.tap()
            let allow = settings.alerts.buttons["Allow"]
            if allow.waitForExistence(timeout: 5) { allow.tap() }
        }
        Thread.sleep(forTimeInterval: 1)
        shot("settings access")
        settings.terminate()
        Self.switchedOn = true
    }

    // ---------------------------------------------------------------- the host
    private func open(_ fake: String = "ready", text: String? = nil, kind: String = "", size: String? = nil) {
        host = XCUIApplication(bundleIdentifier: "tech.datafying.localflow.testhost")
        host.launchEnvironment = ["FAKE": fake, "KIND": kind]
        if let text { host.launchEnvironment["TEXT"] = text }
        if let size { host.launchEnvironment["SIZE"] = size }
        host.launch()
    }

    private var keyboard: XCUIElement { host.descendants(matching: .any)["key-q"].firstMatch }
    private func key(_ id: String) -> XCUIElement { host.descendants(matching: .any)[id].firstMatch }

    /// Puts the cursor into a field and changes keyboards until ours is there.
    private func goTo(_ field: String) {
        let target = host.descendants(matching: .any)[field].firstMatch
        XCTAssertTrue(target.waitForExistence(timeout: 10))
        target.tap()
        for _ in 0..<5 {
            if key("space").waitForExistence(timeout: 3), key("dot").exists { return }
            let skip = host.buttons["Continue"]
            if skip.exists { skip.tap() }
            for name in ["Next keyboard", "Next Keyboard", "globe"] where host.buttons[name].firstMatch.exists {
                host.buttons[name].firstMatch.tap()
                break
            }
        }
        XCTAssertTrue(key("space").exists, "our keyboard did not come up")
    }

    private func value(_ field: String) -> String { host.descendants(matching: .any)[field].firstMatch.value as? String ?? "" }

    private func wait(_ field: String, _ text: String, _ seconds: TimeInterval = 8) {
        let end = Date().addingTimeInterval(seconds)
        while value(field) != text, Date() < end { Thread.sleep(forTimeInterval: 0.1) }
        XCTAssertEqual(value(field), text)
    }

    /// The dot by its label, which says the state.
    private func waitDot(_ words: String, _ seconds: TimeInterval = 6) {
        let dot = host.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'dot' AND label CONTAINS %@", words)).firstMatch
        XCTAssertTrue(dot.waitForExistence(timeout: seconds), "the dot never said: " + words)
    }

    private func write(_ text: String) {
        for c in text { key(c == " " ? "space" : "key-" + String(c)).tap() }
    }

    // ---------------------------------------------------------------- tests
    func test1Typing() throws {
        open()
        let target = host.descendants(matching: .any)["first"].firstMatch
        XCTAssertTrue(target.waitForExistence(timeout: 10))
        target.tap()
        Thread.sleep(forTimeInterval: 2)
        shot("apple light")
        goTo("first")
        Thread.sleep(forTimeInterval: 1)
        shot("ours light")
        write("H")
        write("ello  ")                                        // two spaces: a full stop
        write("Y")
        write("es")
        wait("first", "Hello. Yes")
        key("delete").tap()
        wait("first", "Hello. Ye")
        key("delete").press(forDuration: 3.5)
        wait("first", "")
        key("page").tap()
        write("42")
        key("space").tap()
        write("a")
        wait("first", "42 a")
        key("return").tap()
        write("B")
        wait("first", "42 a\nB")
    }

    func test2Dictating() throws {
        open()
        goTo("first")
        waitDot("ready")
        write("Well")
        key("dot").tap()
        waitDot("hands-free")
        Thread.sleep(forTimeInterval: 2)
        shot("ours hands-free")
        key("tick").tap()
        wait("first", "Well This is what I said.")
        shot("ours done")
        waitDot("ready")
        key("dot").tap()
        waitDot("hands-free")
        key("cross").tap()
        waitDot("ready")
        key("dot").press(forDuration: 2)                       // push-to-talk
        wait("first", "Well This is what I said. This is what I said.")
        waitDot("ready")
        key("dot").press(forDuration: 1.2, thenDragTo: host.descendants(matching: .any)["key-a"].firstMatch)
        waitDot("ready")
        Thread.sleep(forTimeInterval: 1.5)
        Thread.sleep(forTimeInterval: 1.5)
        note("facts", host.staticTexts["facts"].label)
        print("FACTS " + host.staticTexts["facts"].label)
        note("log", host.staticTexts["log"].label)
        XCTAssertEqual(host.staticTexts["log"].label, "start finish start cancel start finish start cancel ")
        XCTAssertEqual(value("first"), "Well This is what I said. This is what I said.")
    }

    func test3AnotherField() throws {
        open("slow")
        goTo("first")
        waitDot("ready")
        key("dot").tap()
        waitDot("hands-free")
        key("tick").tap()
        waitDot("writing", 4)
        shot("ours writing")
        host.descendants(matching: .any)["second"].firstMatch.tap()
        XCTAssertTrue(key("act").waitForExistence(timeout: 12))
        shot("ours offer")
        XCTAssertEqual(value("first"), "")
        key("act").tap()
        wait("second", "This is what I said.")
        XCTAssertEqual(value("first"), "")
        Thread.sleep(forTimeInterval: 1)
        XCTAssertEqual(host.staticTexts["sent"].label, "sent 0")
    }

    func test4EnterAndLineBreaks() throws {
        open("enter", text: "One\ntwo.")
        goTo("second")
        waitDot("ready")
        key("dot").tap()
        waitDot("hands-free")
        key("tick").tap()
        wait("second", "One two.")
        let sent = host.staticTexts.matching(NSPredicate(format: "label == 'sent 1'")).firstMatch
        XCTAssertTrue(sent.waitForExistence(timeout: 5))
        XCTAssertEqual(value("second"), "One two.")
        write("a")                                              // and with a finger
        key("return").tap()
        XCTAssertTrue(host.staticTexts.matching(NSPredicate(format: "label == 'sent 2'")).firstMatch.waitForExistence(timeout: 5))
    }

    func test5Errors() throws {
        open("failing")
        goTo("first")
        waitDot("ready")
        key("dot").tap()
        waitDot("hands-free")
        key("tick").tap()
        waitDot("went wrong")
        shot("ours error kept")
        key("act").tap()
        wait("first", "This is what I said.")
        open("mic")
        goTo("first")
        waitDot("ready")
        key("dot").tap()
        waitDot("went wrong")
        shot("ours microphone")
        open("deaf")
        goTo("first")
        waitDot("ready")
        key("dot").tap()
        waitDot("went wrong")
        shot("ours no answer")
    }

    func test6Looks() throws {
        XCUIDevice.shared.appearance = .dark
        open(kind: "email")
        goTo("first")
        Thread.sleep(forTimeInterval: 1)
        shot("ours dark")
        key("dot").tap()
        Thread.sleep(forTimeInterval: 2)
        shot("ours dark hands-free")
        key("cross").tap()
        goTo("third")
        Thread.sleep(forTimeInterval: 1)
        shot("ours email dark")
        XCUIDevice.shared.appearance = .light
        XCUIDevice.shared.orientation = .landscapeLeft
        Thread.sleep(forTimeInterval: 2)
        shot("ours landscape")
        key("dot").tap()
        Thread.sleep(forTimeInterval: 2)
        shot("ours landscape hands-free")
        key("cross").tap()
    }

    /// The keyboard may open its app: a link in it is enough. And it is its old self when the user comes back.
    func test7OpeningTheApp() throws {
        let app = XCUIApplication(bundleIdentifier: "tech.datafying.localflow")
        app.terminate()
        open("asleep")
        goTo("first")
        Thread.sleep(forTimeInterval: 1)
        shot("ours asleep")
        key("dot").tap()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 8))
        shot("opened by the dot")
        host.activate()
        XCTAssertTrue(key("space").waitForExistence(timeout: 8))
        Thread.sleep(forTimeInterval: 1.5)
        shot("back again")
        note("facts", host.staticTexts["facts"].label)
        key("dot").press(forDuration: 1)                       // a finger that rests does the same
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 8))
    }

    func test8Sizes() throws {
        var all = ""
        for way in ["A", "B", "C", "D"] {
            open(size: way)
            goTo("first")
            var line = way + ":"
            func see() {
                Thread.sleep(forTimeInterval: 1.8)
                line += " | " + (host.staticTexts["facts"].label.components(separatedBy: ", ").dropFirst(3).first ?? "?")
            }
            see()
            for field in ["third", "second", "first"] {
                host.descendants(matching: .any)[field].firstMatch.tap()
                see()
            }
            XCUIDevice.shared.orientation = .landscapeLeft
            see()
            shot("ours landscape " + way)
            XCUIDevice.shared.orientation = .portrait
            see()
            all += line + "\n"
        }
        note("sizes", all)
    }

    /// Apple's own keyboard, to compare with.
    func test9Apples() throws {
        open()
        for field in ["first", "second", "third"] {
            host.descendants(matching: .any)[field].firstMatch.tap()
            Thread.sleep(forTimeInterval: 1.5)
            for _ in 0..<3 where key("page").exists {
                host.buttons["Next keyboard"].firstMatch.tap()
                Thread.sleep(forTimeInterval: 1.5)
            }
            shot("apple " + field)
        }
        XCUIDevice.shared.appearance = .dark
        Thread.sleep(forTimeInterval: 1.5)
        shot("apple dark")
        XCUIDevice.shared.orientation = .landscapeLeft
        Thread.sleep(forTimeInterval: 2)
        shot("apple landscape")
    }
}
