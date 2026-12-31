import XCTest

/// Walks through every state of the app's screens and keeps a picture of each.
@MainActor
final class AppScreensTests: XCTestCase {
    private let app = XCUIApplication()
    private static let speech = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../tests/sample_tts.wav").standardized.path
    private let done = ["-keyboard", "1", "-fullAccess", "1", "-mic", "granted", "-model", "ready"]
    private let largest = ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
    private let says = "Can you send me the report by Friday?"

    override func setUp() async throws { continueAfterFailure = false }

    private func start(_ arguments: [String]) {
        app.terminate()
        app.launchArguments = ["-fresh", "1"] + arguments
        app.launch()
        XCTAssertTrue(app.descendants(matching: .any)["headline"].waitForExistence(timeout: 30))
        Thread.sleep(forTimeInterval: 0.6)
    }

    private func shot(_ name: String, whole: Bool = false) {
        let picture = XCTAttachment(screenshot: whole ? XCUIScreen.main.screenshot() : app.screenshot())
        picture.name = "app-" + name
        picture.lifetime = .keepAlways
        add(picture)
    }

    /// The page from top to bottom.
    private func pages(_ name: String, _ most: Int) {
        let end = app.staticTexts.containing(NSPredicate(format: "label BEGINSWITH 'LocalFlow for iPhone'")).firstMatch
        for i in 1 ... most {
            shot("\(name)-\(i)")
            if end.exists && end.isHittable { return }
            let from = app.coordinate(withNormalizedOffset: CGVector(dx: 0.02, dy: 0.88))
            from.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.02, dy: 0.14)), withVelocity: .slow, thenHoldForDuration: 0.3)
        }
    }

    private var headline: String { app.descendants(matching: .any)["headline"].label }

    private func see(_ text: String, _ seconds: TimeInterval = 15, _ line: UInt = #line) {
        let there = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@ OR value CONTAINS %@", text, text)).firstMatch
        XCTAssertTrue(there.waitForExistence(timeout: seconds), "no “\(text)”", line: line)
    }

    private func reach(_ element: XCUIElement, _ line: UInt = #line) {
        for _ in 0 ..< 12 where !element.exists || !element.isHittable { app.swipeUp(velocity: .slow) }
        XCTAssertTrue(element.isHittable, line: line)
    }

    private func flip(_ name: String) {
        let row = app.switches[name].firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 10))
        row.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.5)).tap()
    }

    /// Taps the dot. On a slow machine a tap can last so long that it counts as holding, which ends by itself.
    private func talk(_ dot: XCUIElement, _ line: UInt = #line) {
        for _ in 1 ... 3 {
            dot.tap()
            if app.staticTexts["Tap when you are done"].waitForExistence(timeout: 5) { return }
        }
        XCTFail("the dot does not record", line: line)
    }

    func testFirstOpenInLightDarkAndLargestText() {
        start(["-model", "missing"])
        XCTAssertTrue(headline.contains("Download the speech model"))
        pages("first-light", 6)
        start(["-model", "missing", "-look", "dark"])
        pages("first-dark", 6)
        start(["-model", "missing"] + largest)
        pages("first-largest", 18)
    }

    func testEveryStateOfTheDownload() {
        for state in ["loading", "waiting", "checking", "failed", "ready"] {
            start(["-model", state])
            shot("model-\(state)")
        }
        start(["-model", "missing", "-wifi", "0"])
        app.buttons["Download"].tap()
        XCTAssertTrue(app.alerts["Use mobile data?"].waitForExistence(timeout: 5))
        shot("model-mobile-data")
        app.alerts.buttons["Use mobile data"].tap()
        see("Cancel download")
    }

    func testTheStepsOfTheSetup() {
        start(["-model", "ready", "-mic", "unasked"])
        XCTAssertTrue(headline.contains("3 steps to go"))
        shot("steps-3")
        app.buttons["next"].tap()
        see("2 steps to go")
        app.buttons["next"].tap()
        XCTAssertTrue(app.buttons["Open Settings"].waitForExistence(timeout: 5))
        Thread.sleep(forTimeInterval: 0.6)
        shot("steps-keyboard")
        start(["-model", "ready", "-mic", "granted", "-keyboard", "1"])
        XCTAssertTrue(headline.contains("Full Access"))
        reach(app.buttons["Open: Full Access"])
        shot("steps-full-access")
        start(["-model", "ready", "-mic", "granted", "-look", "dark"])
        app.buttons["next"].tap()
        Thread.sleep(forTimeInterval: 1)
        shot("steps-keyboard-dark")
        start(done)
        XCTAssertTrue(headline.contains("The microphone is off"))
        shot("steps-done")
        start(done + ["-noGroup", "1"])
        see("The keyboard cannot reach the app")
        shot("no-app-group")
    }

    /// What the steps say has to be there on Apple's page. A picture of it, because the page is not ours.
    func testApplesPageForTheKeyboard() {
        start(["-model", "ready", "-mic", "granted"])
        app.buttons["next"].tap()
        XCTAssertTrue(app.buttons["Open Settings"].waitForExistence(timeout: 5))
        app.buttons["Open Settings"].tap()
        let settings = XCUIApplication(bundleIdentifier: "com.apple.Preferences")
        XCTAssertTrue(settings.wait(for: .runningForeground, timeout: 20))
        func row(_ name: String) -> XCUIElement {
            settings.descendants(matching: .any).matching(NSPredicate(format: "label == %@ AND elementType IN {9, 48, 75}", name)).firstMatch
        }
        let keyboards = row("Keyboards")
        XCTAssertTrue(settings.staticTexts.firstMatch.waitForExistence(timeout: 90))     // a simulated iPhone can take that long
        shot("settings-page", whole: true)
        if !keyboards.waitForExistence(timeout: 10) {
            for name in ["Apps", "LocalFlow"] {
                for _ in 0 ..< 10 where !(row(name).waitForExistence(timeout: 2) && row(name).isHittable) { settings.swipeUp(velocity: .slow) }
                row(name).tap()
                Thread.sleep(forTimeInterval: 1.5)
            }
        }
        let there = keyboards.waitForExistence(timeout: 30)
        shot("settings-localflow", whole: true)
        XCTAssertTrue(there, "the steps speak of a row that is not there")
        keyboards.tap()
        XCTAssertTrue(settings.switches.firstMatch.waitForExistence(timeout: 30))
        shot("settings-keyboards", whole: true)
    }

    func testTheDotInTheKeyboardLeadsToWhatIsMissing() {
        app.terminate()
        app.launchArguments = ["-fresh", "1", "-model", "missing", "-mic", "granted", "-keyboard", "1", "-fullAccess", "1"]
        app.open(URL(string: "localflow://listen")!)
        XCTAssertTrue(app.descendants(matching: .any)["headline"].waitForExistence(timeout: 30))
        Thread.sleep(forTimeInterval: 1.2)
        XCTAssertFalse(app.staticTexts["Listening is on"].exists)
        XCTAssertTrue(app.buttons["Download"].isHittable)
        shot("door-without-model")
    }

    func testThePcCard() {
        start(done + ["-pc", "ready"])
        app.buttons["My PC"].tap()
        see("Paste setup line")
        app.swipeUp(velocity: .slow)
        shot("pc-empty")
        let address = app.textFields["Server URL"]
        reach(address)
        address.tap()
        address.typeText("pc-name.tailnet.ts.net\n")
        let token = app.textFields["Token"]
        reach(token)
        token.tap()
        token.typeText("made-up-token\n")
        reach(app.buttons["Test connection"])
        app.buttons["Test connection"].tap()
        see("Connected: LocalFlow 0.6.3")
        XCTAssertEqual(address.value as? String, "pc-name.tailnet.ts.net")
        shot("pc-connected")
        reach(app.buttons["Diagnose"])
        app.buttons["Diagnose"].tap()
        see("Nothing to diagnose")
        shot("pc-diagnosed")
    }

    func testTheDotInTheKeyboardOpensTheAppAndItListensAtOnce() {
        for (name, more) in [("light", [String]()), ("dark", ["-look", "dark"]), ("largest", largest)] {
            app.terminate()
            app.launchArguments = ["-fresh", "1", "-micFile", Self.speech, "-says", says] + done + more
            app.open(URL(string: "localflow://listen")!)
            see("Listening is on", 30)
            Thread.sleep(forTimeInterval: 1.2)
            shot("way-back-\(name)")
        }
        reach(app.buttons["Stay in LocalFlow"])
        app.buttons["Stay in LocalFlow"].tap()
        XCTAssertTrue(app.descendants(matching: .any)["headline"].waitForExistence(timeout: 5))
    }

    func testDictatingInTheAppsOwnField() {
        start(done + ["-micFile", Self.speech, "-says", says])
        app.buttons["next"].tap()                              // "Try it"
        Thread.sleep(forTimeInterval: 1)
        shot("try-it")
        let dot = app.buttons["dot"]
        reach(dot)
        talk(dot)
        Thread.sleep(forTimeInterval: 2)
        shot("try-handsfree")
        dot.tap()
        see(says)
        shot("try-written")
        dot.press(forDuration: 2)
        see(says + " " + says)
        reach(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'typed for you'")).firstMatch)
        shot("recent")
    }

    func testAFailedDictationIsSentAgainWithATap() {
        start(done + ["-micFile", Self.speech, "-says", says, "-failNext", "1"])
        app.buttons["next"].tap()
        Thread.sleep(forTimeInterval: 1)
        let dot = app.buttons["dot"]
        reach(dot)
        talk(dot)
        Thread.sleep(forTimeInterval: 1.5)
        dot.tap()
        see("Tap the dot to retry")
        shot("error-kept")
        app.swipeDown(velocity: .fast)
        app.swipeDown(velocity: .fast)
        shot("error-headline")
        reach(dot)
        dot.tap()
        see(says)
    }

    func testTheMicrophoneGoesOffByItselfAndShowsOutsideTheApp() {
        start(done + ["-micFile", Self.speech, "-says", says, "-listenMinutes", "0.4"])
        flip("Keep the microphone ready")
        see("Tap into a text field and choose")
        shot("ready", whole: true)
        XCUIDevice.shared.press(.home)
        Thread.sleep(forTimeInterval: 5)
        shot("island", whole: true)
        let home = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        home.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.035)).press(forDuration: 1.2)
        Thread.sleep(forTimeInterval: 1)
        shot("island-open", whole: true)
        app.activate()
        see("The microphone is off", 40)
    }

    /// A simulated iPhone may have no microphone at all: then the app has to say so and go on.
    func testTheRealMicrophoneNeverBreaksTheApp() {
        start(["-model", "ready", "-keyboard", "1", "-fullAccess", "1", "-says", says])
        if app.buttons["next"].label == "Allow the microphone" {
            app.buttons["next"].tap()
            let home = XCUIApplication(bundleIdentifier: "com.apple.springboard")
            let allow = home.alerts.buttons.element(boundBy: 1)
            if allow.waitForExistence(timeout: 10) {
                shot("microphone-question", whole: true)
                allow.tap()
            }
        }
        flip("Keep the microphone ready")
        Thread.sleep(forTimeInterval: 5)
        shot("real-microphone", whole: true)
        XCTAssertEqual(app.state, .runningForeground)
        let heard = XCTAttachment(string: headline)
        heard.name = "app-real-microphone-says"
        heard.lifetime = .keepAlways
        add(heard)
    }

    func testEverythingHasANameForVoiceOver() throws {
        start(["-model", "missing"])
        var found: [String] = []
        try app.performAccessibilityAudit { issue in
            found.append("\(issue.compactDescription) | \(issue.element?.label ?? "?") | \(issue.detailedDescription)")
            return issue.auditType != .sufficientElementDescription
        }
        let list = XCTAttachment(string: found.joined(separator: "\n"))
        list.name = "app-accessibility-audit"
        list.lifetime = .keepAlways
        add(list)
    }
}
