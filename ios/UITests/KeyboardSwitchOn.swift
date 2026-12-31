import XCTest

/// Switches the LocalFlow keyboard on in Settings and allows it Full Access, as a user does.
enum KeyboardSwitch {
    private static var isOn = false
    /// What Settings showed when it did not work.
    private(set) static var tree = ""

    /// Empty when it worked, else what was missing. Settings is slow to settle on a busy machine, so it is
    /// tried more than once, and nothing in here fails a test by itself.
    static func on(fullAccess: Bool = true) -> String {
        if isOn, fullAccess { return "" }
        var missing = ""
        for _ in 0..<3 {
            missing = attempt(fullAccess) ?? ""
            if missing.isEmpty {
                isOn = fullAccess
                return ""
            }
        }
        return missing
    }

    private static func attempt(_ fullAccess: Bool) -> String? {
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
        /// Rows are cells on some pages of Settings, and buttons or texts on others.
        func cell(_ format: String) -> XCUIElement {
            settings.descendants(matching: .any).matching(NSPredicate(format: "(\(format)) AND elementType IN {9, 48, 75}")).firstMatch
        }
        func lost(_ name: String) -> String {
            tree = settings.debugDescription
            return name
        }

        for (name, row) in [("General", cell("label == 'General'")), ("Keyboard", cell("label == 'Keyboard'")), ("Keyboards", cell("identifier == 'KEYBOARDS'"))] {
            guard tap(row) else { return lost(name) }
        }
        let ours = cell("label BEGINSWITH 'LocalFlow'")
        if !ours.waitForExistence(timeout: 2) {
            guard tap(cell("identifier == 'AddNewKeyboard'")) else { return lost("Add New Keyboard") }
            guard tap(ours) else { return lost("LocalFlow in the list of new keyboards") }
        }
        if !fullAccess { return ours.waitForExistence(timeout: 5) ? nil : lost("LocalFlow in the list of keyboards") }
        guard tap(ours) else { return lost("LocalFlow in the list of keyboards") }
        let access = settings.switches.firstMatch
        guard access.waitForExistence(timeout: 5) else { return lost("Allow Full Access") }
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
