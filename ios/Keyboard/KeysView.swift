import UIKit

/// Colours of Apple's keys, light and dark.
enum KeyColour {
    private static func both(_ light: UIColor, _ dark: UIColor) -> UIColor { UIColor { $0.userInterfaceStyle == .dark ? dark : light } }
    static let key = both(.white, UIColor(white: 1, alpha: flat ? 0.15 : 0.3))
    /// From iOS 26 on Apple's keys are flat and all of one colour.
    static let flat: Bool = { if #available(iOS 26, *) { return true } else { return false } }()
    static let side = flat ? both(.white, UIColor(white: 1, alpha: 0.15)) : both(UIColor(red: 0.67, green: 0.69, blue: 0.73, alpha: 0.75), UIColor(white: 1, alpha: 0.13))
    static let pressed = both(UIColor(white: 0.78, alpha: 1), UIColor(white: 1, alpha: 0.35))
    static let balloon = both(.white, UIColor(white: flat ? 0.3 : 0.42, alpha: 1))
    static let go = UIColor.systemBlue
    static let shade = both(UIColor(white: 0, alpha: 0.3), UIColor(white: 0, alpha: 0.35))
}

/// One key as it looks. The touches are handled by KeysView.
final class KeyCap: UIView {
    let census = Census("cap")
    let label = UILabel()
    let icon = UIImageView()
    var fire: () -> Void = {}
    var base = KeyColour.key { didSet { dress() } }
    var down = false { didSet { if down != oldValue { dress() } } }

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        layer.cornerCurve = .continuous
        layer.shadowOffset = CGSize(width: 0, height: 1)
        layer.shadowRadius = 0
        layer.shadowOpacity = 1
        label.textAlignment = .center
        label.adjustsFontSizeToFitWidth = true
        label.minimumScaleFactor = 0.6
        label.baselineAdjustment = .alignCenters
        icon.contentMode = .center
        addSubview(label)
        addSubview(icon)
        isAccessibilityElement = true
        accessibilityTraits = .keyboardKey
        registerForTraitChanges([UITraitUserInterfaceStyle.self]) { (cap: KeyCap, _: UITraitCollection) in cap.dress() }
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    private func dress() {
        layer.shadowOpacity = KeyColour.flat ? 0 : 1
        if KeyColour.flat, base !== KeyColour.go {
            backgroundColor = down ? KeyColour.pressed : base
            return
        }
        let pressed = base === KeyColour.side ? KeyColour.key : base === KeyColour.key ? KeyColour.side : base.withAlphaComponent(0.7)
        backgroundColor = down ? pressed : base
        layer.shadowColor = KeyColour.shade.resolvedColor(with: traitCollection).cgColor
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        layer.shadowPath = UIBezierPath(roundedRect: bounds, cornerRadius: layer.cornerRadius).cgPath
        label.frame = bounds.insetBy(dx: 3, dy: 0)
        icon.frame = bounds
        dress()
    }

    override func accessibilityActivate() -> Bool {
        fire()
        return true
    }
}

/// The balloon over a key that is pressed; with more than one text the others it offers.
private final class Balloon: UIView {
    private let shape = CAShapeLayer()
    private var labels: [UILabel] = []
    private(set) var chosen = 0
    private var left: CGFloat = 0, step: CGFloat = 0
    private var texts: [String] = []

    init() {
        super.init(frame: .zero)
        isUserInteractionEnabled = false
        layer.addSublayer(shape)
        shape.shadowOpacity = 0.28
        shape.shadowRadius = 5
        shape.shadowOffset = CGSize(width: 0, height: 2)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    var text: String { texts[chosen] }

    /// `key` in the coordinates of this view, which is as large as the keys.
    func show(_ texts: [String], over key: CGRect, corner: CGFloat, in width: CGFloat) {
        self.texts = texts
        labels.forEach { $0.removeFromSuperview() }
        let many = texts.count > 1
        step = key.width + (many ? 5 : 0)
        let wide = many ? step * CGFloat(texts.count) + 8 : key.width + 24
        let high = key.height + 8
        // Towards the middle, where there is room, and never over the edge.
        let toRight = key.midX < width / 2
        var x = many ? (toRight ? key.minX - 6 : key.maxX + 6 - wide) : key.midX - wide / 2
        x = min(max(x, 1), width - wide - 1)
        let top = CGRect(x: x, y: key.minY - high - 6, width: wide, height: high)
        let ordered = many && !toRight ? Array(texts.reversed()) : texts
        self.texts = ordered
        left = x + 4
        chosen = many && !toRight ? ordered.count - 1 : 0

        shape.path = many ? Self.stacked(top, key, corner) : Self.joined(top, key, corner)
        shape.shadowPath = shape.path
        shape.fillColor = KeyColour.balloon.resolvedColor(with: traitCollection).cgColor
        labels = ordered.enumerated().map { i, text in
            let label = UILabel()
            label.text = text
            label.textAlignment = .center
            label.font = .systemFont(ofSize: many ? 24 : min(34, high * 0.66), weight: .regular)
            label.adjustsFontSizeToFitWidth = true
            label.textColor = .label
            label.frame = many ? CGRect(x: left + CGFloat(i) * step, y: top.minY + 4, width: step, height: high - 8) : top
            label.layer.cornerRadius = corner
            label.layer.masksToBounds = true
            addSubview(label)
            return label
        }
        if many { paint() }
    }

    /// The balloon, a waist, and the key below it as one outline.
    private static func joined(_ top: CGRect, _ key: CGRect, _ corner: CGFloat) -> CGPath {
        let r = min(corner + 5, top.height / 2), p = CGMutablePath()
        p.move(to: CGPoint(x: top.minX + r, y: top.minY))
        p.addArc(tangent1End: CGPoint(x: top.maxX, y: top.minY), tangent2End: CGPoint(x: top.maxX, y: top.maxY), radius: r)
        p.addLine(to: CGPoint(x: top.maxX, y: top.maxY - r))
        let waist = key.minY + 6
        p.addCurve(to: CGPoint(x: key.maxX, y: waist), control1: CGPoint(x: top.maxX, y: top.maxY - 2), control2: CGPoint(x: key.maxX, y: top.maxY - 4))
        p.addArc(tangent1End: CGPoint(x: key.maxX, y: key.maxY), tangent2End: CGPoint(x: key.minX, y: key.maxY), radius: corner)
        p.addArc(tangent1End: CGPoint(x: key.minX, y: key.maxY), tangent2End: CGPoint(x: key.minX, y: waist), radius: corner)
        p.addLine(to: CGPoint(x: key.minX, y: waist))
        p.addCurve(to: CGPoint(x: top.minX, y: top.maxY - r), control1: CGPoint(x: key.minX, y: top.maxY - 4), control2: CGPoint(x: top.minX, y: top.maxY - 2))
        p.addArc(tangent1End: CGPoint(x: top.minX, y: top.minY), tangent2End: CGPoint(x: top.maxX, y: top.minY), radius: r)
        p.closeSubpath()
        return p
    }

    /// A wide balloon that stands on the key.
    private static func stacked(_ top: CGRect, _ key: CGRect, _ corner: CGFloat) -> CGPath {
        let foot = CGRect(x: key.minX, y: top.maxY - 2 * corner, width: key.width, height: key.maxY - top.maxY + 2 * corner)
        return UIBezierPath(roundedRect: top, cornerRadius: corner + 5).cgPath
            .union(CGPath(roundedRect: foot, cornerWidth: corner, cornerHeight: corner, transform: nil))
    }

    func choose(at x: CGFloat) {
        guard labels.count > 1 else { return }
        let next = min(max(Int((x - left) / step), 0), labels.count - 1)
        guard next != chosen else { return }
        chosen = next
        paint()
    }

    private func paint() {
        for (i, label) in labels.enumerated() {
            label.backgroundColor = i == chosen ? KeyColour.go : .clear
            label.textColor = i == chosen ? .white : .label
        }
    }
}

/// The keys: draws them and turns touches into typing. A finger may land anywhere, slide to the right key and
/// lift; a second finger that lands types what the first one is on, as when typing fast.
final class KeysView: UIView {
    let census = Census("keys")
    struct Look: Equatable {
        var kind = KeyPlan.Kind.plain
        var globe = false
        var enter = UIReturnKeyType.default
        var enterWorks = true
    }

    let typist: Typist
    var look = Look() { didSet { if look != oldValue { build() } } }
    var click: () -> Void = {}
    /// The system's own button for changing keyboards.
    let globe = UIButton(type: .custom)

    private var slots: [KeyPlan.Slot] = []
    private var caps: [KeyCap] = []
    private var built: KeyPlan?
    private let balloon = Balloon()

    private final class Press {
        enum Mode { case key, choosing, cursor }
        var slot: Int?
        /// Kept as well, because the slots change when another finger turns the page.
        var key: Key?
        var mode = Mode.key
        var timer: Timer?
        var x: CGFloat = 0
        /// The finger came from the 123 key: the page turns back when it lifts on a character.
        var turned = false
        var repeats = 0
    }
    private var presses: [UITouch: Press] = [:]

    static let holdFor: TimeInterval = 0.4, repeatAfter: TimeInterval = 0.45, repeatEvery: TimeInterval = 0.09
    /// Points the finger moves on the space bar for one character.
    private static let cursorStep: CGFloat = 9

    init(typist: Typist) {
        self.typist = typist
        super.init(frame: .zero)
        isMultipleTouchEnabled = true
        // A keyboard gets no touches where nothing at all is drawn.
        backgroundColor = UIColor(white: 0.5, alpha: 0.004)
        globe.accessibilityLabel = "Next keyboard"
        globe.accessibilityIdentifier = "globe"
        addSubview(balloon)
        balloon.isHidden = true
        typist.turned = { [weak self] in self?.build() }
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override func layoutSubviews() {
        super.layoutSubviews()
        balloon.frame = bounds
        build()
    }

    // ---------------------------------------------------------------- looks
    private var corner: CGFloat { KeyColour.flat ? 8.5 : 5 }

    private func build() {
        guard bounds.width > 0 else { return }
        let plan = KeyPlan(size: bounds.size, page: typist.page, kind: look.kind, globe: look.globe, edge: KeyColour.flat ? 3.5 : 0)
        if plan != built {
            built = plan
            slots = plan.slots
            while caps.count < slots.count {
                let cap = KeyCap()
                insertSubview(cap, belowSubview: balloon)
                caps.append(cap)
            }
            for (i, cap) in caps.enumerated() {
                cap.isHidden = i >= slots.count
                cap.down = false
                if i < slots.count {
                    cap.frame = slots[i].cap
                    cap.layer.cornerRadius = corner
                }
            }
        }
        for (i, slot) in slots.enumerated() { dress(caps[i], slot.key, i) }
        if let i = slots.firstIndex(where: { $0.key == .globe }) {
            globe.frame = slots[i].cell
            if globe.superview == nil { insertSubview(globe, belowSubview: balloon) }
            globe.isHidden = false
        } else {
            globe.isHidden = true
        }
    }

    private func dress(_ cap: KeyCap, _ key: Key, _ i: Int) {
        var text = "", symbol = "", spoken = "", id = ""
        let low = built?.low ?? false
        var font = UIFont.systemFont(ofSize: KeyColour.flat && !low ? 18 : 16)
        cap.base = KeyColour.side
        cap.alpha = 1
        cap.label.textColor = .label
        cap.icon.tintColor = .label
        cap.isAccessibilityElement = key != .globe
        switch key {
        case .text(let t):
            text = typist.shift == .off || t.count > 1 ? t : t.uppercased()
            spoken = text
            font = .systemFont(ofSize: t.count > 1 ? 16 : (text == t.lowercased() && typist.page == .letters ? 25 : 23) - (low ? 4 : 0))
            cap.base = KeyColour.key
        case .shift:
            symbol = typist.shift == .off ? "shift" : typist.shift == .once ? "shift.fill" : "capslock.fill"
            spoken = typist.shift == .locked ? "Caps lock" : "Shift"
            id = "shift"
            if typist.shift != .off { cap.base = KeyColour.key }
        case .delete: (symbol, spoken, id) = ("delete.left", "Delete", "delete")
        case .space:
            (text, spoken, id) = (KeyColour.flat ? "" : "space", "Space", "space")
            cap.base = KeyColour.key
        case .enter:
            (text, spoken, id) = (look.enter.title, look.enter.title.capitalized, "return")
            if KeyColour.flat, !look.enter.symbol.isEmpty { (text, symbol) = ("", look.kind == .search ? "arrow.right" : look.enter.symbol) }
            if look.enter.acts {
                cap.base = look.enterWorks ? KeyColour.go : KeyColour.side
                cap.label.textColor = look.enterWorks ? .white : .tertiaryLabel
                cap.icon.tintColor = cap.label.textColor
            }
        case .globe: symbol = "globe"
        case .page(let page):
            text = page == .letters ? "ABC" : page == .numbers ? "123" : "#+="
            spoken = page == .letters ? "Letters" : page == .numbers ? "Numbers" : "Symbols"
            id = "page"
        }
        cap.label.text = text
        cap.label.font = font
        cap.icon.image = symbol.isEmpty ? nil : UIImage(systemName: symbol, withConfiguration: UIImage.SymbolConfiguration(pointSize: low ? 16 : 18, weight: .regular))
        cap.accessibilityLabel = spoken
        cap.accessibilityIdentifier = id.isEmpty ? "key-" + spoken : id
        cap.accessibilityValue = key == .shift ? (typist.shift == .off ? "off" : "on") : nil
        cap.fire = { [weak self] in self?.speakKey(i) }
    }

    // ---------------------------------------------------------------- touches
    private func slot(at point: CGPoint) -> Int? {
        let p = CGPoint(x: min(max(point.x, 0), bounds.width - 0.5), y: min(max(point.y, 0), bounds.height - 0.5))
        return slots.firstIndex { $0.cell.contains(p) }
    }

    private func isText(_ i: Int?) -> Bool {
        guard let i, case .text = slots[i].key else { return false }
        return true
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        for touch in touches {
            settleOthers()
            let press = Press()
            press.slot = slot(at: touch.location(in: self))
            press.key = press.slot.map { slots[$0].key }
            presses[touch] = press
            begin(press, touch)
        }
    }

    private func begin(_ press: Press, _ touch: UITouch) {
        guard let i = press.slot else { return }
        click()
        switch slots[i].key {
        case .text:
            enter(press, i)
        case .shift:
            typist.shiftDown()
        case .delete:
            caps[i].down = true
            typist.delete()
            press.timer = .scheduledTimer(withTimeInterval: Self.repeatAfter, repeats: false) { [weak self, weak press] _ in
                MainActor.assumeIsolated { if let press { self?.deleteOn(press) } }
            }
        case .space:
            caps[i].down = true
            press.x = touch.location(in: self).x
            press.timer = .scheduledTimer(withTimeInterval: Self.holdFor, repeats: false) { [weak self, weak press] _ in
                MainActor.assumeIsolated { if let press { self?.moveCursor(press) } }
            }
        case .enter:
            caps[i].down = true
        case .page(let page):
            press.turned = true
            (press.slot, press.key) = (nil, nil)
            typist.turn(to: page)
        case .globe: break
        }
    }

    /// The finger is on that character now.
    private func enter(_ press: Press, _ i: Int) {
        leave(press)
        (press.slot, press.key) = (i, slots[i].key)
        caps[i].down = true
        guard case .text(let key) = slots[i].key, let shown = caps[i].label.text else { return }
        balloon.isHidden = key.count > 1
        if key.count == 1 { balloon.show([shown], over: slots[i].cap, corner: corner, in: bounds.width) }
        let others = KeyPlan.others(shown)
        guard !others.isEmpty else { return }
        press.timer = .scheduledTimer(withTimeInterval: Self.holdFor, repeats: false) { [weak self, weak press] _ in
            MainActor.assumeIsolated {
                guard let self, let press else { return }
                press.mode = .choosing
                self.balloon.show(others, over: self.slots[i].cap, corner: self.corner, in: self.bounds.width)
            }
        }
    }

    private func leave(_ press: Press) {
        press.timer?.invalidate()
        press.timer = nil
        if let i = press.slot, i < caps.count { caps[i].down = false }
        balloon.isHidden = true
    }

    private func deleteOn(_ press: Press) {
        press.repeats += 1
        click()
        typist.delete(word: press.repeats > 20)                 // after two seconds whole words go
        press.timer = .scheduledTimer(withTimeInterval: press.repeats > 20 ? 0.25 : Self.repeatEvery, repeats: false) { [weak self, weak press] _ in
            MainActor.assumeIsolated { if let press { self?.deleteOn(press) } }
        }
    }

    private func moveCursor(_ press: Press) {
        press.mode = .cursor
        caps.forEach { $0.label.alpha = 0.25; $0.icon.alpha = 0.25 }
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        for touch in touches {
            guard let press = presses[touch] else { continue }
            let at = touch.location(in: self)
            switch press.mode {
            case .choosing: balloon.choose(at: at.x)
            case .cursor:
                let steps = Int((at.x - press.x) / Self.cursorStep)
                if steps != 0 {
                    typist.place?.move(by: steps)
                    press.x += CGFloat(steps) * Self.cursorStep
                }
            case .key:
                let next = slot(at: at)
                if next != press.slot, isText(next), let next, press.slot == nil && press.turned || isText(press.slot) { enter(press, next) }
            }
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        for touch in touches { if let press = presses.removeValue(forKey: touch) { finish(press, at: touch.location(in: self)) } }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        for touch in touches {
            guard let press = presses.removeValue(forKey: touch) else { continue }
            if press.key == .shift { typist.shiftUp() }
            end(press)
        }
    }

    private func end(_ press: Press) {
        leave(press)
        if press.mode == .cursor {
            caps.forEach { $0.label.alpha = 1; $0.icon.alpha = 1 }
            typist.look()
        }
    }

    private func finish(_ press: Press, at point: CGPoint) {
        guard let key = press.key else { return end(press) }
        let chosen = press.mode == .choosing ? balloon.text : nil, mode = press.mode
        end(press)
        switch key {
        case .text(let t):
            typist.type(chosen ?? t)
            if press.turned { typist.turn(to: typist.home) }
        case .space: if mode == .key { typist.space() }
        case .enter: if slot(at: point).map({ slots[$0].key }) == .enter, look.enterWorks { typist.enter() }
        case .shift: typist.shiftUp()
        case .delete, .globe, .page: break
        }
    }

    /// A finger lands while others are down: what those are on is typed now, in the order of the fingers.
    private func settleOthers() {
        for (touch, press) in presses where isText(press.slot) || press.key == .space {
            presses.removeValue(forKey: touch)
            finish(press, at: touch.location(in: self))
        }
    }

    /// The keyboard goes away under the fingers.
    func letGo() {
        for press in presses.values { end(press) }
        presses.removeAll()
        typist.shiftUp()
    }

    /// VoiceOver presses a key.
    private func speakKey(_ i: Int) {
        guard i < slots.count else { return }
        switch slots[i].key {
        case .text(let t): typist.type(t)
        case .space: typist.space()
        case .enter: if look.enterWorks { typist.enter() }
        case .delete: typist.delete()
        case .shift:
            typist.shiftDown()
            typist.shiftUp()
        case .page(let page): typist.turn(to: page)
        case .globe: break
        }
    }

    // ---------------------------------------------------------------- for tests
    func center(of key: Key) -> CGPoint? { slots.first { $0.key == key }.map { CGPoint(x: $0.cap.midX, y: $0.cap.midY) } }
    var keys: [KeyPlan.Slot] { slots }
    func showBalloon(over key: Key, others: Bool) {
        guard let slot = slots.first(where: { $0.key == key }), case .text(let t) = key else { return }
        balloon.isHidden = false
        balloon.show(others ? KeyPlan.others(t) : [t], over: slot.cap, corner: corner, in: bounds.width)
    }
}
