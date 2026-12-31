import Foundation

/// How a dictated text joins the text around the cursor. TextSplice.kt with one difference: this keyboard
/// always sees what stands before and after the cursor, so it always sets the space that is needed.
enum Splice {
    /// `text` with a space on either side where it would otherwise stick to a word.
    static func piece(_ text: String, before: String?, after: String?) -> String {
        guard let first = text.first, let last = text.last else { return text }
        var out = text
        if let before, needsSpace(after: before, first) { out = " " + out }
        if let next = after?.first, next.isLetter || next.isNumber, !last.isWhitespace { out += " " }
        return out
    }

    private static let closing: Set<Character> = [".", ",", ";", ":", "!", "?", ")", "]", "}", "”", "’", "»", "…", "%"]
    private static let opening: Set<Character> = ["(", "[", "{", "“", "‘", "«", "¿", "¡", "/", "@", "#", "-", "$", "€", "£"]

    private static func needsSpace(after before: String, _ first: Character) -> Bool {
        guard let last = before.last, !last.isWhitespace, !first.isWhitespace, !closing.contains(first) else { return false }
        if last == "\"" || last == "'" {                       // opens a quotation when nothing stands before it
            guard let earlier = before.dropLast().last else { return false }
            return !earlier.isWhitespace && !opening.contains(earlier)
        }
        return !opening.contains(last)
    }

    private static let breaks = "[ \\t]*[\\n\\r\\u000B\\u000C\\u0085\\u2028\\u2029]+\\s*"

    /// For a field with a single line: a space where the text has one or more line breaks.
    static func oneLine(_ text: String) -> String { text.replacingOccurrences(of: breaks, with: " ", options: .regularExpression) }

    /// The end of a text, enough to recognise it by, with every kind of white space the same.
    static func tail(_ text: String) -> String {
        let plain = text.replacingOccurrences(of: "[\\s\\u00A0]+", with: " ", options: .regularExpression)
        return String(plain.trimmingCharacters(in: .whitespaces).suffix(40))
    }
}
