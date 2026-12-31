import CoreGraphics
import Foundation

/// The shapes, colours and timings of the dot, the same as on Android (DotArt.kt) and the PC
/// (localflow/dotart.py). Lengths are in units: the dot is `size` units wide on every screen.
///
/// Every mark is `count` round strokes, so any mark can melt into any other.
enum DotArt {
    static let size = 26.0
    static let count = 20

    /// From the X to the tick when the pill is open.
    static let run = 123.5

    static let morphMs = 180.0      // one mark melting into the next
    static let flashMs = 450.0      // the tick arrives bright and settles
    static let alertMs = 1400.0     // two slow pulses when something went wrong
    static let openMs = 220.0
    static let closeMs = 200.0
    static let lightMs = 100.0      // a button lighting up under the finger
    static let barMs = 90.0         // the waveform moves on by one bar

    static let faceTop = Ink(0x2D3746)
    static let faceBottom = Ink(0x171E2A)
    static let ink = Ink(0xE3E9F1)
    static let hot = Ink(0xFFE9D6)
    static let call = Ink(0xFF4C45)
    static let orange = Ink(0xFF9838)

    /// Half the length of the orange plate in the open pill, without its round ends.
    static let plateRun = 34.0
    static let plateR = 9.0
    private static let wavePitch = 3.8

    struct Ink: Equatable {
        var r, g, b: Double
        init(_ r: Double, _ g: Double, _ b: Double) { (self.r, self.g, self.b) = (r, g, b) }
        init(_ hex: Int) { self.init(Double(hex >> 16 & 255) / 255, Double(hex >> 8 & 255) / 255, Double(hex & 255) / 255) }

        func mixed(_ to: Ink, _ k: Double) -> Ink { Ink(mix(r, to.r, k), mix(g, to.g, k), mix(b, to.b, k)) }
        /// Spilled light is purer than its source.
        var pure: Ink { Ink(pow(r, 1.7), pow(g, 1.7), pow(b, 1.7)) }
        func cg(_ alpha: Double = 1) -> CGColor { CGColor(srgbRed: r, green: g, blue: b, alpha: min(max(alpha, 0), 1)) }
    }

    /// One round stroke; its half width goes from r0 to r1.
    struct Stroke: Equatable { var x0 = 0.0, y0 = 0.0, x1 = 0.0, y1 = 0.0, r0 = 0.0, r1 = 0.0 }

    static func colour(_ state: DotState) -> Ink {
        switch state {
        case .asleep, .paused: return Ink(0x8792A3)
        case .loading: return Ink(0x5AA7FF)
        case .ready: return Ink(0xC6D1DF)
        case .listening: return Ink(0xFF5A52)
        case .handsfree: return orange
        case .processing: return Ink(0x62ADFF)
        case .done: return Ink(0x35D97F)
        case .error: return Ink(0xFF6058)
        }
    }

    /// How far it has moved after the part `p` of the time: a soft start, quick, and a long soft landing.
    static func ease(_ p: Double) -> Double {
        let q = 1 - min(max(p, 0), 1)
        return 1 - q * q * q * q * (1 + 4 * (1 - q))
    }

    static func smooth(_ low: Double, _ high: Double, _ v: Double) -> Double {
        let k = min(max((v - low) / (high - low), 0), 1)
        return k * k * (3 - 2 * k)
    }

    static func mix(_ a: Double, _ b: Double, _ k: Double) -> Double { a + (b - a) * k }

    /// 0 to 1 for the level of the microphone (RMS), by ear: a quiet voice moves the bars visibly too.
    static func loudness(_ rms: Float) -> Float {
        let quiet: Float = 0.001    // shows as nothing: a silent room on a phone microphone
        let loud: Float = 0.12      // shows as full
        return min(max(log10(max(rms, 1e-6) / quiet) / log10(loud / quiet), 0), 1)
    }

    // ---------------------------------------------------------------- marks
    private static func line(
        _ n: Int, _ x0: Double, _ y0: Double, _ x1: Double, _ y1: Double, _ w0: Double, _ thinner: Double? = nil
    ) -> [Stroke] {
        let w1 = thinner ?? w0
        return (0..<n).map { i -> Stroke in
            let a = Double(i) / Double(n), b = Double(i + 1) / Double(n)
            return Stroke(x0: mix(x0, x1, a), y0: mix(y0, y1, a), x1: mix(x0, x1, b), y1: mix(y0, y1, b),
                          r0: mix(w0, w1, a) / 2, r1: mix(w0, w1, b) / 2)
        }
    }

    private static let ready = line(count, 0, 0, 0, 0, 6.4)
    static let tick = line(7, -4.9, 0.5, -1.5, 3.9, 2.3) + line(13, -1.5, 3.9, 5, -3.5, 2.3)
    private static let alert = line(14, 0, -5.1, 0, 0.9, 3.6, 2.8) + line(6, 0, 5.1, 0, 5.1, 3.5)
    static let cross = line(10, -4.1, -4.1, 4.1, 4.1, 2.2) + line(10, 4.1, -4.1, -4.1, 4.1, 2.2)

    /// The point of `ready` without its light: a thin ring.
    private static let hollow: [Stroke] = (0..<count).map { i -> Stroke in
        let a = 2 * Double.pi * Double(i) / Double(count), b = 2 * Double.pi * Double(i + 1) / Double(count)
        return Stroke(x0: 4 * cos(a), y0: 4 * sin(a), x1: 4 * cos(b), y1: 4 * sin(b), r0: 0.8, r1: 0.8)
    }

    /// A big circle minus a small one: strokes along the line halfway between the two edges.
    private static let moon: [Stroke] = {
        let big = 6.2, small = 5.1, dx = 2.9, dy = -2.5
        let d = hypot(dx, dy), total = big + small
        let square = total * total - d * d
        let tip = acos(min(max((total - square / (2 * big)) / d, -1), 1))
        let turn = atan2(dy, dx)
        func at(_ i: Int) -> (x: Double, y: Double, r: Double) {
            let a = 2 * Double.pi - tip - (2 * Double.pi - 2 * tip) * Double(i) / Double(count)
            let r = square / (2 * (total - d * cos(a)))
            return (r * cos(a + turn) + 0.5, r * sin(a + turn) - 0.3, max(big - r, 0))
        }
        return (0..<count).map { i -> Stroke in
            let p = at(i), q = at(i + 1)
            return Stroke(x0: p.x, y0: p.y, x1: q.x, y1: q.y, r0: p.r, r1: q.r)
        }
    }()

    private static let voice = [8.0, 13, 17, 12, 7]
    private static let voiceSmall = [8.0, 12, 7]

    /// Voice bars. On the closed dot a few bars that ripple slowly in silence and stand tall and uneven while
    /// someone speaks. As the pill opens (`open` to 1) more bars sprout between them to make the waveform
    /// `wave` (loudness, oldest first), which has moved on by the part `step` of a bar.
    private static func bars(_ heights: [Double], _ level: Double, _ t: Double, _ open: Double, _ wave: [Double], _ step: Double) -> [Stroke] {
        let n = heights.count, middle = Double(count) / 2
        return (0..<count).map { i -> Stroke in
            let g = i * n / count
            let gd = Double(g), id = Double(i)
            let calm: Double = 2 + 0.3 * heights[g] + 1.3 * sin(4.5 * t - 1.2 * gd)
            let beat = Double(9 + (5 * g) % 7)
            let speech: Double = heights[g] * (0.7 + 0.3 * sin(beat * t + 2.4 * gd))
            let shut: Double = max(1, (calm + max(0, speech - calm) * level) / 2)
            var x = 4 * Double(g - n / 2), half = shut, r = 1.0
            if open > 0 {
                let along: Double = id + 1 - step - middle
                let edge: Double = min(max((middle - abs(along)) / 1.5, 0), 1)
                let tall: Double = max(1, 1.35 + 0.35 * sin(4.5 * t - 0.7 * id) + 6.6 * wave[i])
                x = mix(x, along * wavePitch, open)
                let first = i == (g * count + count / 2) / n
                let grown = first ? 1 : smooth(0.4, 0.9, open)
                r = mix(1, 1.05 * edge, open) * grown
                half = max(r, mix(shut, tall * edge, open) * grown)
            }
            let reach = max(0, half - r)
            return Stroke(x0: x, y0: -reach, x1: x, y1: reach, r0: r, r1: r)
        }
    }

    /// The mark of `state`, `t` seconds after it began. With `still` nothing moves by itself.
    static func mark(_ state: DotState, t: Double, level: Double, open: Double, wave: [Double], step: Double, still: Bool) -> [Stroke] {
        switch state {
        case .listening: return bars(voice, level, still ? stillT : t, open, wave, step)
        case .handsfree: return bars(voiceSmall, level, still ? stillT : t, open, wave, step)
        case .processing:
            return (0..<count).map { i -> Stroke in
                let g = Double(i * 3 / count - 1)
                let y: Double = still ? 0 : 1 - 3 * max(0, sin(2 * Double.pi * (t / 0.8 - g * 0.16 - 0.1)))
                return Stroke(x0: 5.6 * g, y0: y, x1: 5.6 * g, y1: y, r0: 1.9, r1: 1.9)
            }
        case .loading:
            let turn: Double = still ? -90 : 360 * t / 1.5 - 90
            return (0..<count).map { i -> Stroke in
                let p = Double(i) / Double(count), q = Double(i + 1) / Double(count)
                let a = (turn + 110 * p) * Double.pi / 180, b = (turn + 110 * q) * Double.pi / 180
                return Stroke(x0: 6.2 * cos(a), y0: 6.2 * sin(a), x1: 6.2 * cos(b), y1: 6.2 * sin(b), r0: 0.6 + 0.6 * p, r1: 0.6 + 0.6 * q)
            }
        case .done: return tick
        case .error: return alert
        case .paused: return moon
        case .ready: return ready
        case .asleep: return hollow
        }
    }

    /// A moment of the voice bars that looks good standing still.
    private static let stillT = 0.42

    // ---------------------------------------------------------------- light
    /// How much of its light a shape spills onto the face at the distance `d` from its edge.
    static func spill(_ d: Double) -> Double { exp(-max(d, 0) / 2.4) }

    /// Darkness of the shadow at the distance `d` outside the edge of the surface.
    static func shadow(_ d: Double) -> Double { 0.42 * pow(smooth(4.5, -4.5, d), 1.5) }
}
