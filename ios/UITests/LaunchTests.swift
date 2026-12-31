import XCTest

final class LaunchTests: XCTestCase {
    func testTheAppOpens() {
        let app = XCUIApplication()
        app.launch()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 20))
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = "start"
        shot.lifetime = .keepAlways
        add(shot)
    }
}
