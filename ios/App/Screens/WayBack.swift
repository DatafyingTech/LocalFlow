import SwiftUI

/// Shown when the dot in the keyboard has opened the app. iOS gives an app no way to go back by itself.
struct WayBack: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        let on = model.coordinator.listening
        GeometryReader { box in
            ScrollView {
                VStack(spacing: 14) {
                    DotView(state: on ? .ready : .loading).frame(width: 124, height: 124)
                    VStack(spacing: 10) {
                        Text(on ? "Listening is on" : "One moment").sized(28, .semibold, like: .title).foregroundStyle(Look.text).accessibilityAddTraits(.isHeader)
                        Text(on ? "Swipe back to your app and tap the dot" : "Getting the microphone ready").sized(18, like: .body).foregroundStyle(Look.text)
                    }
                    SwipePicture().frame(maxWidth: 300).padding(.vertical, 10)
                    Soft("Swipe right along the bottom edge of the screen. Or tap the small arrow at the top left, if there is one.")
                    Soft(until)
                    Button("Stay in LocalFlow") { model.showsWayBack = false }.buttonStyle(Press(kind: .tonal)).padding(.top, 10)
                }
                .multilineTextAlignment(.center)
                .padding(24).frame(maxWidth: 480).frame(maxWidth: .infinity, minHeight: box.size.height)
            }
        }
        .background(Look.page.ignoresSafeArea())
    }

    private var until: String {
        let time = model.coordinator.until.map { "until \($0.formatted(date: .omitted, time: .shortened)), longer when you dictate" } ?? "until you switch it off"
        return "The microphone stays ready \(time). Whatever is said outside a dictation is thrown away at once."
    }
}

/// The lower end of an iPhone and a finger that slides to the right along its edge.
private struct SwipePicture: View {
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        TimelineView(.animation(paused: still)) { time in
            let turn = time.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 2.4) / 1.5
            Canvas { context, box in Self.draw(context, box, still ? 0.72 : min(1, turn), fade: still ? 1 : Self.fade(turn)) }
        }
        .frame(height: 150)
        .accessibilityHidden(true)
    }

    private static func fade(_ turn: Double) -> Double { turn > 1 ? max(0, 1 - (turn - 1) * 3) : min(1, 6 * turn) }

    private static func draw(_ canvas: GraphicsContext, _ box: CGSize, _ p: Double, fade: Double) {
        var context = canvas
        let w = box.width, edge = box.height - 26, bar = edge - 14, y = bar - 30
        var phone = Path()
        phone.move(to: CGPoint(x: 14, y: 0))
        phone.addLine(to: CGPoint(x: 14, y: edge - 38))
        phone.addQuadCurve(to: CGPoint(x: 52, y: edge), control: CGPoint(x: 14, y: edge))
        phone.addLine(to: CGPoint(x: w - 52, y: edge))
        phone.addQuadCurve(to: CGPoint(x: w - 14, y: edge - 38), control: CGPoint(x: w - 14, y: edge))
        phone.addLine(to: CGPoint(x: w - 14, y: 0))
        context.fill(phone, with: .color(Look.card))
        context.stroke(phone, with: .color(Look.todo), style: StrokeStyle(lineWidth: 4, lineCap: .round))
        context.stroke(line([CGPoint(x: w * 0.34, y: bar), CGPoint(x: w * 0.66, y: bar)]), with: .color(Look.text),
                       style: StrokeStyle(lineWidth: 5, lineCap: .round))

        let x = w * (0.3 + 0.42 * (1 - pow(1 - p, 3)))
        context.opacity = fade
        context.stroke(line([CGPoint(x: w * 0.3, y: y), CGPoint(x: x, y: y)]), with: .color(Look.accent.opacity(0.35)),
                       style: StrokeStyle(lineWidth: 8, lineCap: .round))
        context.stroke(line([CGPoint(x: x + 24, y: y - 9), CGPoint(x: x + 34, y: y), CGPoint(x: x + 24, y: y + 9)]), with: .color(Look.accent),
                       style: StrokeStyle(lineWidth: 4, lineCap: .round, lineJoin: .round))
        context.fill(Path(ellipseIn: CGRect(x: x - 15, y: y - 15, width: 30, height: 30)), with: .color(Look.accent))
    }

    private static func line(_ points: [CGPoint]) -> Path { Path { $0.addLines(points) } }
}
