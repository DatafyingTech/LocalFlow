import UIKit

enum Key: Equatable {
    case text(String), shift, delete, space, enter, globe, page(Typist.Page)
}

/// Which keys there are and where. The cells cover the whole area, so that no touch falls between two keys;
/// the cap is what shows of a cell.
struct KeyPlan: Equatable {
    /// What the text field asks for in the bottom row.
    enum Kind { case plain, email, address, search, handles }

    struct Slot: Equatable { var key: Key, cell: CGRect, cap: CGRect }

    var size: CGSize
    var page = Typist.Page.letters
    var kind = Kind.plain
    var globe = false
    /// Free space at the sides, as Apple's keyboard has it from iOS 26 on.
    var edge: CGFloat = 0

    /// Sizes of Apple's keyboard on an iPhone.
    static func rowHeight(width: CGFloat, low: Bool) -> CGFloat { low ? 40 : width >= 428 ? 56 : 54 }

    private var low: Bool { size.height < 180 }

    private static let rows: [Typist.Page: [String]] = [
        .letters: ["qwertyuiop", "asdfghjkl", "zxcvbnm"],
        .numbers: ["1234567890", "-/:;()$&@\"", ".,?!'"],
        .symbols: ["[]{}#%^*+=", "_\\|~<>€£¥•", ".,?!'"],
    ]

    var slots: [Slot] {
        let unit = (size.width - 2 * edge) / 10, high = size.height / 4
        let gapX: CGFloat = 3, gapY: CGFloat = low ? 3.5 : 5.5
        var out: [Slot] = []

        func add(_ key: Key, _ row: Int, _ from: CGFloat, _ to: CGFloat, cap: ClosedRange<CGFloat>? = nil) {
            let left = from == 0 ? 0 : edge + from * unit, right = to == 10 ? size.width : edge + to * unit
            let cell = CGRect(x: left, y: CGFloat(row) * high, width: right - left, height: high)
            let seen = cap ?? from...to
            let face = CGRect(x: edge + seen.lowerBound * unit, y: cell.minY, width: (seen.upperBound - seen.lowerBound) * unit, height: high)
            out.append(Slot(key: key, cell: cell, cap: face.insetBy(dx: gapX, dy: gapY)))
        }

        let rows = Self.rows[page]!.map { $0.map(String.init) }
        for (row, keys) in rows.prefix(2).enumerated() {
            let edge = (10 - CGFloat(keys.count)) / 2
            for (i, key) in keys.enumerated() {
                let x = edge + CGFloat(i)
                add(.text(key), row, i == 0 ? 0 : x, i == keys.count - 1 ? 10 : x + 1, cap: x...(x + 1))
            }
        }
        add(page == .letters ? .shift : .page(page == .numbers ? .symbols : .numbers), 2, 0, 1.5, cap: 0...1.28)
        let wide = 7 / CGFloat(rows[2].count)
        for (i, key) in rows[2].enumerated() { add(.text(key), 2, 1.5 + CGFloat(i) * wide, 1.5 + CGFloat(i + 1) * wide) }
        add(.delete, 2, 8.5, 10, cap: 8.72...10)

        let turn = Key.page(page == .letters ? .numbers : .letters)
        if globe {
            add(turn, 3, 0, 1.25)
            add(.globe, 3, 1.25, 2.5)
        } else {
            add(turn, 3, 0, 2.5)
        }
        switch kind {
        case .plain:
            add(.space, 3, 2.5, 7.5)
        case .email:
            add(.space, 3, 2.5, 5.5)
            add(.text("@"), 3, 5.5, 6.5)
            add(.text("."), 3, 6.5, 7.5)
        case .handles:
            add(.space, 3, 2.5, 5.5)
            add(.text("@"), 3, 5.5, 6.5)
            add(.text("#"), 3, 6.5, 7.5)
        case .address:
            add(.text("."), 3, 2.5, 4)
            add(.text("/"), 3, 4, 5.5)
            add(.text(".com"), 3, 5.5, 7.5)
        case .search:
            add(.space, 3, 2.5, 6.5)
            add(.text("."), 3, 6.5, 7.5)
        }
        add(.enter, 3, 7.5, 10)
        return out
    }

    static func kind(_ type: UIKeyboardType) -> Kind {
        switch type {
        case .emailAddress: return .email
        case .URL: return .address
        case .webSearch: return .search
        case .twitter: return .handles
        default: return .plain
        }
    }

    static func home(_ type: UIKeyboardType) -> Typist.Page {
        switch type {
        case .numbersAndPunctuation, .numberPad, .decimalPad, .phonePad, .asciiCapableNumberPad: return .numbers
        default: return .letters
        }
    }

    /// What a key offers when it is held down, the key itself first.
    static func others(_ key: String) -> [String] {
        let all = [
            "a": "àáâäæãåā", "c": "çćč", "e": "èéêëēėę", "i": "ìíîïīį", "l": "ł", "n": "ñń", "o": "òóôöœøōõ", "s": "ßśš",
            "u": "ùúûüū", "y": "ÿ", "z": "žźż", "0": "°", "-": "–—•", "/": "\\", "$": "€£¥₩₽¢", "&": "§", "\"": "“”„»«",
            ".": "…", "?": "¿", "!": "¡", "'": "’‘`", "%": "‰", "=": "≠≈",
        ]
        guard let more = all[key.lowercased()] else { return [] }
        let list = [key.lowercased()] + more.map(String.init)
        return key == key.lowercased() ? list : list.map { $0.uppercased() }
    }
}

extension UIReturnKeyType {
    /// Such a field sends, searches or moves on at Enter: it takes no line breaks.
    var acts: Bool { self != .default }

    /// What Apple shows on the key from iOS 26 on.
    var symbol: String {
        switch self {
        case .go, .next, .continue, .route, .join: return "arrow.right"
        case .google, .yahoo, .search: return "magnifyingglass"
        case .send: return "arrow.up"
        case .done: return "checkmark"
        case .emergencyCall: return ""
        default: return "return"
        }
    }

    var title: String {
        switch self {
        case .go: return "go"
        case .google, .yahoo, .search: return "search"
        case .join: return "join"
        case .next: return "next"
        case .route: return "route"
        case .send: return "send"
        case .done: return "done"
        case .emergencyCall: return "SOS"
        case .continue: return "continue"
        default: return "return"
        }
    }
}
