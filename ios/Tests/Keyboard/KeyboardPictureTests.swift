import XCTest

@MainActor final class KeyPlanTests: XCTestCase {
    func testEveryTouchFindsExactlyOneKey() {
        for page in [Typist.Page.letters, .numbers, .symbols] {
            for kind in [KeyPlan.Kind.plain, .email, .address, .search, .handles] {
                for globe in [false, true] {
                    let plan = KeyPlan(size: CGSize(width: 393, height: 216), page: page, kind: kind, globe: globe, edge: globe ? 0 : 3.5), slots = plan.slots
                    for x in stride(from: 0.5, to: 393, by: 3.7) {
                        for y in stride(from: 0.5, to: 216, by: 5.3) {
                            XCTAssertEqual(slots.filter { $0.cell.contains(CGPoint(x: x, y: y)) }.count, 1, "\(page) \(kind) \(x),\(y)")
                        }
                    }
                    for slot in slots { XCTAssertTrue(slot.cell.insetBy(dx: -0.01, dy: -0.01).contains(slot.cap)) }
                }
            }
        }
    }

    func testAllLettersAndSignsAreThere() {
        func texts(_ page: Typist.Page) -> Set<String> {
            Set(KeyPlan(size: CGSize(width: 375, height: 216), page: page).slots.compactMap { if case .text(let t) = $0.key { return t } else { return nil } })
        }
        XCTAssertEqual(texts(.letters), Set("abcdefghijklmnopqrstuvwxyz".map(String.init)))
        XCTAssertTrue(texts(.numbers).isSuperset(of: "0123456789.,?!'-/:;()$&@\"".map(String.init)))
        XCTAssertTrue(texts(.symbols).isSuperset(of: "[]{}#%^*+=_\\|~<>€£¥•".map(String.init)))
    }

    func testTheEndsOfThePill() {
        XCTAssertEqual(BarView.region(0, half: 95), .middle)
        XCTAssertEqual(BarView.region(-60, half: 95), .middle)
        XCTAssertEqual(BarView.region(-95, half: 95), .cross)
        XCTAssertEqual(BarView.region(-140, half: 95), .cross)
        XCTAssertEqual(BarView.region(95, half: 95), .tick)
    }
}

/// Pictures of the keyboard as it is drawn, for every size and state. How it looks inside iOS is in the UI tests.
@MainActor final class KeyboardPictureTests: XCTestCase {
    private final class Desk: DictationField {
        var id: UUID? = UUID()
        var takesLineBreaks = true
        func type(_ text: String) async -> Bool { true }
        func enter() async {}
        func openApp() {}
        func feel() {}
    }

    private struct Scene {
        var status = Status(state: .ready), access = Dictation.Access.full, text: String?, look = KeysView.Look()
        var page = Typist.Page.letters, capital = false, balloon: (Key, Bool)?, holdOnCross = false, tapped = false
    }

    private func picture(_ width: CGFloat, low: Bool = false, dark: Bool, _ scene: Scene) async throws -> UIImage {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let letters = Letters(store: try XCTUnwrap(FileStore(folder)))
        var status = scene.status
        status.beat = Date()
        letters.status = status
        if let text = scene.text { letters.put(Dictated(recording: UUID(), text: text)) }

        let desk = Desk(), paper = Paper()
        paper.capitals = scene.capital ? .sentences : .none
        let dictation = Dictation(box: scene.access == .full ? KeyboardMailbox(store: FileStore(folder)!) : nil, field: desk)
        dictation.access = scene.access
        let bar = BarView(dictation: dictation), typist = Typist(), keys = KeysView(typist: typist)
        dictation.changed = { bar.update() }
        typist.place = paper
        typist.begin(on: .letters)
        typist.turn(to: scene.page)
        keys.look = scene.look

        let top = KeyboardViewController.barHeight(low: low), size = CGSize(width: width, height: KeyboardViewController.height(width: width, low: low))
        let board = UIView(frame: CGRect(origin: .zero, size: size))
        board.overrideUserInterfaceStyle = dark ? .dark : .light
        board.backgroundColor = dark ? UIColor(white: 0.17, alpha: 1) : UIColor(red: 0.82, green: 0.83, blue: 0.86, alpha: 1)
        bar.frame = CGRect(x: 0, y: 0, width: width, height: top)
        keys.frame = CGRect(x: 0, y: top, width: width, height: size.height - top - 2)
        board.addSubview(bar)
        board.addSubview(keys)
        let window = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.windows.first }.first)
        window.addSubview(board)
        defer { board.removeFromSuperview() }
        dictation.appear()
        if status.state == .handsfree || status.state == .listening {
            for i in 0..<20 {                                   // a voice for the waveform
                status.level = Float(0.55 + 0.4 * sin(Double(i) * 0.8))
                status.beat = Date()
                letters.status = status
                dictation.look()
                try await Task.sleep(nanoseconds: 90_000_000)
            }
        } else {
            try await Task.sleep(nanoseconds: 600_000_000)
        }
        if scene.holdOnCross {
            bar.dot.overCancel(true)
            try await Task.sleep(nanoseconds: 200_000_000)
        }
        board.layoutIfNeeded()
        if let (key, others) = scene.balloon { keys.showBalloon(over: key, others: others) }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 2
        return UIGraphicsImageRenderer(size: size, format: format).image { _ in board.drawHierarchy(in: board.bounds, afterScreenUpdates: true) }
    }

    private func attach(_ name: String, _ pictures: [(String, UIImage)], columns: Int) {
        let gap: CGFloat = 12, title: CGFloat = 16
        let wide = pictures.map(\.1.size.width).max()!, high = pictures.map(\.1.size.height).max()!
        let rows = (pictures.count + columns - 1) / columns
        let size = CGSize(width: CGFloat(columns) * (wide + gap) + gap, height: CGFloat(rows) * (high + gap + title) + gap)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 2
        let sheet = UIGraphicsImageRenderer(size: size, format: format).image { c in
            UIColor.gray.setFill()
            c.fill(CGRect(origin: .zero, size: size))
            for (i, (label, picture)) in pictures.enumerated() {
                let at = CGPoint(x: gap + CGFloat(i % columns) * (wide + gap), y: gap + CGFloat(i / columns) * (high + gap + title))
                (label as NSString).draw(at: at, withAttributes: [.font: UIFont.boldSystemFont(ofSize: 12), .foregroundColor: UIColor.white])
                picture.draw(at: CGPoint(x: at.x, y: at.y + title))
            }
        }
        let shot = XCTAttachment(image: sheet)
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    func testStates() async throws {
        let id = UUID()
        let scenes: [(String, Scene)] = [
            ("ready", Scene()),
            ("recording hands-free", Scene(status: Status(state: .handsfree, recording: id))),
            ("holding", Scene(status: Status(state: .listening, recording: id))),
            ("holding, on the X", Scene(status: Status(state: .listening, recording: id), holdOnCross: true)),
            ("writing", Scene(status: Status(state: .processing, recording: id))),
            ("asleep", Scene(status: Status(state: .asleep))),
            ("error", Scene(status: Status(state: .error, message: "Microphone is busy or unavailable"))),
            ("error, kept", Scene(status: Status(state: .error, recording: id, message: "The PC is offline or asleep"))),
            ("offer", Scene(text: "See you at the station at half past nine, I will bring the tickets.")),
            ("no Full Access", Scene(access: .notAllowed)),
            ("no link", Scene(access: .noLink)),
            ("loading", Scene(status: Status(state: .loading))),
        ]
        for dark in [false, true] {
            var out: [(String, UIImage)] = []
            for (name, scene) in scenes { out.append((name, try await picture(402, dark: dark, scene))) }
            attach("keyboard-states-" + (dark ? "dark" : "light"), out, columns: 3)
        }
    }

    func testPagesAndSizes() async throws {
        var out: [(String, UIImage)] = []
        for dark in [false, true] {
            out.append(("numbers", try await picture(402, dark: dark, Scene(page: .numbers))))
            out.append(("symbols, globe", try await picture(402, dark: dark, Scene(look: KeysView.Look(globe: true, enter: .send), page: .symbols))))
            out.append(("capital, email", try await picture(402, dark: dark, Scene(look: KeysView.Look(kind: .email, enter: .next), capital: true))))
            out.append(("address", try await picture(402, dark: dark, Scene(look: KeysView.Look(kind: .address, enter: .go, enterWorks: false)))))
            out.append(("a key", try await picture(402, dark: dark, Scene(balloon: (.text("t"), false)))))
            out.append(("others", try await picture(402, dark: dark, Scene(balloon: (.text("o"), true)))))
        }
        attach("keyboard-pages", out, columns: 3)
        out = []
        for width in [375.0, 393, 440] {
            for dark in [false, true] { out.append(("\(Int(width))", try await picture(width, dark: dark, Scene()))) }
        }
        attach("keyboard-sizes", out, columns: 2)
        out = []
        for width in [667.0, 750] {
            out.append(("landscape \(Int(width))", try await picture(width, low: true, dark: false, Scene(status: Status(state: .handsfree, recording: UUID())))))
            out.append(("landscape \(Int(width))", try await picture(width, low: true, dark: true, Scene())))
        }
        attach("keyboard-landscape", out, columns: 1)
    }
}

/// The dot as the keyboard draws it: its marks are round, and there are no seams under the pill.
@MainActor final class LiveDotTests: XCTestCase {
    /// Brightness of the pixels of a picture, 0 to 255.
    private struct Pixels {
        var data: [UInt8], width: Int, scale: CGFloat

        init(_ image: UIImage) {
            let cg = image.cgImage!
            (width, scale) = (cg.width, image.scale)
            data = [UInt8](repeating: 0, count: cg.width * cg.height)
            let c = CGContext(
                data: &data, width: cg.width, height: cg.height, bitsPerComponent: 8, bytesPerRow: cg.width,
                space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
            c.setFillColor(gray: 1, alpha: 1)
            c.fill(CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
            c.draw(cg, in: CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
        }

        subscript(x: Double, y: Double) -> Int { Int(data[Int(y * scale) * width + Int(x * scale)]) }
    }

    /// Ten points to a unit.
    private func draw(_ state: DotState, open: Bool = false) -> (UIImage, Pixels, middle: CGPoint) {
        let size = CGSize(width: open ? 1700 : 380, height: 380)
        let dot = LiveDot(frame: CGRect(origin: .zero, size: size))
        dot.motion.speed = 0
        dot.unit = 10
        dot.show(state, open: open)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: size, format: format).image { _ in dot.draw(dot.bounds) }
        return (image, Pixels(image), CGPoint(x: size.width / 2, y: size.height / 2))
    }

    func testRoundMarksAreRound() {
        let (_, ready, m) = draw(.ready)
        XCTAssertGreaterThan(ready[m.x, m.y], 180)
        for turn in stride(from: 0.0, to: 360, by: 15) {        // the point has the radius 3.2 in every direction
            let a = turn * .pi / 180
            XCTAssertGreaterThan(ready[m.x + 29 * cos(a), m.y + 29 * sin(a)], 180, "inside at \(turn)")
            XCTAssertLessThan(ready[m.x + 36 * cos(a), m.y + 36 * sin(a)], 120, "outside at \(turn)")
        }
        let (_, hands, n) = draw(.handsfree)
        for turn in stride(from: 0.0, to: 360, by: 15) {
            let a = turn * .pi / 180
            XCTAssertGreaterThan(hands[n.x + 84 * cos(a), n.y + 84 * sin(a)], 110, "plate at \(turn)")
        }
        let (_, writing, w) = draw(.processing)
        XCTAssertGreaterThan(writing[w.x, w.y + 15], 90)        // high as well as wide
        XCTAssertGreaterThan(writing[w.x + 15, w.y], 90)
    }

    func testTheShadowOfThePillHasNoSeams() {
        let (_, pill, m) = draw(.listening, open: true)
        for y in stride(from: 141.0, through: 180, by: 3) {     // under the pill, from end to end
            var last = pill[m.x - 640, m.y + y]
            for x in stride(from: -639.0, through: 640, by: 1) {
                let here = pill[m.x + x, m.y + y]
                XCTAssertLessThanOrEqual(abs(here - last), 3, "at \(x), \(y)")
                last = here
            }
        }
    }

    func testPictures() {
        let states = DotState.allCases
        let size = CGSize(width: 1000, height: 130 * CGFloat((states.count + 4) / 5) + 270)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 2
        let sheet = UIGraphicsImageRenderer(size: size, format: format).image { c in
            UIColor.white.setFill()
            c.fill(CGRect(origin: .zero, size: size))
            func add(_ state: DotState, _ box: CGRect, open: Bool, cross: Bool = false) {
                let dot = LiveDot(frame: CGRect(origin: .zero, size: box.size))
                dot.motion.speed = 0
                dot.contentScaleFactor = 2
                dot.show(state, open: open)
                for i in 0..<20 { dot.motion.hear(0.5 + 0.4 * sin(Double(i) * 0.9), LiveDot.now + Double(i) * 91) }
                dot.overCancel(cross)
                c.cgContext.saveGState()
                c.cgContext.translateBy(x: box.minX, y: box.minY)
                dot.draw(dot.bounds)
                c.cgContext.restoreGState()
            }
            for (i, state) in states.enumerated() { add(state, CGRect(x: 40 + (i % 5) * 190, y: (i / 5) * 130 + 5, width: 120, height: 120), open: false) }
            let y = size.height - 260
            add(.listening, CGRect(x: 40, y: y, width: 440, height: 110), open: true)
            add(.handsfree, CGRect(x: 520, y: y, width: 440, height: 110), open: true)
            add(.listening, CGRect(x: 40, y: y + 120, width: 440, height: 110), open: true, cross: true)
        }
        let shot = XCTAttachment(image: sheet)
        shot.name = "dot-in-keyboard"
        shot.lifetime = .keepAlways
        add(shot)
    }
}
