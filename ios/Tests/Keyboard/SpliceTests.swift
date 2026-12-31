import XCTest

final class SpliceTests: XCTestCase {
    private func joined(_ before: String, _ text: String, _ after: String = "") -> String {
        before + Splice.piece(text, before: before, after: after) + after
    }

    func testSetsTheSpacesThatAreNeededAndNoOthers() {
        XCTAssertEqual(joined("", "Hello."), "Hello.")
        XCTAssertEqual(joined("Hello.", "How are you?"), "Hello. How are you?")
        XCTAssertEqual(joined("Hello. ", "How are you?"), "Hello. How are you?")
        XCTAssertEqual(joined("Hello\n", "How are you?"), "Hello\nHow are you?")
        XCTAssertEqual(joined("I am ", "very", "happy"), "I am very happy")
        XCTAssertEqual(joined("I am", "very", " happy"), "I am very happy")
        XCTAssertEqual(joined("Hello", ", world"), "Hello, world")
        XCTAssertEqual(joined("(", "see below", ")"), "(see below)")
        XCTAssertEqual(joined("He said \"", "yes", "\""), "He said \"yes\"")
        XCTAssertEqual(joined("He said \"yes\"", "and left"), "He said \"yes\" and left")
        XCTAssertEqual(joined("name@", "example"), "name@example")
        XCTAssertEqual(joined("a", ""), "a")
    }

    func testAFieldThatDoesNotShowItsTextGetsItUnchanged() {
        XCTAssertEqual(Splice.piece("Hello", before: nil, after: nil), "Hello")
    }

    func testOneLine() {
        XCTAssertEqual(Splice.oneLine("one \n\n two\r\nthree"), "one two three")
        XCTAssertEqual(Splice.oneLine("one two"), "one two")
    }

    func testTheTailIsKnownWhateverTheSpacesAre() {
        XCTAssertEqual(Splice.tail(" Hello\u{00A0} there \n"), "Hello there")
        XCTAssertEqual(Splice.tail(String(repeating: "a", count: 90)).count, 40)
    }
}
