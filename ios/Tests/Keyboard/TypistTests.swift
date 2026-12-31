import XCTest

/// A text field that keeps its text, for the tests.
@MainActor final class Paper: TextPlace {
    var text = "", at = 0
    var capitals = UITextAutocapitalizationType.sentences
    var before: String? { text.isEmpty ? nil : String(text.prefix(at)) }

    func insert(_ piece: String) {
        text = String(text.prefix(at)) + piece + String(text.dropFirst(at))
        at += piece.count
    }

    func deleteBackward() {
        guard at > 0 else { return }
        text.remove(at: text.index(text.startIndex, offsetBy: at - 1))
        at -= 1
    }

    func move(by characters: Int) { at = min(max(at + characters, 0), text.count) }
}

@MainActor final class TypistTests: XCTestCase {
    private var paper: Paper!, typist: Typist!, time = 100.0

    override func setUp() async throws {
        paper = Paper()
        typist = Typist()
        typist.place = paper
        typist.now = { [unowned self] in time }
        typist.begin(on: .letters)
    }

    private func write(_ text: String) {
        for c in text {
            time += 0.2
            if c == " " { typist.space() } else if c == "\n" { typist.enter() } else { typist.type(String(c)) }
        }
    }

    func testSentencesBeginWithACapital() {
        write("hello there. how are you? fine\nyes")
        XCTAssertEqual(paper.text, "Hello there. How are you? Fine\nYes")
    }

    func testTwoSpacesMakeAFullStop() {
        write("hello  you")
        XCTAssertEqual(paper.text, "Hello. You")
        write("   ")                                            // but only once, and only after a word
        XCTAssertEqual(paper.text, "Hello. You.  ")
    }

    func testTwoSlowSpacesStaySpaces() {
        write("a ")
        time += 3
        write(" ")
        XCTAssertEqual(paper.text, "A  ")
    }

    func testShift() {
        paper.capitals = .none
        typist.look()
        XCTAssertEqual(typist.shift, .off)
        typist.shiftDown(); typist.shiftUp()
        write("ab")
        XCTAssertEqual(paper.text, "Ab")
        typist.shiftDown(); typist.shiftUp()
        time += 0.1
        typist.shiftDown(); typist.shiftUp()
        XCTAssertEqual(typist.shift, .locked)
        write("cd e")
        XCTAssertEqual(paper.text, "AbCD E")
        time += 1
        typist.shiftDown(); typist.shiftUp()
        write("f")
        XCTAssertEqual(paper.text, "AbCD Ef")
    }

    func testShiftHeldDownWhileTyping() {
        paper.capitals = .none
        typist.look()
        typist.shiftDown()
        write("abc")
        typist.shiftUp()
        write("d")
        XCTAssertEqual(paper.text, "ABCd")
    }

    func testAnAutomaticCapitalCanBeTakenBack() {
        XCTAssertEqual(typist.shift, .once)
        typist.shiftDown(); typist.shiftUp()
        write("iPhone".prefix(1).lowercased())
        XCTAssertEqual(paper.text, "i")
    }

    func testTheLettersComeBackAfterASpaceOrAnApostrophe() {
        typist.turn(to: .numbers)
        write("5")
        XCTAssertEqual(typist.page, .numbers)
        write(" ")
        XCTAssertEqual(typist.page, .letters)
        typist.turn(to: .numbers)
        write("'")
        XCTAssertEqual(typist.page, .letters)
        typist.begin(on: .numbers)                              // a field for numbers stays with them
        write("1 2")
        XCTAssertEqual(typist.page, .numbers)
    }

    func testDeleting() {
        write("one two three")
        typist.delete()
        XCTAssertEqual(paper.text, "One two thre")
        typist.delete(word: true)
        XCTAssertEqual(paper.text, "One two ")
        typist.delete(word: true)
        XCTAssertEqual(paper.text, "One ")
        typist.delete(word: true)
        typist.delete(word: true)
        XCTAssertEqual(paper.text, "")
        XCTAssertEqual(typist.shift, .once)
    }

    func testCapitals() {
        func c(_ text: String?, _ type: UITextAutocapitalizationType = .sentences) -> Bool { Typist.capital(after: text, type) }
        XCTAssertTrue(c(nil))
        XCTAssertTrue(c("Yes. "))
        XCTAssertTrue(c("“Yes.” "))
        XCTAssertTrue(c("Yes\n"))
        XCTAssertTrue(c("Yes\n  "))
        XCTAssertFalse(c("Yes."))
        XCTAssertFalse(c("Yes, "))
        XCTAssertTrue(c("yes ", .words))
        XCTAssertFalse(c("ye", .words))
        XCTAssertTrue(c("ye", .allCharacters))
        XCTAssertFalse(c("", .none))
    }
}
