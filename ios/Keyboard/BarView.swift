import UIKit

/// The bar over the keys: the dot in the middle, which opens into the recording pill, a few words to its left
/// and what can be done about them to its right.
final class BarView: UIView {
    let census = Census("bar")
    private let dictation: Dictation
    let dot = LiveDot()
    let door = Door()
    private let words = UILabel()
    private let act = UIButton(configuration: .filled())
    private let drop = UIButton(configuration: .plain())
    private let cross = Spot(), tick = Spot()                  // for VoiceOver; the pill is one picture

    /// Something that only VoiceOver sees.
    private final class Spot: UIView {
        var fire: () -> Void = {}
        override func accessibilityActivate() -> Bool {
            fire()
            return true
        }
    }

    private var hold: Timer?
    private var finger: UITouch?
    private var began = CGPoint.zero, beganAt = 0.0
    private var held = false, overCross = false
    private var openedAt = -10.0
    var feel: () -> Void = {}

    static let holdAfter: TimeInterval = 0.4
    /// The second tap of a double tap must not end the hands-free recording that the first one began.
    static let doubleTap: TimeInterval = 0.6

    init(dictation: Dictation) {
        self.dictation = dictation
        super.init(frame: .zero)
        backgroundColor = UIColor(white: 0.5, alpha: 0.004)     // a keyboard gets no touches where nothing at all is drawn
        words.numberOfLines = 3
        words.font = .systemFont(ofSize: 12.5, weight: .medium)
        words.adjustsFontSizeToFitWidth = true
        words.minimumScaleFactor = 0.8
        words.lineBreakMode = .byTruncatingTail
        words.accessibilityIdentifier = "note"
        dot.isUserInteractionEnabled = false
        dot.isAccessibilityElement = true
        dot.accessibilityTraits = .button
        dot.accessibilityIdentifier = "dot"

        act.configuration?.cornerStyle = .capsule
        act.configuration?.baseBackgroundColor = KeyColour.go
        act.configuration?.baseForegroundColor = .white
        act.configuration?.contentInsets = NSDirectionalEdgeInsets(top: 6, leading: 12, bottom: 6, trailing: 12)
        act.accessibilityIdentifier = "act"
        act.addAction(UIAction { [weak self] _ in self?.pressed() }, for: .touchUpInside)
        drop.configuration?.image = UIImage(systemName: "xmark", withConfiguration: UIImage.SymbolConfiguration(pointSize: 13, weight: .semibold))
        drop.configuration?.baseForegroundColor = .secondaryLabel
        drop.accessibilityLabel = "Throw it away"
        drop.accessibilityIdentifier = "drop"
        drop.addAction(UIAction { [weak self] _ in self?.dictation.dismiss() }, for: .touchUpInside)

        for (view, name, id) in [(cross, "Throw the recording away", "cross"), (tick, "Finish the recording", "tick")] {
            view.isAccessibilityElement = true
            view.isUserInteractionEnabled = false
            view.accessibilityTraits = .button
            view.accessibilityLabel = name
            view.accessibilityIdentifier = id
        }
        dot.fire = { [weak self] in self?.dictation.tap() }
        cross.fire = { [weak self] in self?.dictation.tap(.cross) }
        tick.fire = { [weak self] in self?.dictation.tap(.tick) }
        [door, words, act, drop, dot, cross, tick].forEach(addSubview)
        door.isAccessibilityElement = false
        door.isUserInteractionEnabled = false
        update()
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    // ---------------------------------------------------------------- the picture
    private var unit: Double { min(40 / DotArt.size, Double(bounds.height) / 36) }
    private var half: CGFloat { CGFloat(DotArt.run / 2 * unit) }

    override func layoutSubviews() {
        super.layoutSubviews()
        let middle = CGPoint(x: bounds.midX, y: bounds.midY)
        dot.unit = unit
        dot.frame = CGRect(x: middle.x - half - 32, y: 0, width: 2 * half + 64, height: bounds.height)
        let room = middle.x - CGFloat(DotArt.size / 2 * unit) - 10
        words.frame = CGRect(x: 10, y: 1, width: room - 10, height: bounds.height - 2)
        let end = bounds.width - 6
        drop.frame = CGRect(x: end - 36, y: middle.y - 20, width: 36, height: 40)
        let wide = min(act.intrinsicContentSize.width, room - 46)
        act.frame = CGRect(x: end - 38 - wide, y: middle.y - 16, width: wide, height: 32)
        let button = CGRect(x: 0, y: 0, width: 48, height: bounds.height)
        cross.frame = button.offsetBy(dx: middle.x - half - 24, dy: 0)
        tick.frame = button.offsetBy(dx: middle.x + half - 24, dy: 0)
        door.frame = CGRect(x: middle.x, y: middle.y, width: 1, height: 1)
    }

    private var last: (DotState, String)?

    func update() {
        let state = dictation.state, open = dictation.recording
        if open, dot.motion.open == 0, last.map({ $0.0 != .listening && $0.0 != .handsfree }) ?? true { openedAt = CACurrentMediaTime() }
        dot.motion.speed = UIAccessibility.isReduceMotionEnabled ? 0 : 1
        dot.show(state, open: open)
        if open { dot.hear(dictation.level) }
        dot.accessibilityLabel = Self.spoken(state)

        let offer = dictation.offer
        let text = !dictation.note.isEmpty ? dictation.note : offer.map { "“" + Splice.oneLine($0.text) + "”" } ?? ""
        words.text = text
        words.textColor = state == .error || offer != nil ? .label : .secondaryLabel
        let title = dictation.canRetry ? "Retry" : offer != nil ? "Insert" : ""
        if act.configuration?.title != title {
            act.configuration?.attributedTitle = AttributedString(title, attributes: AttributeContainer([.font: UIFont.systemFont(ofSize: 15, weight: .semibold)]))
            setNeedsLayout()
        }
        words.isHidden = open || text.isEmpty
        act.isHidden = open || title.isEmpty
        drop.isHidden = act.isHidden
        act.accessibilityLabel = offer == nil ? title : "Insert the text here"
        cross.isHidden = !open
        tick.isHidden = !open

        if UIAccessibility.isVoiceOverRunning, let last, last.0 != state || last.1 != text {
            if state == .done || state == .error { UIAccessibility.post(notification: .announcement, argument: Self.spoken(state) + ". " + text) }
            else if !text.isEmpty, text != last.1 { UIAccessibility.post(notification: .announcement, argument: text) }
        }
        last = (state, text)
    }

    static func spoken(_ state: DotState) -> String {
        switch state {
        case .asleep: return "LocalFlow: asleep. Tap to open the app"
        case .loading: return "LocalFlow: warming up"
        case .ready: return "LocalFlow: ready. Tap to dictate"
        case .listening: return "LocalFlow: recording"
        case .handsfree: return "LocalFlow: recording hands-free. Tap to finish"
        case .processing: return "LocalFlow: writing"
        case .done: return "LocalFlow: text inserted"
        case .error: return "LocalFlow: something went wrong. Tap for more"
        case .paused: return "LocalFlow: paused on the PC"
        }
    }

    private func pressed() { if dictation.canRetry { dictation.tap() } else { dictation.insertOffer() } }

    // ---------------------------------------------------------------- the finger
    /// Which control of the open pill is `x` points from the middle of the dot. The rest of the bar beyond the
    /// ends belongs to them.
    static func region(_ x: CGFloat, half: CGFloat) -> Dictation.Region { x < 24 - half ? .cross : x > half - 24 ? .tick : .middle }

    private func region(_ touch: UITouch) -> Dictation.Region { Self.region(touch.location(in: self).x - bounds.midX, half: half) }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard finger == nil, let touch = touches.first else { return }
        let at = touch.location(in: self)
        guard abs(at.x - bounds.midX) < (dictation.recording ? half + 40 : 36) else { return }
        (finger, began, beganAt, held, overCross) = (touch, at, CACurrentMediaTime(), false, false)
        guard !dictation.recording, dictation.state != .processing else { return }
        hold = .scheduledTimer(withTimeInterval: Self.holdAfter, repeats: false) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, self.finger != nil else { return }
                self.held = self.dictation.hold()
            }
        }
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let finger, touches.contains(finger) else { return }
        if held {
            let over = dictation.recording && region(finger) == .cross
            guard over != overCross else { return }
            overCross = over
            dot.overCancel(over)
            feel()
        } else if hold?.isValid == true {
            let at = finger.location(in: self)
            if hypot(at.x - began.x, at.y - began.y) > 24 { hold?.invalidate() }
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let finger, touches.contains(finger) else { return }
        let region = region(finger), here = finger.location(in: self), wasHeld = held
        lift()
        if wasHeld {
            dictation.letGo(region)
        } else if dictation.recording, beganAt - openedAt < Self.doubleTap {
        } else if dictation.recording || hypot(here.x - began.x, here.y - began.y) < 40 {
            dictation.tap(region)
        }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let finger, touches.contains(finger) else { return }
        let wasHeld = held
        lift()
        if wasHeld { dictation.letGo(.middle) }
    }

    private func lift() {
        hold?.invalidate()
        (hold, finger, held, overCross) = (nil, nil, false, false)
        dot.overCancel(false)
    }
}
