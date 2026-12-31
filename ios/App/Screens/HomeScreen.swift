import SwiftUI

/// The main screen: how things are, who writes it down, the PC, the steps of the setup and a few preferences.
struct HomeScreen: View {
    @EnvironmentObject private var model: AppModel
    @State private var framed: AppModel.Card?

    var body: some View {
        ScrollViewReader { page in
            ScrollView {
                VStack(spacing: 12) {
                    Header()
                    if model.cutOff { CutOffCard() }
                    SessionCard()
                    PlaceCard(framed: framed == .place).id(AppModel.Card.place)
                    if model.settings.place != .phone { PcCard(framed: framed == .pc).id(AppModel.Card.pc) }
                    StepsCard(framed: framed == .steps).id(AppModel.Card.steps)
                    TryCard(framed: framed == .tryIt).id(AppModel.Card.tryIt)
                    DotCard()
                    SaidCard()
                    HowCard()
                    Text("LocalFlow for iPhone \(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "") · API contract v1")
                        .sized(13, like: .footnote).foregroundStyle(Look.soft).multilineTextAlignment(.center).padding(.top, 8)
                }
                .padding(.horizontal, 16).padding(.bottom, 24)
                .frame(maxWidth: 600).frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: model.goTo, initial: true) { _, card in
                guard let card else { return }
                Task {
                    try? await Task.sleep(for: .milliseconds(150))       // the card may only just have come in
                    withAnimation { page.scrollTo(card, anchor: .top) }
                    framed = card
                    model.goTo = nil
                    try? await Task.sleep(for: .seconds(2.5))
                    if framed == card { framed = nil }
                }
            }
        }
        .background(Look.page.ignoresSafeArea())
        // Keeps what scrolls under the clock from mixing with it.
        .overlay(alignment: .top) { Color.clear.frame(height: 0).background(Look.page.opacity(0.92).ignoresSafeArea(edges: .top)) }
        .overlay(alignment: .bottom) { Toast(text: model.toast) }
        .sheet(isPresented: $model.showsKeyboardSteps) { KeyboardSteps() }
        .fullScreenCover(isPresented: $model.showsWayBack) { WayBack() }
    }
}

private struct Toast: View {
    let text: String
    var body: some View {
        ZStack {
            if !text.isEmpty {
                Text(text).sized(15, like: .subheadline).foregroundStyle(Look.page).multilineTextAlignment(.center)
                    .padding(.horizontal, 18).padding(.vertical, 12)
                    .background(Look.text.opacity(0.94), in: .rect(cornerRadius: 22))
                    .padding(.horizontal, 24).padding(.bottom, 12)
                    .transition(.opacity)
                    .accessibilityIdentifier("toast")
            }
        }
        .animation(.default, value: text)
        .allowsHitTesting(false)
    }
}

private struct Header: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        let head = model.headline
        VStack(spacing: 4) {
            DotView(state: head.mark, level: model.coordinator.level).frame(width: 124, height: 124).padding(.top, 12)
                .onTapGesture { if model.coordinator.state == .error { model.coordinator.askWhy() } }
            VStack(spacing: 4) {
                Text(head.title).sized(26, .medium, like: .title).foregroundStyle(Look.text).accessibilityAddTraits(.isHeader)
                Steady(alignment: .top) { detail(head.detail) } longest: { detail("\n") }
            }
            .multilineTextAlignment(.center)
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("headline")
            if let next = model.nextStep {
                Button(next.title, action: next.go).buttonStyle(Press(kind: .filled)).padding(.top, 14).accessibilityIdentifier("next")
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.bottom, 12)
    }

    private func detail(_ text: String) -> some View {
        Text(text).sized(15.5, like: .subheadline).foregroundStyle(Look.soft).padding(.horizontal, 16)
    }
}

private struct CutOffCard: View {
    var body: some View {
        CardBox {
            HStack(alignment: .top, spacing: 12) {
                Mark(kind: .missed)
                VStack(alignment: .leading, spacing: 6) {
                    Heading("The keyboard cannot reach the app")
                    Soft(AppGroup.missing)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// What "Show the dot" is on Android.
private struct SessionCard: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        CardBox {
            Choice("Keep the microphone ready", size: 18, weight: .medium,
                   on: Binding(get: { model.coordinator.listening }, set: { model.setListening($0) }))
                .padding(.vertical, -8)
            if model.canWrite {                                        // before that there is enough to read
                Steady { Soft(model.coordinator.listening ? on : off) } longest: { Soft(on) }.padding(.top, 8)
            }
        }
    }

    private let off = "Then the dot in the keyboard records at once. While it is off, a tap on the dot opens LocalFlow first."

    private var on: String {
        let light = "The orange light at the top of the screen stays on, but nothing said outside a dictation is kept."
        guard let until = model.coordinator.until else { return "On until you switch it off. " + light }
        return "On until \(until.formatted(date: .omitted, time: .shortened)), longer when you dictate. " + light
    }
}

private struct PlaceCard: View {
    @EnvironmentObject private var model: AppModel
    let framed: Bool
    @State private var asksDelete = false
    @State private var asksMobile = false

    var body: some View {
        let settings = model.settings, size = ModelDownload.gigabytes(model.settings.speechModel.bytes)
        CardBox(framed: framed) {
            Heading("Who writes it down").padding(.bottom, 8)
            let place = Binding(get: { settings.place }, set: { settings.place = $0; model.becameActive() })
            Pick(text: "This phone", value: .phone, chosen: place)
            Pick(text: "My PC", value: .pc, chosen: place)
            Pick(text: "My PC, or this phone when the PC is away", value: .either, chosen: place)
            Soft(note)
            if settings.place != .pc {
                FieldLabel("Speech model on this phone (English)")
                let which = Binding(get: { settings.speechModel }, set: { settings.speechModel = $0 })
                Pick(text: "More accurate · " + ModelDownload.gigabytes(SpeechModel.accurate.bytes), value: .accurate, chosen: which)
                Pick(text: "Faster, for older phones · " + ModelDownload.gigabytes(SpeechModel.fast.bytes), value: .fast, chosen: which)
                state(model.model).padding(.top, 8)
                button(model.model)
            }
        }
        .alert("Use mobile data?", isPresented: $asksMobile) {
            Button("Wait for Wi-Fi") { model.startDownload(mobileData: false) }
            Button("Use mobile data") { model.startDownload(mobileData: true) }
        } message: { Text("You are not on Wi-Fi. The speech model is \(size).") }
        .confirmationDialog("Delete the speech model? You can download it again later (\(size)).", isPresented: $asksDelete, titleVisibility: .visible) {
            Button("Delete from this phone", role: .destructive) { model.models.delete(settings.speechModel) }
        }
    }

    private var note: String {
        switch model.settings.place {
        case .phone: "Works anywhere, also without internet. What you say never leaves the phone."
        case .pc: "LocalFlow on your PC does the work, over your own Tailscale network. Nothing to download here."
        case .either: "Uses the PC while it answers. When it is off or out of reach, this phone takes over by itself."
        }
    }

    @ViewBuilder private func state(_ now: ModelDownload.State) -> some View {
        switch now {
        case .loading(let done, let total, let waiting):
            VStack(alignment: .leading, spacing: 10) {
                Soft("\(ModelDownload.gigabytes(done)) of \(ModelDownload.gigabytes(total))" + (waiting ? " · waiting for Wi-Fi" : ""))
                ProgressView(value: Double(done), total: Double(max(1, total))).tint(Look.accent).accessibilityLabel("Download")
            }
        case .checking: Soft("Checking the files…")
        case .ready: Soft("Ready on this phone.")
        case .missing: Soft("One download, then it works without internet.")
        case .failed(let why): Soft(why)
        }
    }

    @ViewBuilder private func button(_ now: ModelDownload.State) -> some View {
        switch now {
        case .ready: Button("Delete from this phone") { asksDelete = true }.buttonStyle(Press(kind: .quiet, wide: false)).padding(.leading, -16)
        case .checking: EmptyView()
        case .loading: Button("Cancel download") { model.models.cancel(model.settings.speechModel) }.buttonStyle(Press(kind: .filled)).padding(.top, 12)
        case .missing, .failed:
            Button("Download") { if model.models.onWifi() { model.startDownload(mobileData: false) } else { asksMobile = true } }
                .buttonStyle(Press(kind: .filled)).padding(.top, 12)
        }
    }
}

private struct PcCard: View {
    @EnvironmentObject private var model: AppModel
    let framed: Bool
    @FocusState private var focus: Int?
    /// What is in the field; the setting is the same address, tidied up.
    @State private var address = ""

    var body: some View {
        let settings = model.settings
        CardBox(framed: framed) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Heading("PC connection")
                    Soft(model.pcText).contextMenu { Button("Copy", systemImage: "doc.on.doc") { model.copy(model.pcText) } }
                }
                Spacer(minLength: 0)
                if model.pcWorks {
                    Button(model.showsConnection ? "Hide" : "Show") { model.showsConnection.toggle() }
                        .buttonStyle(Press(kind: .quiet, wide: false)).padding(.trailing, -16)
                }
            }
            if !model.pcWorks || model.showsConnection {
                if settings.serverUrl.isEmpty {
                    Text("On the PC: right-click the dot → Phone setup → Copy setup line, then press Paste setup line here.")
                        .sized(14.5, like: .subheadline).foregroundStyle(Look.text).padding(.top, 12)
                }
                FieldLabel("Server URL")
                TextField("", text: $address,
                          prompt: Text(verbatim: "http://pc-name.tailnet.ts.net").foregroundStyle(Look.soft))
                    .keyboardType(.URL).focused($focus, equals: 1).modifier(Field(focused: focus == 1)).accessibilityLabel("Server URL")
                FieldLabel("Token")
                TextField("", text: Binding(get: { settings.token }, set: { settings.token = $0 }),
                          prompt: Text("PC tray → Phone setup").foregroundStyle(Look.soft))
                    .focused($focus, equals: 2).modifier(Field(focused: focus == 2)).accessibilityLabel("Token")
                Button("Paste setup line") { model.pasteSetupLine() }.buttonStyle(Press(kind: .filled)).padding(.top, 20)
                Beside {
                    Button("Test connection") { model.testConnection() }.buttonStyle(Press(kind: .tonal))
                    Button("Diagnose") { model.diagnose() }.buttonStyle(Press(kind: .tonal))
                }
                .padding(.top, 8)
            }
        }
        .textInputAutocapitalization(.never).autocorrectionDisabled()
        .onAppear { address = settings.serverUrl }
        .onChange(of: address) { if AppSettings.normaliseUrl(address) != settings.serverUrl { settings.serverUrl = address } }
        .onChange(of: settings.serverUrl) { if AppSettings.normaliseUrl(address) != settings.serverUrl { address = settings.serverUrl } }
    }
}

private struct StepsCard: View {
    @EnvironmentObject private var model: AppModel
    let framed: Bool

    var body: some View {
        CardBox(framed: framed) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Heading("Permissions")
                    Soft(model.allDone ? "All four are allowed." : "Each one is needed for the dot to work. Tap Open and follow the steps, then come back.")
                }
                Spacer(minLength: 0)
                if model.allDone {
                    Button(model.showsAllSteps ? "Hide" : "Show") { model.showsAllSteps.toggle() }
                        .buttonStyle(Press(kind: .quiet, wide: false)).padding(.trailing, -16)
                }
            }
            if !model.allDone || model.showsAllSteps {
                VStack(spacing: 0) {
                    row("Microphone", "Records your voice", model.micAllowed == .granted) { model.allowMicrophone() }
                    row("LocalFlow keyboard", "Shows the dot and types the text into any app", model.keyboardAdded) { model.showsKeyboardSteps = true }
                    row("Full Access", model.keyboardAdded && !model.fullAccess
                        ? "Lets the keyboard get your text from the app. The tick comes when you have opened the keyboard once"
                        : "Lets the keyboard get your text from the app", model.fullAccess) { model.showsKeyboardSteps = true }
                    row("Live Activities", "Shows that the microphone is ready, with a button to switch it off", model.liveActivities) { model.openSettings() }
                }
                .padding(.top, 8)
            }
        }
    }

    private func row(_ name: String, _ why: String, _ ok: Bool, open: @escaping () -> Void) -> some View {
        Beside(spacing: 14) {
            HStack(spacing: 14) {
                Mark(kind: ok ? .ok : .todo)
                VStack(alignment: .leading, spacing: 1) {
                    Text(name).sized(16).foregroundStyle(Look.text)
                    Soft(why)
                }
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("\(name). \(why)")
            .accessibilityValue(ok ? "Allowed" : "Not allowed yet")
            if !ok { Button("Open", action: open).buttonStyle(Press(kind: .tonal, wide: false)).accessibilityLabel("Open: \(name)") }
        }
        .padding(.vertical, 6).frame(minHeight: 64)
    }
}

/// A field to try it in, with a dot of its own that works before the keyboard has been added.
private struct TryCard: View {
    @EnvironmentObject private var model: AppModel
    let framed: Bool
    @State private var text = ""
    @FocusState private var typing: Bool

    var body: some View {
        CardBox(framed: framed) {
            Heading("Try it here")
            Soft(model.keyboardAdded ? "Tap into the field, hold the globe key, choose LocalFlow, tap the dot and talk. Or use the dot below."
                 : "Tap the dot below and talk. Tap it again when you are done.").padding(.top, 4)
            TextField("", text: $text, prompt: Text("Your words appear here").foregroundStyle(Look.soft), axis: .vertical)
                .lineLimit(2 ... 8).focused($typing).modifier(Field(focused: typing)).padding(.top, 12)
                .accessibilityLabel("Try it here").accessibilityIdentifier("try")
            HStack(spacing: 8) {
                TryDot { result in
                    if !result.empty { text += (text.isEmpty || text.last?.isWhitespace == true ? "" : " ") + result.text }
                }
                Soft(hint)
                Spacer(minLength: 0)
                if !text.isEmpty { Button("Clear") { text = "" }.buttonStyle(Press(kind: .quiet, wide: false)).padding(.trailing, -16) }
            }
            .padding(.top, 8)
        }
    }

    private var hint: String {
        switch model.coordinator.state {
        case .handsfree: "Tap when you are done"
        case .listening: "Let go when you are done"
        case .processing: "Writing down what you said"
        case .error: "Tap to see why, or to send it again"
        default: "Tap and talk, or hold while you talk"
        }
    }
}

/// The dot with the gestures of Android: hold to talk, or tap once and tap again when done.
private struct TryDot: View {
    @EnvironmentObject private var model: AppModel
    let took: (Dictated) -> Void
    @State private var recording: UUID?
    @State private var pressedAt: Date?
    @GestureState private var down = false
    @State private var holding = false

    var body: some View {
        let dot = model.coordinator
        DotView(state: dot.state == .asleep ? .ready : dot.state, level: dot.level)
            .frame(width: 64, height: 64).contentShape(.circle)
            .gesture(DragGesture(minimumDistance: 0).updating($down) { _, down, _ in down = true }
                .onChanged { _ in press() }.onEnded { _ in release() })
            .onChange(of: down) { if !down { letGo(of: pressedAt) } }
            .accessibilityElement()
            .accessibilityIdentifier("dot")
            .accessibilityLabel(label).accessibilityAddTraits(.isButton)
            .accessibilityAction { tap() }
    }

    private func press() {
        guard pressedAt == nil else { return }
        let at = Date()
        pressedAt = at
        Task {
            try? await Task.sleep(for: .milliseconds(400))
            guard pressedAt == at, [.ready, .asleep, .loading, .paused, .done].contains(model.coordinator.state) else { return }
            holding = true
            start(handsfree: false)
        }
    }

    private func release() {
        guard pressedAt != nil else { return }
        if holding { letGo() } else {
            pressedAt = nil
            tap()
        }
    }

    /// When the page takes the finger over for scrolling, nobody says that the press has ended.
    private func letGo(of press: Date?) {
        guard let press else { return }
        Task {
            try? await Task.sleep(for: .milliseconds(50))        // an ordinary end comes first
            if pressedAt == press { letGo() }
        }
    }

    private func letGo() {
        pressedAt = nil
        if holding, let recording { model.coordinator.finish(recording) }
        holding = false
    }

    private func tap() {
        switch model.coordinator.state {
        case .handsfree, .listening: if let recording { model.coordinator.finish(recording) }
        case .processing: break
        case .error: model.coordinator.askWhy()
        default: start(handsfree: true)
        }
    }

    private func start(handsfree: Bool) {
        let id = UUID()
        recording = id
        model.coordinator.start(id, handsfree: handsfree, answer: took)
    }

    private var label: String {
        switch model.coordinator.state {
        case .loading: "LocalFlow: the PC is warming up"
        case .asleep, .ready: "LocalFlow: ready. Tap to dictate"
        case .listening: "LocalFlow: recording"
        case .handsfree: "LocalFlow: recording hands-free. Tap to finish"
        case .processing: "LocalFlow: writing"
        case .done: "LocalFlow: text inserted"
        case .error: "LocalFlow: something went wrong. Tap for more"
        case .paused: "LocalFlow: paused on the PC"
        }
    }
}

private struct DotCard: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        let settings = model.settings
        CardBox {
            Heading("The dot").padding(.bottom, 4)
            Choice("Press Enter when you say “press enter”", on: Binding(get: { settings.pressEnter }, set: { settings.pressEnter = $0 }))
            Choice("Vibrate on state changes", on: Binding(get: { settings.haptics }, set: { settings.haptics = $0 }))
            Choice("Sounds", on: Binding(get: { settings.sounds }, set: { settings.sounds = $0 }))
            FieldLabel("Keep the microphone ready after the last dictation")
            ForEach(Idle.allCases) { idle in
                Pick(text: idle.name, value: idle, chosen: Binding(get: { settings.idle }, set: { settings.idle = $0; model.coordinator.use() }))
            }
            Soft("The iPhone's orange light is on for as long as the microphone is ready. What is said outside a dictation is thrown away at once and never saved.")
                .padding(.top, 8)
        }
    }
}

/// What "Recent insertions" is on Android. An iPhone does not tell a keyboard which app it types into.
private struct SaidCard: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        let said = model.coordinator.said, typed = model.insertions
        CardBox {
            HStack {
                Heading("Recent dictations")
                Spacer(minLength: 0)
                if !said.isEmpty { Button("Clear") { model.coordinator.forgetSaid() }.buttonStyle(Press(kind: .quiet, wide: false)).padding(.trailing, -16) }
            }
            if said.isEmpty {
                Soft("Nothing dictated yet. The last 15 appear here until the app is closed, in case one did not reach its text field. Hold one to copy it.")
                    .padding(.top, 4)
            }
            ForEach(said) { one in
                let way = typed.first { $0.recording == one.id }, arrived = one.here || way != nil
                let how = one.here || way?.confirmed == true ? "typed for you" : arrived ? "typed, but not seen to arrive" : "not typed: hold to copy it"
                HStack(alignment: .top, spacing: 12) {
                    Mark(kind: arrived ? .ok : .missed, size: 20).padding(.top, 1)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(one.text).sized(15.5, like: .subheadline).foregroundStyle(Look.text).lineLimit(4)
                        Soft("\(one.made.formatted(date: .omitted, time: .standard)) · \(how)")
                    }
                    Spacer(minLength: 0)
                }
                .padding(.vertical, 8).contentShape(.rect)
                .contextMenu { Button("Copy", systemImage: "doc.on.doc") { model.copy(one.text) } }
                .accessibilityElement(children: .combine)
                .accessibilityAction(named: "Copy") { model.copy(one.text) }
            }
        }
    }
}

private struct HowCard: View {
    private static let legend: [(DotState, String)] = [
        (.ready, "Ready"),
        (.listening, "Recording while you hold it"),
        (.handsfree, "Recording hands-free until you tap it"),
        (.processing, "Writing down what you said"),
        (.done, "Text inserted"),
        (.error, "Something went wrong. Tap it to see why. If the mark stays, your recording is kept and a tap sends it again"),
        (.asleep, "The microphone is off. Tap it to open LocalFlow, then swipe back"),
        (.loading, "The PC is still warming up"),
        (.paused, "LocalFlow is paused on the PC"),
    ]

    var body: some View {
        CardBox {
            Heading("How to use it")
            Soft("""
            In any app, tap into a text field, hold the globe key and choose LocalFlow. It also has normal keys, so you can stay on it.

            Hold the dot and talk; let go to send. Slide onto the X first to throw the recording away.

            Or tap it once and talk hands-free for as long as you like. Tap the tick on the right when you are done, or the X on the left to throw it away.

            To get the microphone ready without opening LocalFlow, add its switch to Control Center, or choose Start LocalFlow for the Action button (Settings → Action Button → Shortcut).
            """).padding(.top, 8)
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Self.legend, id: \.0) { state, text in
                    HStack(spacing: 10) {
                        DotView(state: state, level: 0.6, still: true).frame(width: 48, height: 48).padding(.leading, -6)
                        Text(text).sized(15, like: .subheadline).foregroundStyle(Look.text).fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 4).frame(minHeight: 56)
                }
            }
            .padding(.top, 12)
        }
    }
}
