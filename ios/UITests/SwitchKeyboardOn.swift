import XCTest

private var isOn = false

extension XCTestCase {
    /// Adds the LocalFlow keyboard in Settings and gives it Full Access, once for all tests.
    func switchKeyboardOn() throws {
        if isOn { return }
        let settings = XCUIApplication(bundleIdentifier: "com.apple.Preferences")
        settings.terminate()
        settings.launch()
        func shot(_ name: String) {
            let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            shot.name = name
            shot.lifetime = .keepAlways
            add(shot)
        }
        func tap(_ name: String) {
            let row = settings.descendants(matching: .any).matching(NSPredicate(format: "(label == %@ OR identifier == %@) AND (elementType == 9 OR elementType == 48 OR elementType == 75)", name, name)).firstMatch
            for _ in 0 ..< 8 where !(row.waitForExistence(timeout: 3) && row.isHittable) { settings.swipeUp(velocity: .slow) }
            row.tap()
        }
        tap("General")
        tap("Keyboard")
        let list = settings.descendants(matching: .any)["KEYBOARDS"].firstMatch
        XCTAssertTrue(list.waitForExistence(timeout: 5))
        list.tap()
        Thread.sleep(forTimeInterval: 1)
        let ours = settings.cells.matching(NSPredicate(format: "label BEGINSWITH 'LocalFlow'")).firstMatch
        if !ours.waitForExistence(timeout: 2) {
            tap("AddNewKeyboard")
            Thread.sleep(forTimeInterval: 1)
            XCTAssertTrue(ours.waitForExistence(timeout: 5), settings.debugDescription)
            ours.tap()
            Thread.sleep(forTimeInterval: 2)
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
        isOn = true
    }
}
