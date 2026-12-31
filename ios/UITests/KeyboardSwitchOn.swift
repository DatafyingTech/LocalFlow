import XCTest

/// Switches the LocalFlow keyboard on in Settings and allows it Full Access, as a user does.
enum KeyboardSwitch {
    private static var isOn = false

    /// Empty when it worked, else what was missing. Settings is slow to settle on a busy machine, so it is
    /// tried more than once, and nothing in here fails a test by itself.
    static func on() -> String {
        if isOn { return "" }
        var missing = ""
        for _ in 0..<3 {
            missing = attempt() ?? ""
            if missing.isEmpty {
                isOn = true
                return ""
            }
        }
        return missing
    }

    private static func attempt() -> String? {
        let settings = XCUIApplication(bundleIdentifier: "com.apple.Preferences")
        settings.terminate()
        settings.launch()
        defer { settings.terminate() }
        let screen = settings.windows.firstMatch

        /// Waits until the row stands still in view, scrolling to it, and taps its middle.
        func tap(_ row: XCUIElement) -> Bool {
            for _ in 0..<10 {
                if row.waitForExistence(timeout: 3) {
                    let frame = row.frame
                    Thread.sleep(forTimeInterval: 0.6)
                    if row.exists, row.frame == frame, frame.height > 0, frame.minY > 90, frame.maxY < screen.frame.maxY - 60 {
                        screen.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: frame.midX, dy: frame.midY)).tap()
                        Thread.sleep(forTimeInterval: 1)
                        return true
                    }
                    if row.exists, row.frame.maxY < screen.frame.maxY - 60 { continue }
                }
                settings.swipeUp(velocity: .slow)
            }
            return false
        }
        func cell(_ format: String) -> XCUIElement { settings.cells.matching(NSPredicate(format: format)).firstMatch }

        for (name, row) in [("General", cell("label == 'General'")), ("Keyboard", cell("label == 'Keyboard'")), ("Keyboards", cell("identifier == 'KEYBOARDS'"))] {
            guard tap(row) else { return name }
        }
        let ours = cell("label BEGINSWITH 'LocalFlow'")
        if !ours.waitForExistence(timeout: 2) {
            guard tap(cell("identifier == 'AddNewKeyboard'")) else { return "Add New Keyboard" }
            guard tap(ours) else { return "LocalFlow in the list of new keyboards" }
        }
        guard tap(ours) else { return "LocalFlow in the list of keyboards" }
        let access = settings.switches.firstMatch
        guard access.waitForExistence(timeout: 5) else { return "Allow Full Access" }
        if access.value as? String != "1" {
            let knob = access.switches.firstMatch
            (knob.exists ? knob : access).coordinate(withNormalizedOffset: CGVector(dx: knob.exists ? 0.5 : 0.92, dy: 0.5)).tap()
            let allow = settings.alerts.buttons["Allow"]
            if allow.waitForExistence(timeout: 5) { allow.tap() }
            Thread.sleep(forTimeInterval: 1)
        }
        return settings.switches.firstMatch.value as? String == "1" ? nil : "Full Access did not switch on"
    }
}
