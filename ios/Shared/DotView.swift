import SwiftUI
import UIKit

/// The dot on a screen of the app or in a widget, as large as it is given room. It only draws. `open` shows
/// the recording pill, which is wider than high. A widget cannot move: there `still` has to be true.
struct DotView: View {
    var state: DotState
    var level: Float = 0
    var still = false
    var open = false
    @Environment(\.accessibilityReduceMotion) private var calm
    @Environment(\.displayScale) private var sharp

    /// Room for the dot and its shadow, in units.
    static let room = 38.0

    init(state: DotState, level: Float = 0, still: Bool = false, open: Bool = false) {
        (self.state, self.level, self.still, self.open) = (state, level, still, open)
    }

    var body: some View {
        Group {
            if still {
                // Not a Canvas: that one records the strokes and draws small round ones with corners.
                GeometryReader { space in
                    Image(uiImage: Self.picture(Self.standing(state, Double(level), open), space.size, open: open, scale: sharp))
                }
            } else {
                Living(state: state, level: level, open: open, speed: calm ? 0 : 1)
            }
        }
        .accessibilityHidden(true)
    }

    /// A picture of a state that does not move, with a voice of that loudness all along the pill.
    static func standing(_ state: DotState, _ level: Double, _ open: Bool) -> DotMotion {
        let motion = DotMotion(speed: 0)
        motion.go(state, 0)
        motion.open(open, 0)
        for i in 1...DotArt.count { motion.hear(level, Double(i) * DotArt.barMs) }
        motion.at(Double(DotArt.count) * DotArt.barMs)
        return motion
    }

    static func picture(_ motion: DotMotion, _ size: CGSize, open: Bool, scale: CGFloat) -> UIImage {
        guard size.width > 0, size.height > 0 else { return UIImage() }
        let format = UIGraphicsImageRendererFormat()
        format.scale = scale
        format.opaque = false
        return UIGraphicsImageRenderer(size: size, format: format).image { c in
            DotPainter.draw(
                c.cgContext, motion, middle: CGPoint(x: size.width / 2, y: size.height / 2), unit: LiveDot.unit(in: size, open), scale: scale)
        }
    }

    private struct Living: UIViewRepresentable {
        var state: DotState, level: Float, open: Bool, speed: Double

        func makeUIView(context: Context) -> LiveDot {
            let dot = LiveDot()
            dot.isUserInteractionEnabled = false
            return dot
        }

        func updateUIView(_ dot: LiveDot, context: Context) {
            dot.motion.speed = speed
            dot.show(state, open: open)
            dot.hear(level)
        }
    }
}

/// The dot that moves. It redraws itself only while there is something to see.
final class LiveDot: UIView {
    let census = Census("dot")
    let motion = DotMotion()
    /// Points to a unit; nil fits the dot to the view.
    var unit: Double? { didSet { setNeedsDisplay() } }
    /// What VoiceOver's double tap does, where the dot is a button.
    var fire: (() -> Void)?
    private var opens = false
    private var link: CADisplayLink?

    static var now: Double { CACurrentMediaTime() * 1000 }

    static func unit(in size: CGSize, _ open: Bool) -> Double {
        min(size.width / (DotView.room + (open ? DotArt.run : 0)), size.height / DotView.room)
    }

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        contentMode = .redraw
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    func show(_ state: DotState, open: Bool) {
        opens = open
        motion.go(state, Self.now)
        motion.open(open, Self.now)
        wake()
    }

    func overCancel(_ yes: Bool) {
        motion.overCancel(yes, Self.now)
        wake()
    }

    func hear(_ loudness: Float) {
        motion.hear(Double(loudness), Self.now)
        // With animations switched off nothing redraws by itself; the waveform still follows the voice.
        if motion.speed == 0 { setNeedsDisplay() }
    }

    override func draw(_ rect: CGRect) {
        guard let c = UIGraphicsGetCurrentContext() else { return }
        motion.at(Self.now)
        DotPainter.draw(
            c, motion, middle: CGPoint(x: bounds.midX, y: bounds.midY), unit: unit ?? Self.unit(in: bounds.size, opens),
            scale: Double(contentScaleFactor))
    }

    override func accessibilityActivate() -> Bool {
        guard let fire else { return false }
        fire()
        return true
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window == nil { rest() } else { wake() }
    }

    private func wake() {
        setNeedsDisplay()
        guard link == nil, window != nil, motion.moves(Self.now) else { return }
        let link = CADisplayLink(target: Beat(self), selector: #selector(Beat.tick(_:)))
        link.preferredFrameRateRange = CAFrameRateRange(minimum: 30, maximum: 60, preferred: 60)
        link.add(to: .main, forMode: .common)
        self.link = link
    }

    private func rest() {
        link?.invalidate()
        link = nil
    }

    /// A display link holds on to its target; this one does not hold on to the dot.
    private final class Beat: NSObject {
        weak var dot: LiveDot?
        init(_ dot: LiveDot) { self.dot = dot }

        @objc func tick(_ link: CADisplayLink) {
            guard let dot else { return link.invalidate() }
            dot.setNeedsDisplay()
            if !dot.motion.moves(LiveDot.now) { dot.rest() }
        }
    }
}
