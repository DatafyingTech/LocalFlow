import SwiftUI
import XCTest
@testable import LocalFlow

/// The same expectations as DotMotionTest.kt, and pictures to compare with docs/images/android-dot.png.
final class KeyboardDotTests: XCTestCase {
    func testEasesLikeTheDotOnThePC() {
        XCTAssertEqual(DotArt.ease(0), 0)
        XCTAssertEqual(DotArt.ease(0.25), 0.3672, accuracy: 1e-4)
        XCTAssertEqual(DotArt.ease(0.5), 0.8125, accuracy: 1e-4)
        XCTAssertEqual(DotArt.ease(3), 1)
    }

    func testAQuietVoiceMovesTheBarsToo() {
        XCTAssertEqual(DotArt.loudness(0), 0)
        XCTAssertEqual(DotArt.loudness(0.001), 0, accuracy: 1e-6)
        XCTAssertGreaterThan(DotArt.loudness(0.005), 0.3)
        XCTAssertGreaterThan(DotArt.loudness(0.02), 0.6)
        XCTAssertEqual(DotArt.loudness(0.5), 1)
    }

    func testADotAtRestIsNotRedrawn() {
        for s in [DotState.ready, .paused, .asleep, .done, .error] {
            let m = DotMotion()
            m.go(.processing, 0)
            XCTAssertTrue(m.moves(5000))
            m.go(s, 5000)
            XCTAssertTrue(m.moves(5050))
            m.at(5050)
            XCTAssertFalse(m.moves(7000), "\(s)")
        }
    }

    func testWithAnimationsOffEverythingIsImmediateAndStill() {
        let m = DotMotion(speed: 0)
        m.go(.listening, 0)
        m.open(true, 0)
        m.at(0)
        XCTAssertEqual(m.open, 1)
        XCTAssertFalse(m.moves(0))
        let quiet = m.strokes
        m.at(500)
        XCTAssertEqual(quiet, m.strokes)
        m.hear(0.9, 600)                                        // but the bars still show the voice
        m.at(600)
        XCTAssertNotEqual(quiet, m.strokes)
    }

    func testNothingJumpsWhenTheStateChangesInTheMiddleOfAChange() {
        let m = DotMotion()
        m.go(.handsfree, 1000)
        m.open(true, 1000)
        m.at(1090)
        let before = m.strokes, open = m.open
        m.go(.processing, 1090)
        m.open(false, 1090)
        m.at(1090)
        XCTAssertEqual(open, m.open, accuracy: 1e-6)
        for (a, b) in zip(before, m.strokes) {
            XCTAssertEqual(a.x0, b.x0, accuracy: 1e-6)
            XCTAssertEqual(a.y1, b.y1, accuracy: 1e-6)
            XCTAssertEqual(a.r0, b.r0, accuracy: 1e-6)
        }
    }

    func testTheWaveformKeepsWhatWasSaidForAWhileAndThenForgetsIt() {
        let m = DotMotion()
        m.go(.listening, 0)
        m.open(true, 0)
        func tallest() -> Double { m.strokes.map { $0.y1 - $0.y0 }.max()! }
        for t in stride(from: 0.0, through: 400, by: 20) { m.hear(0.96, t); m.at(t) }
        for t in stride(from: 420.0, through: 900, by: 20) { m.hear(0, t); m.at(t) }
        XCTAssertGreaterThan(tallest(), 8)
        for t in stride(from: 920.0, through: 4000, by: 20) { m.at(t) }
        XCTAssertLessThan(tallest(), 3)
    }

    func testAFrameIsQuickToDraw() {
        let m = DotView.standing(.handsfree, 0.8, true)
        let size = CGSize(width: 240, height: 56)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        _ = UIGraphicsImageRenderer(size: size, format: format).image { c in
            let began = CACurrentMediaTime()
            for _ in 0..<50 { DotPainter.draw(c.cgContext, m, middle: CGPoint(x: 120, y: 28), unit: 1.5, scale: 3) }
            let ms = (CACurrentMediaTime() - began) * 1000 / 50
            print("DOT-FRAME \(ms) ms")
            XCTAssertLessThan(ms, 16)
        }
    }

    // ---------------------------------------------------------------- pictures
    private struct Tile: View {
        var name: String, state: DotState, level: Float = 0, open = false, cancel = false
        var body: some View {
            VStack(spacing: 4) {
                if cancel { OnTheX().frame(width: 240, height: 56) } else {
                    DotView(state: state, level: level, still: true, open: open).frame(width: open ? 240 : 86, height: 86 * (open ? 0.65 : 1))
                }
                Text(name).font(.footnote.bold())
            }
            .frame(maxWidth: .infinity)
        }
    }

    private struct OnTheX: View {
        var body: some View {
            Canvas { context, size in
                let m = DotView.standing(.listening, 0.6, true)
                m.overCancel(true, 5000)
                m.at(5000)
                context.withCGContext { DotPainter.draw($0, m, middle: CGPoint(x: size.width / 2, y: size.height / 2), unit: 1.47, scale: 3) }
            }
        }
    }

    @MainActor private func sheet(_ scheme: ColorScheme) throws -> UIImage {
        let sheet = VStack(spacing: 16) {
            HStack {
                Tile(name: "ready", state: .ready)
                Tile(name: "recording", state: .listening, level: 0.8)
                Tile(name: "hands-free", state: .handsfree, level: 0.8)
                Tile(name: "thinking", state: .processing)
                Tile(name: "asleep", state: .asleep)
            }
            HStack {
                Tile(name: "done", state: .done)
                Tile(name: "error", state: .error)
                Tile(name: "loading", state: .loading)
                Tile(name: "paused", state: .paused)
            }
            HStack {
                Tile(name: "holding", state: .listening, level: 0.8, open: true)
                Tile(name: "hands-free", state: .handsfree, level: 0.8, open: true)
            }
            HStack {
                Tile(name: "a quiet voice", state: .listening, level: 0.25, open: true)
                Tile(name: "on the X", state: .listening, open: true, cancel: true)
            }
        }
        .padding(20).frame(width: 560)
        .background(scheme == .dark ? Color(white: 0.1) : .white)
        .environment(\.colorScheme, scheme)
        let renderer = ImageRenderer(content: sheet)
        renderer.scale = 2
        return try XCTUnwrap(renderer.uiImage)
    }

    @MainActor func testPictures() throws {
        for (name, scheme) in [("dot-light", ColorScheme.light), ("dot-dark", .dark)] {
            let picture = XCTAttachment(image: try sheet(scheme))
            picture.name = name
            picture.lifetime = .keepAlways
            add(picture)
        }
    }
}
