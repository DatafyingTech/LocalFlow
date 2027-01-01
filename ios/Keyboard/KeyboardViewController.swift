import UIKit

final class KeyboardViewController: UIInputViewController {
    private let typist = Typist()
    private var keys: KeysView!
    private var bar: BarView!
    private var dictation: Dictation!
    private var box: KeyboardMailbox?
    private var height: NSLayoutConstraint!
    private var clock: Timer?
    private let arm = AppGroup.defaults?.string(forKey: "arm") ?? ""
    private var waiting: DispatchWorkItem?
    private var fieldSeen: UUID?
    private let knock = UIImpactFeedbackGenerator(style: .light)

    /// It carries the height of the keyboard. A height on the root view itself is not kept: iOS has one of its
    /// own there, from the last keyboard or from the whole screen.
    private let stage = UIView()

    override func loadView() {
        let surface = Surface(frame: CGRect(x: 0, y: 0, width: 390, height: 270), inputViewStyle: .keyboard)
        surface.allowsSelfSizing = true
        view = surface
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        box = hasFullAccess ? KeyboardMailbox() : nil
        dictation = Dictation(box: box, field: self)
        dictation.access = !hasFullAccess ? .notAllowed : box == nil ? .noLink : .full
        bar = BarView(dictation: dictation)
        keys = KeysView(typist: typist)
        typist.place = self
        if arm != "nobar" { view.addSubview(bar) }
        if arm != "nokeys" { view.addSubview(keys) }                                  // after the bar: the balloons lie over it
        stage.isUserInteractionEnabled = false
        stage.translatesAutoresizingMaskIntoConstraints = false
        view.insertSubview(stage, at: 0)
        height = stage.heightAnchor.constraint(equalToConstant: 270)
        height.priority = UILayoutPriority(999)                // the system has its own wishes while it turns
        NSLayoutConstraint.activate([
            stage.leadingAnchor.constraint(equalTo: view.leadingAnchor), stage.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            stage.topAnchor.constraint(equalTo: view.topAnchor), stage.bottomAnchor.constraint(equalTo: view.bottomAnchor), height,
        ])
        keys.globe.addTarget(self, action: #selector(handleInputModeList(from:with:)), for: .allTouchEvents)
        keys.click = { UIDevice.current.playInputClick() }
        bar.feel = { [weak self] in self?.feel() }
        dictation.changed = { [weak self] in self?.show() }
        box?.listen { [weak self] in MainActor.assumeIsolated { self?.dictation.look() } }
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        height.constant = Self.height(width: view.bounds.width, low: low)
        meetField()
        dictation.look()
        clock?.invalidate()
        clock = .scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated {
                if self?.arm != "nolook" { self?.dictation.look() }
                #if DEBUG
                self?.measure()
                #endif
            }
        }
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        settled = true                                         // from now on iOS knows which field it is
        meetField()
        dictation.appear()
        #if DEBUG
        if shown == 0 { shown = CACurrentMediaTime() }
        #endif
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        settled = false
    }

    #if DEBUG
    private let born = CACurrentMediaTime()

    private let atFirst = KeyboardViewController.footprint()

    /// For the tests: how long the keyboard took to appear and how much memory it uses.
    private func measure() {
        let view = view.bounds.size
        AppGroup.defaults?.set(
            String(
                format: "%.1f MB, %.1f at first, up after %.0f ms, %.0f x %.0f, %d alive", Self.footprint(), atFirst, (shown - born) * 1000,
                view.width, view.height, Count.all) + " " + Census.line,
            forKey: "facts")
    }

    private static func footprint() -> Double {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        let ok = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
        }
        return ok == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : 0
    }

    private var shown = 0.0
    private let count = Count()

    private final class Count {
        static var all = 0
        init() { Self.all += 1 }
        deinit { Self.all -= 1 }
    }
    #endif

    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        clock?.invalidate()
        clock = nil
        waiting?.cancel()
        keys.letGo()
        dictation.disappear()
    }

    /// iOS keeps the root view of every keyboard that has gone. It must not keep the keys and the dot with it.
    deinit {
        let parts: [UIView?] = [bar, keys, stage]
        DispatchQueue.main.async { parts.forEach { $0?.removeFromSuperview() } }
    }

    // ---------------------------------------------------------------- size
    private var low: Bool { traitCollection.verticalSizeClass == .compact }

    static func barHeight(low: Bool) -> CGFloat { low ? 42 : 54 }
    static func height(width: CGFloat, low: Bool) -> CGFloat { barHeight(low: low) + 4 * KeyPlan.rowHeight(width: width, low: low) + 2 }

    override func viewWillLayoutSubviews() {
        super.viewWillLayoutSubviews()
        let want = Self.height(width: view.bounds.width, low: low)
        if height.constant != want { height.constant = want }
        let side = max(view.safeAreaInsets.left, view.safeAreaInsets.right)
        let area = view.bounds.insetBy(dx: side, dy: 0), high = Self.barHeight(low: low)
        // iOS sometimes gives the keyboard another height for a moment. The keys keep their size, at the bottom.
        let top = area.height - want
        bar.frame = CGRect(x: area.minX, y: top, width: area.width, height: high)
        keys.frame = CGRect(x: area.minX, y: top + high, width: area.width, height: want - high - 2)
    }

    // ---------------------------------------------------------------- the field
    override func textDidChange(_ textInput: UITextInput?) {
        super.textDidChange(textInput)
        let id = fieldId
        if id != fieldSeen { meetField() } else { keys.look = look(of: facts) }
        typist.look()
        dictation.look()
    }

    override func selectionDidChange(_ textInput: UITextInput?) {
        super.selectionDidChange(textInput)
        typist.look()
    }

    private var settled = false
    private var facts: FieldFacts { FieldFacts.of(textDocumentProxy) }
    private var fieldId: UUID? { settled ? facts.identifier : nil }

    private func meetField() {
        let facts = facts
        fieldSeen = settled ? facts.identifier : nil
        view.overrideUserInterfaceStyle = facts.appearance == .dark ? .dark : .unspecified
        keys.look = look(of: facts)
        typist.begin(on: KeyPlan.home(facts.keyboardType))
    }

    private func look(of facts: FieldFacts) -> KeysView.Look {
        KeysView.Look(
            kind: KeyPlan.kind(facts.keyboardType), globe: needsInputModeSwitchKey, enter: facts.returnKeyType,
            enterWorks: !facts.enterNeedsText || facts.hasText)
    }

    private func show() {
        bar.update()
        if dictation.state == .asleep, dictation.access == .full { bar.door.build(in: self) }
    }

    /// The app was asked for. When the keyboard is still here a moment later, it did not come.
    private func watchDoor() {
        waiting?.cancel()
        let stuck = DispatchWorkItem { [weak self] in self?.dictation.doorStuck() }
        waiting = stuck
        DispatchQueue.main.asyncAfter(deadline: .now() + 2, execute: stuck)
    }
}

/// The background of Apple's keyboards; it also lets the keys click.
private final class Surface: UIInputView, UIInputViewAudioFeedback {
    var enableInputClicksWhenVisible: Bool { true }
    let census = Census("surface")
}

extension KeyboardViewController: TextPlace {
    var before: String? { facts.before }
    var capitals: UITextAutocapitalizationType { facts.capitals }
    func insert(_ text: String) { FieldFacts.insert(text, into: textDocumentProxy) }
    func deleteBackward() { FieldFacts.delete(in: textDocumentProxy) }
    func move(by characters: Int) { FieldFacts.move(characters, in: textDocumentProxy) }
}

extension KeyboardViewController: DictationField {
    var id: UUID? { fieldId }

    var takesLineBreaks: Bool {
        let facts = facts
        if facts.returnKeyType.acts { return false }
        switch facts.keyboardType {
        case .default, .asciiCapable, .twitter: return true
        default: return false
        }
    }

    func type(_ text: String) async -> Bool {
        let start = facts
        let fit = takesLineBreaks ? text : Splice.oneLine(text)
        let piece = Splice.piece(fit, before: start.before, after: start.after)
        let wanted = Splice.tail(piece)
        insert(piece)
        // The proxy shows the text at once, before the app has it. What the app made of it comes a moment later.
        for _ in 0..<20 {
            try? await Task.sleep(nanoseconds: 60_000_000)
            let now = before
            if wanted.isEmpty ? now != start.before : Splice.tail(now ?? "").hasSuffix(wanted) {
                try? await Task.sleep(nanoseconds: 140_000_000)
                return wanted.isEmpty || Splice.tail(before ?? "").hasSuffix(wanted)
            }
        }
        return false
    }

    /// Not right behind a text: iOS would make one piece of the two, and the field would get a space instead of
    /// its Return key. `type` has waited long enough.
    func enter() { insert("\n") }

    func openApp() {
        bar.door.build(in: self)
        watchDoor()
        feel()
        bar.door.open()
    }

    func feel() {
        guard hasFullAccess, AppGroup.defaults?.object(forKey: "haptics") as? Bool ?? true else { return }
        knock.impactOccurred()
    }
}
