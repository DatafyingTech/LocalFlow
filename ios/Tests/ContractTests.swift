import XCTest
@testable import LocalFlow

final class ContractTests: XCTestCase {
    func testAStatusWithoutABeatMeansTheAppIsGone() {
        let now = Date()
        XCTAssertTrue(Status(state: .ready, beat: now).alive(now))
        XCTAssertFalse(Status(state: .ready, beat: now.addingTimeInterval(-6)).alive(now))
        XCTAssertFalse(Status(state: .asleep, beat: now).alive(now))
    }

    func testCommandsSurviveTheTrip() throws {
        let command = Command(kind: .start, recording: UUID(), handsfree: true)
        XCTAssertEqual(try JSONDecoder().decode(Command.self, from: JSONEncoder().encode(command)), command)
    }
}
