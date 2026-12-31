import CoreGraphics
import Foundation

/// Draws one moment of a `DotMotion`: a dark, softly lit surface with one luminous mark on it, stretched to
/// both sides into the recording pill when that is open. The X is always on the left and the tick on the
/// right. Everything is a shape in units, so it is sharp at any size. The same as DotPainter.kt.
enum DotPainter {
    private static let r = DotArt.size / 2
    private static let shadowDown = 1.4, shadowFar = 4.5, hair = 0.5, rimWidth = 0.8, glow = 6.6
    private static let black = DotArt.Ink(0x000000), white = DotArt.Ink(0xFFFFFF)
    private static let far = r + shadowFar

    private static func gradient(_ n: Int, _ colour: (Double) -> CGColor) -> CGGradient {
        let stops = (0...n).map { CGFloat($0) / CGFloat(n) }
        let colours = stops.map { colour(Double($0)) } as CFArray
        return CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colours, locations: stops)!
    }

    private static let shadowCap = gradient(24) { black.cg(DotArt.shadow(far * $0 - r)) }
    private static let shadowSide = gradient(48) { black.cg(DotArt.shadow(far * abs(2 * $0 - 1) - r)) }
    private static let face = gradient(1) { $0 == 0 ? DotArt.faceTop.cg() : DotArt.faceBottom.cg() }
    private static let rim = gradient(1) { white.cg($0 == 0 ? 0.32 : 0.13) }
    private static let dish = gradient(24) { black.cg(0.24 * DotArt.smooth(13, 4, r * $0)) }
    private static let pool = gradient(12) { DotArt.call.pure.cg(DotArt.smooth(12.5, 1, 12.5 * $0)) }

    /// Draws the picture `m` holds with its middle at `middle`, `unit` points to a unit, `scale` pixels to a point.
    static func draw(_ c: CGContext, _ m: DotMotion, middle: CGPoint, unit: Double, scale: Double) {
        let half = m.open * DotArt.run / 2
        c.saveGState()
        c.translateBy(x: middle.x, y: middle.y)
        c.scaleBy(x: unit, y: unit)
        c.setLineCap(.round)
        c.setLineJoin(.round)

        shadow(c, half)
        c.addPath(pill(half, hair))                            // a dark hairline, for white pages
        c.setFillColor(black.cg(0.34))
        c.fillPath()

        let top = CGPoint(x: 0, y: -r), bottom = CGPoint(x: 0, y: r)
        c.addPath(pill(half, 0))
        c.clip()
        c.drawLinearGradient(face, start: top, end: bottom, options: [])
        dish(c, 0, 1 - m.open)                                 // the mark sits in a shallow dish
        dish(c, -half, m.open)                                 // and in the pill each button does
        dish(c, half, m.open)
        c.saveGState()
        c.addPath(pill(half, -rimWidth / 2).copy(strokingWithWidth: rimWidth, lineCap: .round, lineJoin: .round, miterLimit: 1))
        c.clip()
        c.drawLinearGradient(rim, start: top, end: bottom, options: [])
        c.restoreGState()

        // Fine enough not to be seen one by one.
        let rings = min(max(Int((glow * unit * scale / 3).rounded()), 8), 28)
        buttons(c, m, half)
        mark(c, m, rings)
        c.restoreGState()
    }

    private static func pill(_ half: Double, _ grow: Double) -> CGPath {
        let box = CGRect(x: -half - r - grow, y: -r - grow, width: 2 * (half + r + grow), height: 2 * (r + grow))
        // Half the height exactly is more than CGPath accepts after rounding.
        let corner = r + grow - 1e-6
        return CGPath(roundedRect: box, cornerWidth: corner, cornerHeight: corner, transform: nil)
    }

    private static func dish(_ c: CGContext, _ x: Double, _ strength: Double) {
        guard strength > 0 else { return }
        let at = CGPoint(x: x, y: 0)
        c.saveGState()
        c.setAlpha(strength)
        c.drawRadialGradient(dish, startCenter: at, startRadius: 0, endCenter: at, endRadius: r, options: [])
        c.restoreGState()
    }

    private static func shadow(_ c: CGContext, _ half: Double) {
        func cap(_ x: Double) {
            let at = CGPoint(x: x, y: shadowDown)
            c.drawRadialGradient(shadowCap, startCenter: at, startRadius: 0, endCenter: at, endRadius: far, options: [])
        }
        if half == 0 { return cap(0) }
        // The pieces of the shadow meet on the edge of a pixel, or that pixel would be painted twice.
        func snap(_ x: Double) -> Double {
            var at = c.convertToDeviceSpace(CGPoint(x: x, y: 0))
            at.x.round()
            return c.convertToUserSpace(at).x
        }
        func part(_ from: Double, _ to: Double, _ paint: () -> Void) {
            c.saveGState()
            c.clip(to: CGRect(x: from, y: shadowDown - far, width: to - from, height: 2 * far))
            paint()
            c.restoreGState()
        }
        let left = snap(-half), right = snap(half)
        part(-half - far - 1, left) { cap(-half) }
        part(right, half + far + 1) { cap(half) }
        part(left, right) {
            c.drawLinearGradient(
                shadowSide, start: CGPoint(x: 0, y: shadowDown - far), end: CGPoint(x: 0, y: shadowDown + far), options: [])
        }
    }

    private static func mark(_ c: CGContext, _ m: DotMotion, _ rings: Int) {
        let dim = 0.75 * m.cancel                              // a recording about to be thrown away goes dark
        var ink = m.colour.mixed(DotArt.Ink(0x5C6675), dim)
        var bloom = m.bloom * (1 - dim)
        if m.track > 0 {
            c.setStrokeColor(ink.cg(0.2 * m.track))
            c.setLineWidth(2)
            c.strokeEllipse(in: CGRect(x: -6.2, y: -6.2, width: 12.4, height: 12.4))
        }
        if m.plate > 0 {                                       // hands-free goes on by itself, so it stands out most
            let orange = DotArt.orange.mixed(DotArt.Ink(0x7A6A5C), dim)
            let wide = DotArt.plateR * m.plate
            let half = DotArt.plateRun * m.open * m.plate + 0.01
            let path = CGMutablePath()
            path.move(to: CGPoint(x: -half, y: 0))
            path.addLine(to: CGPoint(x: half, y: 0))
            shine(c, path, orange.pure, wide, bloom, rings)
            stroke(c, path, orange.cg(), 2 * wide)
            for i in 1...6 {                                   // hotter towards the middle
                stroke(c, path, DotArt.hot.cg(0.04 * (1 - dim)), 2 * (wide - Double(i) * 0.5))
            }
            ink = ink.mixed(DotArt.faceBottom, m.plate)
            bloom *= 1 - m.plate
        }
        strokes(c, m.strokes, ink, bloom, rings)
    }

    private static func stroke(_ c: CGContext, _ path: CGPath, _ colour: CGColor, _ width: Double) {
        guard width > 0 else { return }
        c.addPath(path)
        c.setStrokeColor(colour)
        c.setLineWidth(width)
        c.strokePath()
    }

    /// All strokes in one colour, their light first.
    private static func strokes(_ c: CGContext, _ all: [DotArt.Stroke], _ ink: DotArt.Ink, _ bloom: Double, _ rings: Int) {
        let path = CGMutablePath()
        var sum = 0.0, n = 0.0, low = Double.infinity, high = 0.0
        for s in all {
            let wide = (s.r0 + s.r1) / 2
            low = min(low, wide)
            high = max(high, wide)
            if wide < 0.3 { continue }
            path.move(to: CGPoint(x: s.x0, y: s.y0))
            path.addLine(to: CGPoint(x: s.x1 + 0.01, y: s.y1)) // never empty, so a point becomes a dot
            sum += wide
            n += 1
        }
        if n > 0, bloom > 0 { shine(c, path, ink.pure, sum / n, bloom, rings) }
        if high - low < 0.01 { return stroke(c, path, ink.cg(), 2 * high) }
        c.setStrokeColor(ink.cg())
        for s in all {
            let parts = 1 + Int(abs(s.r1 - s.r0) / 0.06)       // a stroke that gets thinner, in small steps
            for i in 0..<parts {
                let a = Double(i) / Double(parts), b = Double(i + 1) / Double(parts)
                let wide = DotArt.mix(s.r0, s.r1, (a + b) / 2)
                if wide < 0.03 { continue }
                c.setLineWidth(2 * wide)
                c.move(to: CGPoint(x: DotArt.mix(s.x0, s.x1, a), y: DotArt.mix(s.y0, s.y1, a)))
                c.addLine(to: CGPoint(x: DotArt.mix(s.x0, s.x1, b) + 0.01, y: DotArt.mix(s.y0, s.y1, b)))
                c.strokePath()
            }
        }
    }

    /// The light that `path`, drawn with the half width `wide`, spills on the face: rings that add up.
    private static func shine(_ c: CGContext, _ path: CGPath, _ colour: DotArt.Ink, _ wide: Double, _ bloom: Double, _ rings: Int) {
        let step = glow / Double(rings)
        var shown = 0.0
        c.saveGState()
        c.setBlendMode(.screen)
        for i in stride(from: rings, through: 1, by: -1) {
            // In whole parts of 255, so that rounding does not add up.
            let light = DotArt.spill((Double(i) - 0.5) * step) - DotArt.spill(glow)
            let here = (255 * bloom * light).rounded()
            if here <= shown { continue }
            stroke(c, path, colour.cg((here - shown) / 255), 2 * (wide + Double(i) * step))
            shown = here
        }
        c.restoreGState()
    }

    // ---------------------------------------------------------------- the X and the tick
    private static func buttons(_ c: CGContext, _ m: DotMotion, _ half: Double) {
        let end = DotArt.run / 2
        let shown = DotArt.smooth(end - 14, end, half)         // the ends of the pill uncover them
        guard shown > 0 else { return }
        let x = end - 5 * (1 - shown)
        button(c, x, DotArt.tick, 0, shown * (1 - 0.6 * m.cancel))
        button(c, -x, DotArt.cross, m.cancel, shown)
    }

    private static func button(_ c: CGContext, _ x: Double, _ shape: [DotArt.Stroke], _ lit: Double, _ shown: Double) {
        c.saveGState()
        c.translateBy(x: x, y: 0)
        if lit > 0 {
            c.saveGState()
            c.setBlendMode(.screen)
            c.setAlpha(0.5 * lit * shown)
            c.drawRadialGradient(pool, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 12.5, options: [])
            c.restoreGState()
        }
        let path = CGMutablePath()
        for s in shape {
            path.move(to: CGPoint(x: s.x0, y: s.y0))
            path.addLine(to: CGPoint(x: s.x1, y: s.y1))
        }
        c.scaleBy(x: 1 + 0.12 * lit, y: 1 + 0.12 * lit)
        stroke(c, path, DotArt.ink.mixed(DotArt.call, lit).cg(shown * (0.82 + 0.18 * lit)), 2 * shape[0].r0)
        c.restoreGState()
    }
}
