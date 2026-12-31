import XCTest

/// Everything together, nothing pretended but the microphone, which plays a recording: the keyboard in another app
/// starts a dictation, LocalFlow writes it down with the real speech model and the real rules, and the keyboard types it.
final class WholeTests: XCTestCase {
    private let env = ProcessInfo.processInfo.environment
    private let app = XCUIApplication(bundleIdentifier: "tech.datafying.localflow")
    private let host = XCUIApplication(bundleIdentifier: "tech.datafying.localflow.testhost")
    /// What correction.wav (scripts/clips.sh) becomes, once the rules have seen that somebody corrected himself.
    private let text = "Let's meet on Wednesday at 5:30 in the afternoon."

    /// What the app wrote down about the way of the commands.
    private var notes: String { (env["LOCALFLOW_RESULTS"] ?? NSTemporaryDirectory()) + "/whole.txt" }

    override func setUpWithError() throws {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        XCUIDevice.shared.appearance = .light
        try XCTSkipIf(env["LOCALFLOW_MODELS"] == nil, "needs a folder with the speech models")
        XCTAssertEqual(KeyboardSwitch.on(), "")
    }

    override func tearDown() {
        if let run = testRun, run.failureCount > 0 {
            shot("failed")
            note("tree", host.debugDescription)
        }
        let said = (try? String(contentsOfFile: notes, encoding: .utf8)) ?? ""
        for line in said.split(separator: "\n") { print("LOCALFLOW \(name): \(line)") }
        app.terminate()
        XCUIDevice.shared.appearance = .light
    }

    private func shot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = "whole-" + name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func note(_ name: String, _ text: String) {
        let note = XCTAttachment(string: text)
        note.name = name
        note.lifetime = .keepAlways
        add(note)
    }

    // ---------------------------------------------------------------- the two apps
    /// LocalFlow as after the setup, with the model on the phone, but not listening. Then the other app in front of it.
    private func begin(_ more: [String] = [], dark: Bool = false) {
        app.launchArguments = ["-fresh", "1", "-micFile", (env["LOCALFLOW_CLIPS"] ?? "") + "/correction.wav"] + more
        try? FileManager.default.removeItem(atPath: notes)
        app.launchEnvironment = ["LOCALFLOW_MODELS": env["LOCALFLOW_MODELS"] ?? "", "LOCALFLOW_NOTES": notes]
        app.launch()
        XCTAssertTrue(app.descendants(matching: .any)["headline"].waitForExistence(timeout: 60))
        host.launchEnvironment = dark ? ["FAKE": "none", "DARK": "1"] : ["FAKE": "none"]
        host.launch()
        goTo("first")
    }

    private func key(_ id: String) -> XCUIElement { host.descendants(matching: .any)[id].firstMatch }
    private func value(_ field: String) -> String { key(field).value as? String ?? "" }

    private func goTo(_ field: String) {
        XCTAssertTrue(key(field).waitForExistence(timeout: 15))
        key(field).tap()
        for _ in 0 ..< 5 {
            if key("space").waitForExistence(timeout: 3), key("dot").exists { return }
            if host.buttons["Continue"].exists { host.buttons["Continue"].tap() }
            for name in ["Next keyboard", "Next Keyboard", "globe"] where host.buttons[name].firstMatch.exists {
                host.buttons[name].firstMatch.tap()
                break
            }
        }
        XCTAssertTrue(key("space").exists, "our keyboard did not come up")
    }

    /// The dot is asleep: a tap on it opens LocalFlow, which begins to listen. Then back, as with a swipe.
    private func wakeUp(_ line: UInt = #line) {
        waitDot("asleep", 10, line)
        key("dot").tap()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 15), "the dot did not open LocalFlow", line: line)
        XCTAssertTrue(app.staticTexts["Listening is on"].waitForExistence(timeout: 30), line: line)
        shot("way back")
        host.activate()
        waitDot("ready", 15, line)
    }

    private func waitDot(_ words: String, _ seconds: TimeInterval, _ line: UInt = #line) {
        let dot = host.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'dot' AND label CONTAINS %@", words)).firstMatch
        XCTAssertTrue(dot.waitForExistence(timeout: seconds), "the dot never said: " + words, line: line)
    }

    private func wait(_ field: String, _ text: String, _ line: UInt = #line) {
        let end = Date().addingTimeInterval(60), start = Date()
        while value(field) != text, Date() < end { Thread.sleep(forTimeInterval: 0.1) }
        XCTAssertEqual(value(field), text, line: line)
        print("LOCALFLOW whole: typed \(String(format: "%.1f", Date().timeIntervalSince(start))) s after the tick")
    }

    /// Taps the dot, lets the recording play to its end and taps the tick.
    private func dictate(_ line: UInt = #line) {
        key("dot").tap()
        waitDot("hands-free", 10, line)
        Thread.sleep(forTimeInterval: 6)                       // the recording has 4.9 s
        key("tick").tap()
    }

    // ---------------------------------------------------------------- tests
    func test1FromTheSleepingDotToTheText() {
        begin()
        shot("asleep")
        wakeUp()
        key("dot").tap()
        waitDot("hands-free", 10)
        Thread.sleep(forTimeInterval: 3)
        shot("recording")
        Thread.sleep(forTimeInterval: 3)
        key("tick").tap()
        wait("first", text)
        shot("typed")

        // Once more: the app is still listening, and the second text keeps its distance from the first.
        waitDot("ready", 10)
        dictate()
        wait("first", text + " " + text)
    }

    func test2ThrownAway() {
        begin()
        wakeUp()
        key("dot").tap()
        waitDot("hands-free", 10)
        Thread.sleep(forTimeInterval: 3)
        key("cross").tap()
        waitDot("ready", 10)
        Thread.sleep(forTimeInterval: 4)
        XCTAssertEqual(value("first"), "")
        dictate()
        wait("first", text)
    }

    func test3AnErrorAndOnceMore() {
        begin(["-failNext", "1"])
        wakeUp()
        dictate()
        waitDot("went wrong", 30)
        shot("error")
        XCTAssertEqual(value("first"), "")
        key("act").tap()
        wait("first", text)
        Thread.sleep(forTimeInterval: 3)
        XCTAssertEqual(value("first"), text, "typed twice")
    }

    func test4HoldingAndDark() {
        XCUIDevice.shared.appearance = .dark
        begin(dark: true)
        wakeUp()
        key("dot").press(forDuration: 6)
        wait("first", text)
        shot("typed dark")
    }
}
