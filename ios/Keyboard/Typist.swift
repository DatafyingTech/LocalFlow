import UIKit

/// The text field, as far as a keyboard can see it.
@MainActor protocol TextPlace: AnyObject {
    var before: String? { get }
    var capitals: UITextAutocapitalizationType { get }
    func insert(_ text: String)
    func deleteBackward()
    func move(by characters: Int)
}

/// What typing on the keys does: capitals, the full stop after two spaces, deleting, turning the pages.
@MainActor final class Typist {
    enum Shift { case off, once, locked }
    enum Page { case letters, numbers, symbols }

    weak var place: TextPlace?
    private(set) var shift = Shift.off
    private(set) var page = Page.letters
    /// The page this field starts with and comes back to.
    var home = Page.letters { didSet { if home != oldValue { page = home } } }
    /// The shift or the page is another one now.
    var turned: () -> Void = {}
    var now: () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }

    static let doubleTap: TimeInterval = 0.35, doubleSpace: TimeInterval = 0.8
    private var shiftAt = -10.0, spaceAt = -10.0
    private var shiftHeld = false, typedWithShift = false

    // ---------------------------------------------------------------- keys
    func type(_ text: String) {
        spaceAt = -10
        place?.insert(shift == .off || text.count > 1 ? text : text.uppercased())
        if shiftHeld { typedWithShift = true }
        if page != .letters, home == .letters, text == "'" || text == "’" { turn(to: .letters) }
        afterTyping()
    }

    func space() {
        let soon = now() - spaceAt < Self.doubleSpace
        if soon, Self.endsAWord(place?.before) {
            place?.deleteBackward()
            place?.insert(". ")
            spaceAt = -10
        } else {
            place?.insert(" ")
            spaceAt = now()
        }
        if page != .letters, home == .letters { turn(to: .letters) }
        afterTyping()
    }

    func enter() {
        spaceAt = -10
        place?.insert("\n")
        if page != .letters, home == .letters { turn(to: .letters) }
        afterTyping()
    }

    func delete(word: Bool = false) {
        spaceAt = -10
        for _ in 0..<(word ? Self.wordLength(place?.before) : 1) { place?.deleteBackward() }
        afterTyping()
    }

    func turn(to next: Page) {
        guard next != page else { return }
        page = next
        turned()
    }

    // ---------------------------------------------------------------- shift
    func shiftDown() {
        let again = now() - shiftAt < Self.doubleTap
        shiftAt = now()
        shiftHeld = true
        typedWithShift = false
        set(shift == .locked ? .off : again ? .locked : shift == .off ? .once : .off)
    }

    func shiftUp() {
        shiftHeld = false
        if typedWithShift, shift != .locked { set(.off) }
        typedWithShift = false
    }

    /// The text or the cursor has changed: a sentence that begins here begins with a capital.
    func look() {
        guard shift != .locked, !shiftHeld else { return }
        set(Self.capital(after: place?.before, place?.capitals ?? .sentences) ? .once : .off)
    }

    /// Another field.
    func begin(on page: Page) {
        shift = .off
        home = page
        self.page = page
        look()
        turned()
    }

    private func afterTyping() {
        guard shift != .locked, !shiftHeld else { return }
        look()
    }

    private func set(_ next: Shift) {
        guard next != shift else { return }
        shift = next
        turned()
    }

    // ---------------------------------------------------------------- rules
    static func capital(after before: String?, _ type: UITextAutocapitalizationType) -> Bool {
        let before = before ?? ""
        switch type {
        case .none: return false
        case .allCharacters: return true
        case .words: return before.last?.isWhitespace ?? true
        default:
            guard let last = before.last else { return true }
            if last.isNewline { return true }
            guard last.isWhitespace else { return false }
            let text = before.reversed().drop { $0.isWhitespace && !$0.isNewline }
            guard let end = text.first else { return true }
            if end.isNewline { return true }
            let sentence = text.drop { "\"'”’)]".contains($0) }.first
            return sentence.map { ".!?…".contains($0) } ?? false
        }
    }

    /// A word and one space: the place where another space makes a full stop.
    static func endsAWord(_ before: String?) -> Bool {
        guard let before, before.last == " ", let end = before.dropLast().last else { return false }
        return end.isLetter || end.isNumber || "\"'”’)]%".contains(end)
    }

    /// How many characters go when a whole word is deleted: the white space before the cursor and the word before that.
    static func wordLength(_ before: String?) -> Int {
        guard let before, !before.isEmpty else { return 1 }
        let back = before.reversed()
        let space = back.prefix { $0.isWhitespace }.count
        let word = back.dropFirst(space).prefix { !$0.isWhitespace }.count
        return max(1, space + word)
    }
}
