import SwiftUI

/// The colours of the Android app (res/values/colors.xml and values-night).
enum Look {
    static let page = tone(0xF2F4F8, 0x0D121A)
    static let card = tone(0xFFFFFF, 0x171E2A)
    static let text = tone(0x141B26, 0xE9EEF5)
    static let soft = tone(0x586373, 0x9BA7B8)
    static let field = tone(0xF6F8FB, 0x111721)
    static let fieldLine = tone(0xC9D1DD, 0x3A4659)
    static let accent = tone(0x1F62D0, 0x8AB8FF)
    static let onAccent = tone(0xFFFFFF, 0x0B1730)
    static let tonal = tone(0xE6EDFA, 0x243247)
    static let onTonal = tone(0x1B4FA8, 0xBBD4FF)
    static let good = tone(0x15803D, 0x4ADE80)
    static let bad = tone(0xC4352D, 0xFF8A83)
    static let todo = tone(0x9AA5B5, 0x667388)
    static let track = tone(0xB9C2CF, 0x4A576B)

    private static func tone(_ light: UInt32, _ dark: UInt32) -> Color {
        Color(uiColor: UIColor { colour($0.userInterfaceStyle == .dark ? dark : light) })
    }

    private static func colour(_ rgb: UInt32) -> UIColor {
        UIColor(red: CGFloat(rgb >> 16) / 255, green: CGFloat(rgb >> 8 & 255) / 255, blue: CGFloat(rgb & 255) / 255, alpha: 1)
    }
}

/// A size in points that grows with the text size of the iPhone, so that the page keeps Android's proportions.
private struct Sized: ViewModifier {
    @ScaledMetric private var size: CGFloat
    private let weight: Font.Weight

    init(_ size: CGFloat, _ weight: Font.Weight, _ like: Font.TextStyle) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: like)
        self.weight = weight
    }

    func body(content: Content) -> some View { content.font(.system(size: size, weight: weight)) }
}

extension View {
    func sized(_ size: CGFloat, _ weight: Font.Weight = .regular, like: Font.TextStyle = .body) -> some View {
        modifier(Sized(size, weight, like))
    }
}
