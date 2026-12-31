import SwiftUI

/// The pieces that the cards are made of, as in the Android app's styles.xml.
struct CardBox<Content: View>: View {
    var framed = false
    @ViewBuilder let content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 0) { content }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(20)
            .background(Look.card, in: .rect(cornerRadius: 24))
            .overlay { RoundedRectangle(cornerRadius: 24).stroke(Look.accent, lineWidth: 2).opacity(framed ? 1 : 0) }
    }
}

struct Heading: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View { Text(text).sized(18, .medium, like: .headline).foregroundStyle(Look.text).accessibilityAddTraits(.isHeader) }
}

struct Soft: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text).sized(14.5, like: .subheadline).foregroundStyle(Look.soft).lineSpacing(2).fixedSize(horizontal: false, vertical: true)
    }
}

/// Takes as much room as the longest of its texts, so that nothing below moves away from the finger when it changes.
struct Steady<Shown: View, Longest: View>: View {
    var alignment = Alignment.topLeading
    @ViewBuilder let shown: Shown
    @ViewBuilder let longest: Longest
    var body: some View {
        ZStack(alignment: alignment) {
            longest.hidden().accessibilityHidden(true)
            shown
        }
    }
}

/// A small heading over a field or a choice.
struct FieldLabel: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text).sized(13, .medium, like: .footnote).foregroundStyle(Look.soft).padding(.top, 16).padding(.bottom, 6)
    }
}

struct Press: ButtonStyle {
    enum Kind { case filled, tonal, quiet }
    let kind: Kind
    var wide = true
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .sized(16, .medium)
            .multilineTextAlignment(.center)
            .foregroundStyle(kind == .filled ? Look.onAccent : kind == .tonal ? Look.onTonal : Look.accent)
            .padding(.horizontal, 16).padding(.vertical, 8)
            .frame(maxWidth: wide ? .infinity : nil, minHeight: 48)
            .background(kind == .filled ? Look.accent : kind == .tonal ? Look.tonal : .clear, in: .rect(cornerRadius: 24))
            .contentShape(.rect)
            .opacity(!enabled ? 0.5 : configuration.isPressed ? 0.7 : 1)
    }
}

/// One of several choices, with a round mark in front.
struct Pick<Value: Equatable>: View {
    let text: String
    let value: Value
    @Binding var chosen: Value

    var body: some View {
        Button { chosen = value } label: {
            HStack(spacing: 14) {
                Circle().stroke(Look.accent, lineWidth: 2).frame(width: 20, height: 20)
                    .overlay { if chosen == value { Circle().fill(Look.accent).frame(width: 10, height: 10) } }
                Text(text).sized(16).foregroundStyle(Look.text).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(.leading, 8).padding(.vertical, 6).frame(minHeight: 48).contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(chosen == value ? [.isSelected] : [])
    }
}

/// A switch. When the text is very large the switch is below it, or words would be cut in two.
struct Choice: View {
    let text: String
    var size: CGFloat = 16, weight = Font.Weight.regular
    @Binding var on: Bool
    @Environment(\.dynamicTypeSize) private var textSize
    init(_ text: String, size: CGFloat = 16, weight: Font.Weight = .regular, on: Binding<Bool>) {
        (self.text, self.size, self.weight) = (text, size, weight)
        _on = on
    }

    var body: some View {
        Group {
            if textSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 8) {
                    label.accessibilityHidden(true)
                    Toggle(text, isOn: $on).labelsHidden()
                }
            } else {
                Toggle(isOn: $on) { label }
            }
        }
        .tint(Look.accent).padding(.vertical, 8).frame(minHeight: 56)
    }

    private var label: some View {
        Text(text).sized(size, weight).foregroundStyle(Look.text).fixedSize(horizontal: false, vertical: true)
    }
}

struct Field: ViewModifier {
    let focused: Bool
    func body(content: Content) -> some View {
        content.sized(16).foregroundStyle(Look.text).padding(.horizontal, 16).padding(.vertical, 12).frame(minHeight: 52)
            .background(Look.field, in: .rect(cornerRadius: 14))
            .overlay { RoundedRectangle(cornerRadius: 14).stroke(focused ? Look.accent : Look.fieldLine, lineWidth: focused ? 2 : 1) }
    }
}

/// A tick, an empty circle or a cross, as in front of Android's permissions and insertions.
struct Mark: View {
    enum Kind { case ok, todo, missed }
    let kind: Kind
    var size: CGFloat = 24
    var body: some View {
        Canvas { context, box in
            context.scaleBy(x: box.width / 24, y: box.height / 24)
            let round = StrokeStyle(lineWidth: 2.4, lineCap: .round, lineJoin: .round)
            switch kind {
            case .ok:
                context.stroke(Path { $0.move(to: .init(x: 5.5, y: 12.6)); $0.addLine(to: .init(x: 10, y: 17)); $0.addLine(to: .init(x: 18.5, y: 7.5)) },
                               with: .color(Look.good), style: round)
            case .todo: context.stroke(Path(ellipseIn: .init(x: 4.5, y: 4.5, width: 15, height: 15)), with: .color(Look.todo), lineWidth: 2)
            case .missed:
                context.stroke(Path { $0.move(to: .init(x: 7, y: 7)); $0.addLine(to: .init(x: 17, y: 17)); $0.move(to: .init(x: 17, y: 7)); $0.addLine(to: .init(x: 7, y: 17)) },
                               with: .color(Look.bad), style: round)
            }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

/// Side by side, or below each other when the text is very large.
struct Beside<Content: View>: View {
    var spacing: CGFloat = 8
    @ViewBuilder let content: Content
    @Environment(\.dynamicTypeSize) private var size
    var body: some View {
        let layout = size.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: spacing)) : AnyLayout(HStackLayout(spacing: spacing))
        layout { content }
    }
}
