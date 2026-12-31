import UIKit

final class KeyboardViewController: UIInputViewController {
    private let typist = Typist()
    private var keys: KeysView!
    private var bar: BarView!
    private var dictation: Dictation!
    private var box: KeyboardMailbox?
    private var height: NSLayoutConstraint!
    private var clock: Timer?
    private var waiting: DispatchWorkItem?
    private var changes = 0
    private var fieldSeen: UUID?
    private let knock = UIImpactFeedbackGenerator(style: .light)

    private var variant = "B"
    private let stage = UIView()

    override func loadView() {
        let surface = Surface(frame: CGRect(x: 0, y: 0, width: 390, height: 270), inputViewStyle: .keyboard)
        #if DEBUG
        if let v = AppGroup.defaults?.string(forKey: "size") { variant = v }
        #endif
        surface.allowsSelfSizing = variant != "A"
        if variant == "D" { surface.translatesAutoresizingMaskIntoConstraints = false }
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
        hasDictationKey = dictation.access == .full            // or iOS puts its own microphone next to ours
        view.addSubview(bar)
        view.addSubview(keys)                                  // after the bar: the balloons lie over it
        if variant == "C" {
            stage.isUserInteractionEnabled = false
            stage.translatesAutoresizingMaskIntoConstraints = false
            view.insertSubview(stage, at: 0)
            NSLayoutConstraint.activate([
                stage.leadingAnchor.constraint(equalTo: view.leadingAnchor), stage.trailingAnchor.constraint(equalTo: view.trailingAnchor),
                stage.topAnchor.constraint(equalTo: view.topAnchor), stage.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            ])
        }
        height = (variant == "C" ? stage : view).heightAnchor.constraint(equalToConstant: 270)
        height.priority = UILayoutPriority(999)                // the system has its own wishes while it turns
        height.isActive = true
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
        dictation.appear()
        clock?.invalidate()
        clock = .scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.dictation.look()
                #if DEBUG
                self?.measure()
                #endif
            }
        }
    }

    #if DEBUG
    private let born = CACurrentMediaTime()

    private let atFirst = KeyboardViewController.footprint()
    private var arrival = ""

    /// For the tests: how long the keyboard took to appear and how much memory it uses.
    private func measure() {
        let view = view.bounds.size
        AppGroup.defaults?.set(
            String(format: "%.1f MB, %.1f at first, up after %.0f ms, %.0f x %.0f, %@", Self.footprint(), atFirst, (shown - born) * 1000, view.width, view.height, arrival),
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

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        if shown == 0 { shown = CACurrentMediaTime() }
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
        changes += 1
        let id = fieldId
        if id != fieldSeen { meetField() } else { keys.look = lookOfField() }
        typist.look()
        dictation.look()
    }

    override func selectionDidChange(_ textInput: UITextInput?) {
        super.selectionDidChange(textInput)
        changes += 1
        typist.look()
    }

    private var fieldId: UUID? {
        // The property is not optional, but in some apps there is nothing behind it.
        textDocumentProxy.perform(#selector(getter: UITextDocumentProxy.documentIdentifier))?.takeUnretainedValue() as? UUID
    }

    private func meetField() {
        fieldSeen = fieldId
        let dark = textDocumentProxy.keyboardAppearance == .dark
        view.overrideUserInterfaceStyle = dark ? .dark : .unspecified
        keys.look = lookOfField()
        typist.begin(on: KeyPlan.home(textDocumentProxy.keyboardType ?? .default))
    }

    private func lookOfField() -> KeysView.Look {
        let proxy = textDocumentProxy
        return KeysView.Look(
            kind: KeyPlan.kind(proxy.keyboardType ?? .default), globe: needsInputModeSwitchKey, enter: proxy.returnKeyType ?? .default,
            enterWorks: proxy.enablesReturnKeyAutomatically != true || proxy.hasText)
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
}

extension KeyboardViewController: TextPlace {
    var before: String? { textDocumentProxy.documentContextBeforeInput }
    var capitals: UITextAutocapitalizationType { textDocumentProxy.autocapitalizationType ?? .sentences }
    func insert(_ text: String) { textDocumentProxy.insertText(text) }
    func deleteBackward() { textDocumentProxy.deleteBackward() }
    func move(by characters: Int) { textDocumentProxy.adjustTextPosition(byCharacterOffset: characters) }
}

extension KeyboardViewController: DictationField {
    var id: UUID? { fieldId }

    var takesLineBreaks: Bool {
        if textDocumentProxy.returnKeyType?.acts == true { return false }
        switch textDocumentProxy.keyboardType ?? .default {
        case .default, .asciiCapable, .twitter: return true
        default: return false
        }
    }

    func type(_ text: String) async -> Bool {
        let proxy = textDocumentProxy, before = proxy.documentContextBeforeInput
        let fit = takesLineBreaks ? text : Splice.oneLine(text)
        let piece = Splice.piece(fit, before: before, after: proxy.documentContextAfterInput)
        let wanted = Splice.tail(piece), changesBefore = changes
        proxy.insertText(piece)
        #if DEBUG
        let began = CACurrentMediaTime()
        var (read, told) = (-1.0, -1.0)
        for _ in 0..<60 {
            if read < 0, Splice.tail(proxy.documentContextBeforeInput ?? "").hasSuffix(wanted) { read = (CACurrentMediaTime() - began) * 1000 }
            if told < 0, changes > changesBefore { told = (CACurrentMediaTime() - began) * 1000 }
            if read >= 0, told >= 0 { break }
            try? await Task.sleep(nanoseconds: 5_000_000)
        }
        arrival = String(format: "read %.0f ms, told %.0f ms", read, told)
        #endif
        for _ in 0..<24 {
            let now = proxy.documentContextBeforeInput
            if !wanted.isEmpty, Splice.tail(now ?? "").hasSuffix(wanted) { return true }
            if now != before, changes > changesBefore { return true }
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
        return changes > changesBefore
    }

    /// Sent right behind a text, iOS would make one piece of the two, and the field would get a space instead of
    /// its Return key.
    func enter() async {
        try? await Task.sleep(nanoseconds: 150_000_000)
        textDocumentProxy.insertText("\n")
    }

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
