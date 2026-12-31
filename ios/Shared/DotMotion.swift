import Foundation

/// What the dot is doing at a given moment: which mark it shows, how far that mark has melted out of the
/// previous one, how far the pill is open and how loud the voice is. The same as DotMotion.kt. Times are
/// milliseconds on any clock that does not jump.
///
/// `speed` 0 means that nothing moves by itself and every change is immediate (Reduce Motion).
final class DotMotion {
    var speed: Double
    private(set) var state = DotState.ready
    private var since = 0.0

    // The mark that is melting away, as it looked when the state changed.
    private var fromStrokes: [DotArt.Stroke] = []
    private var fromColour = DotArt.ink
    private var fromPlate = 0.0, fromTrack = 0.0
    private var melting = false

    private struct Slide { var from = 0.0, to = 0.0, at = 0.0 }
    private var opening = Slide(), cancelling = Slide()

    private var target = 0.0                                   // loudness of the last sample
    private var wave = [Double](repeating: 0, count: DotArt.count)     // oldest first
    private var barAt = 0.0, levelAt = 0.0

    // ---------------------------------------------------------------- the picture, filled in by `at`
    private(set) var strokes: [DotArt.Stroke] = []
    private(set) var colour = DotArt.ink
    private(set) var plate = 0.0, track = 0.0, bloom = 0.0, open = 0.0
    /// How far the X is lit by a finger that would throw the recording away.
    private(set) var cancel = 0.0
    /// Loudness on show: up at once, down slowly, like the needle of a level meter.
    private(set) var level = 0.0

    init(speed: Double = 1) {
        self.speed = speed
        at(0)
    }

    func go(_ next: DotState, _ now: Double) {
        guard next != state else { return }
        at(now)
        (fromStrokes, fromColour, fromPlate, fromTrack) = (strokes, colour, plate, track)
        melting = true
        state = next
        since = now
        if !voice { target = 0 }
    }

    func open(_ yes: Bool, _ now: Double) {
        let to = yes ? 1.0 : 0
        guard to != opening.to else { return }
        opening = Slide(from: openAt(now), to: to, at: now)
        if yes {
            forget(now)
            target = 0
            level = 0
        } else {
            overCancel(false, now)
        }
    }

    func overCancel(_ yes: Bool, _ now: Double) {
        let to = yes ? 1.0 : 0
        guard to != cancelling.to else { return }
        cancelling = Slide(from: cancelAt(now), to: to, at: now)
    }

    /// One loudness of the microphone, 0 to 1.
    func hear(_ loudness: Double, _ now: Double) {
        target = min(max(loudness, 0), 1)
        guard speed == 0 else { return }
        level = target
        if now - barAt >= DotArt.barMs { shift(now) }
        wave[wave.count - 1] = max(wave[wave.count - 1], level)
    }

    private func shift(_ at: Double) {
        wave.removeFirst()
        wave.append(0)
        barAt = at
    }

    private func forget(_ now: Double) {
        wave = [Double](repeating: 0, count: DotArt.count)
        barAt = now
    }

    private func part(_ from: Double, _ ms: Double, _ now: Double) -> Double {
        speed == 0 ? 1 : min(max((now - from) / (ms * speed), 0), 1)
    }

    private func openAt(_ now: Double) -> Double {
        DotArt.mix(opening.from, opening.to, DotArt.ease(part(opening.at, opening.to > 0 ? DotArt.openMs : DotArt.closeMs, now)))
    }

    private func cancelAt(_ now: Double) -> Double {
        DotArt.mix(cancelling.from, cancelling.to, part(cancelling.at, DotArt.lightMs, now))
    }

    private var voice: Bool { state == .listening || state == .handsfree }

    /// False once the picture stays as it is: a dot that does not move costs nothing.
    func moves(_ now: Double) -> Bool {
        if speed == 0 { return false }
        if part(opening.at, DotArt.openMs, now) < 1 || part(cancelling.at, DotArt.lightMs, now) < 1 { return true }
        switch state {
        case .loading, .listening, .handsfree, .processing: return true
        case .done: return now - since < DotArt.flashMs + 50
        case .error: return now - since < DotArt.alertMs + 50
        case .ready, .paused, .asleep: return melting && part(since, DotArt.morphMs, now) < 1
        }
    }

    /// Works out the picture for the moment `now`.
    func at(_ now: Double) {
        let still = speed == 0
        let t = max(0, now - since)
        open = openAt(now)
        cancel = cancelAt(now)
        if !still {
            let step = min(100, max(0, now - levelAt)) / 1000
            level += (target - level) * min(1, step * (target > level ? 30 : 9))
            levelAt = now
            if now - barAt > DotArt.barMs * Double(wave.count) { forget(now) }
            while now - barAt >= DotArt.barMs { shift(barAt + DotArt.barMs) }
            if voice { wave[wave.count - 1] = max(wave[wave.count - 1], level) }
        }
        let moved = still ? 0.5 : min(max((now - barAt) / DotArt.barMs, 0), 1)

        strokes = DotArt.mark(state, t: t / 1000, level: level, open: open, wave: wave, step: moved, still: still)
        colour = DotArt.colour(state)
        plate = state == .handsfree ? 1 : 0
        track = state == .loading ? 1 : 0

        let p = part(since, DotArt.morphMs, now)
        if p >= 1 { melting = false }
        if melting { melt(1 - (1 - p) * (1 - p) * (1 - p)) }

        switch state {
        case .listening, .handsfree: bloom = 0.2 + 0.22 * level
        case .paused, .asleep: bloom = 0
        default: bloom = 0.32
        }
        if !still, state == .done, t < DotArt.flashMs {
            let flash = pow(1 - t / DotArt.flashMs, 2)
            colour = colour.mixed(DotArt.Ink(0xFFFFFF), 0.6 * flash)
            bloom += 0.4 * flash
        }
        if !still, state == .error, t < DotArt.alertMs {
            bloom += 0.4 * (0.5 - 0.5 * cos(4 * Double.pi * t / DotArt.alertMs))
        }
    }

    private func melt(_ k: Double) {
        let late = k * k * k, soon = 1 - (1 - k) * (1 - k) * (1 - k)
        // Strokes get thin at once and thick only at the end, so they never clump on the way.
        func thick(_ a: Double, _ b: Double) -> Double { DotArt.mix(a, b, b > a ? late : soon) }
        for i in strokes.indices {
            let a = fromStrokes[i], b = strokes[i]
            var s = DotArt.Stroke()
            s.x0 = DotArt.mix(a.x0, b.x0, k)
            s.y0 = DotArt.mix(a.y0, b.y0, k)
            s.x1 = DotArt.mix(a.x1, b.x1, k)
            s.y1 = DotArt.mix(a.y1, b.y1, k)
            s.r0 = thick(a.r0, b.r0)
            s.r1 = thick(a.r1, b.r1)
            strokes[i] = s
        }
        colour = fromColour.mixed(colour, k)
        plate = fromPlate * (1 - k) * (1 - k) + plate * k
        track = fromTrack * (1 - k) + track * k
    }
}
