import ActivityKit
import Combine
import SwiftUI
import UIKit
import WidgetKit

/// Everything the screens show, in one place, and what their buttons do.
@MainActor
final class AppModel: ObservableObject {
    /// A card that the page scrolls to and frames for a moment.
    enum Card: String { case place, pc, steps, tryIt }

    let settings: AppSettings
    let coordinator: Coordinator
    let models: ModelStore
    private let pcLink: PcLink
    private let mic: Microphone
    private let mailbox: Mailbox
    private let tones = Tones()

    @Published private(set) var pc = SetupStatus.Pc.unknown
    @Published private(set) var pcText = "Not tested yet."
    @Published private(set) var micAllowed = MicPermission.unasked
    @Published private(set) var keyboardAdded = false
    @Published private(set) var fullAccess = false
    @Published private(set) var liveActivities = true
    /// Has dictated before. Looked up when the app opens and not later, or the page would jump after the first text.
    @Published private(set) var knowsTheWay = false
    @Published private(set) var toast = ""
    /// The page that says "swipe back" is up.
    @Published var showsWayBack = false
    @Published var showsKeyboardSteps = false
    @Published var goTo: Card?
    /// All steps are done, but the user wants to see the list; the same for the address and the token.
    @Published var showsAllSteps = false
    @Published var showsConnection = false
    /// The app was signed without its App Group, so the keyboard cannot reach it.
    let cutOff: Bool

    private var toastAt = Date.distantPast
    /// Far in the future while another app is in front.
    private var cameToFront = Date.distantFuture
    private var bag: Set<AnyCancellable> = []

    init() {
        #if DEBUG
        if Demo.has("fresh") { Self.forget() }
        #endif
        let shared = Plug.mailbox()
        cutOff = shared == nil || Self.asked("noGroup")
        mailbox = shared ?? MemoryMailbox()
        settings = AppSettings()
        #if DEBUG
        let file: Microphone? = Demo.text("micFile").flatMap { FileMicrophone($0) }
        let fake: ModelStore? = Demo.text("model").map { FakeModels($0) }
        mic = file ?? PhoneMicrophone()
        models = fake ?? Plug.models()
        pcLink = Demo.has("pc") ? FakePc() : Plug.pc(settings)
        #else
        mic = PhoneMicrophone()
        models = Plug.models()
        pcLink = Plug.pc(settings)
        #endif
        weak var later: Coordinator?
        var speech = Plug.speech(settings) { later?.pcSays($0) }
        #if DEBUG
        if let says = Demo.text("says") { speech = FakeSpeech(says) }
        #endif
        coordinator = Coordinator(settings: settings, speech: speech, mic: mic, mailbox: mailbox, outside: Island())
        later = coordinator

        coordinator.toast = { [weak self] in self?.say($0) }
        coordinator.cue = { [weak self] in
            guard let self else { return }
            if settings.sounds { tones.play($0) }
            if settings.haptics && UIApplication.shared.applicationState == .active { UIImpactFeedbackGenerator(style: .light).impactOccurred() }
        }
        coordinator.keepAwake = {
            var id = UIBackgroundTaskIdentifier.invalid
            let end = {
                if id != .invalid { UIApplication.shared.endBackgroundTask(id) }
                id = .invalid
            }
            id = UIApplication.shared.beginBackgroundTask(expirationHandler: end)
            return end
        }
        for changes in [settings.objectWillChange.eraseToAnyPublisher(), coordinator.objectWillChange.eraseToAnyPublisher(), models.changes] {
            changes.receive(on: RunLoop.main).sink { [weak self] in self?.objectWillChange.send() }.store(in: &bag)
        }
        coordinator.$wish.compactMap { $0 }.receive(on: RunLoop.main).sink { [weak self] wish in
            if UIApplication.shared.applicationState == .active { self?.show(wish) }
        }.store(in: &bag)
        Switchboard.on = { [weak self] in
            guard let self else { return "Open LocalFlow once" }
            if mic.permission != .granted { return "Open LocalFlow and allow the microphone first" }
            return await coordinator.listen() ? nil : coordinator.message
        }
        Switchboard.off = { [weak self] in self?.coordinator.stopListening() }
        look()
    }

    static func asked(_ name: String) -> Bool {
        #if DEBUG
        Demo.has(name)
        #else
        false
        #endif
    }

    #if DEBUG
    private var demoMic = Demo.text("mic")
    private static func forget() {
        for store in [AppGroup.defaults, .standard] { store?.dictionaryRepresentation().keys.forEach { store?.removeObject(forKey: $0) } }
        if let folder = AppGroup.folder { try? FileManager.default.removeItem(at: folder.appendingPathComponent("Library/Caches/mailbox")) }
    }
    #endif

    // ---------------------------------------------------------------- what is done already
    /// Looks again at everything the user may have changed in Settings.
    func look() {
        micAllowed = mic.permission
        // It can only have told us that it was on screen when it had been added, and with Full Access.
        let seen = mailbox.keyboardSeen != nil
        let added = UserDefaults.standard.stringArray(forKey: "AppleKeyboards") ?? []
        keyboardAdded = seen || Self.keyboardId.map(added.contains) == true || Self.asked("keyboard")
        fullAccess = seen || Self.asked("fullAccess")
        liveActivities = ActivityAuthorizationInfo().areActivitiesEnabled
        if cameToFront == .distantFuture || cameToFront.timeIntervalSinceNow > -1 { knowsTheWay = settings.hasDictated }
        #if DEBUG
        if let mic = demoMic { micAllowed = mic == "granted" ? .granted : mic == "denied" ? .denied : .unasked }
        #endif
    }

    /// The keyboard inside this app. Tools that sign the app again may have given it another id.
    static let keyboardId: String? = {
        let parts = Bundle.main.builtInPlugInsURL.flatMap { try? FileManager.default.contentsOfDirectory(at: $0, includingPropertiesForKeys: nil) } ?? []
        return parts.compactMap(Bundle.init(url:)).first {
            ($0.object(forInfoDictionaryKey: "NSExtension") as? [String: Any])?["NSExtensionPointIdentifier"] as? String == "com.apple.keyboard-service"
        }?.bundleIdentifier
    }()

    var missing: [SetupStatus.Need] {
        var missing: [SetupStatus.Need] = []
        if micAllowed != .granted { missing.append(.microphone) }
        if !keyboardAdded { missing.append(.keyboard) }
        if !fullAccess { missing.append(.fullAccess) }
        return missing
    }

    var insertions: [Letters.Insertion] { mailbox.insertions }
    var allDone: Bool { missing.isEmpty && liveActivities }
    var model: ModelDownload.State { models.state(settings.speechModel) }

    var headline: SetupStatus.Headline {
        switch coordinator.state {
        case .listening: return .init(mark: .listening, title: "Recording", detail: "Let go when you are done")
        case .handsfree: return .init(mark: .handsfree, title: "Recording hands-free", detail: "Tap the dot when you are done")
        case .processing: return .init(mark: .processing, title: "Writing", detail: "Your text is on its way")
        case .done: return .init(mark: .done, title: "Done", detail: "Your text is there")
        case .error: return .init(mark: .error, title: "Something went wrong", detail: coordinator.message)
        default:
            let here = SetupStatus.of(connected: settings.hasPc, missing: missing, listening: coordinator.listening && coordinator.state != .asleep,
                                      pc: pc, place: settings.place, model: model)
            guard here.mark == .ready, coordinator.state == .loading || coordinator.state == .paused else { return here }
            return .init(mark: coordinator.state, title: coordinator.state == .paused ? "Paused on the PC" : "Almost there",
                         detail: coordinator.state == .paused ? "Resume LocalFlow from its tray menu" : "The PC is warming up")
        }
    }

    /// Somebody is there to write it down: the model, or a PC.
    var canWrite: Bool { settings.place == .pc ? settings.hasPc : model == .ready || settings.place == .either && settings.hasPc }

    /// The button under the headline: the next step, or nothing when all is well.
    var nextStep: (title: String, go: () -> Void)? {
        guard canWrite else { return nil }                   // the button for that is on the first card
        switch missing.first {
        case .microphone: return ("Allow the microphone", { self.allowMicrophone() })
        case .keyboard: return ("Add the keyboard", { self.showsKeyboardSteps = true })
        case .fullAccess: return ("Allow Full Access", { self.showsKeyboardSteps = true })
        case nil: return knowsTheWay ? nil : ("Try it", { self.goTo = .tryIt })
        }
    }

    func allowMicrophone() {
        #if DEBUG
        if demoMic != nil {
            demoMic = "granted"
            return look()
        }
        #endif
        Task {
            if mic.permission == .unasked { _ = await mic.ask() } else { openSettings() }
            look()
        }
    }

    func openSettings() {
        if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
    }

    // ---------------------------------------------------------------- coming and going
    func becameActive() {
        if cameToFront == .distantFuture { cameToFront = Date() }
        look()
        if settings.place != .phone && !settings.serverUrl.isEmpty { askPc() }
        if let wish = coordinator.wish { show(wish) }
    }

    func leftScreen() {
        showsWayBack = false
        cameToFront = .distantFuture
    }

    /// localflow://listen: somebody tapped the dot in the keyboard while the app was not listening.
    func open(_ url: URL) {
        guard url.scheme == "localflow", url.host() == "listen" else { return }
        // The keyboard may be open in this very app; then there is no way back to show.
        let fromElsewhere = Date().timeIntervalSince(cameToFront) < 1.5
        look()
        let place = settings.place
        if !canWrite { return show(place == .pc ? .pc : .model) }
        if fromElsewhere { showsWayBack = true }
        Task {
            if !(await coordinator.listen()) { showsWayBack = false }
            look()
            if let wish = coordinator.wish { show(wish) }
        }
    }

    private func show(_ wish: Coordinator.Wish) {
        coordinator.wish = nil
        switch wish {
        case .model: goTo = .place
        case .pc:
            showsConnection = true
            goTo = .pc
        case .microphone: goTo = .steps
        }
    }

    func setListening(_ on: Bool) {
        if on { Task { await coordinator.listen(); look() } } else { coordinator.stopListening() }
    }

    // ---------------------------------------------------------------- the model
    func startDownload(mobileData: Bool) {
        if let why = models.start(settings.speechModel, mobileData: mobileData) { say(why) }
    }

    // ---------------------------------------------------------------- the PC
    var pcWorks: Bool {
        if case .answered(let health) = pc { return health.ready && !settings.token.isEmpty }
        return false
    }

    func pasteSetupLine() {
        guard let (url, token) = AppSettings.parseSetupLine(UIPasteboard.general.string) else {
            return say("Clipboard does not contain a URL|TOKEN line. On the PC: tray icon → Phone setup → Copy.")
        }
        settings.serverUrl = url
        settings.token = token
        // Echo the host so the user can see the right PC was picked up; never the token.
        say("Setup line pasted: PC is \(URL(string: url)?.host() ?? url). Testing the connection…")
        testConnection()
    }

    func testConnection() {
        showsConnection = true                               // do not fold it away under the user's hands
        pcText = "Testing \(settings.serverUrl) …"
        askPc()
    }

    /// Asks the PC how it is and shows the answer in the headline and on the connection card.
    private func askPc() {
        if case .answered = pc {} else { pc = .checking }
        Task {
            do {
                let health = try await pcLink.health()
                pc = .answered(health)
                pcText = SetupStatus.describe(health, hasToken: !settings.token.isEmpty)
            } catch {
                let why = Self.explain(error)
                pc = .failed(why)
                pcText = why
            }
        }
    }

    static func explain(_ error: Error) -> String {
        guard let error = error as? PcError else { return "Error: \(error.localizedDescription)" }
        switch error.kind {
        case .noDns, .refused, .unreachable, .badUrl: return error.message
        case .network: return error.message + ". Is Tailscale on (phone and PC), and is phone access enabled in the PC tray?"
        default: return "Error: \(error.message)"
        }
    }

    /// The same call, but it writes down which failure it was, so that it can go into a bug report.
    func diagnose() {
        showsConnection = true
        pcText = "Diagnosing…"
        Task {
            do {
                let h = try await pcLink.health()
                pcText = "Reachable. LocalFlow \(h.version) on the PC, " + (h.ready ? "ready" : "not ready yet")
                    + (h.llmOk ? ", cleanup LLM up" : ", cleanup LLM down (rules-only)") + "\nNothing to diagnose: the network path is fine."
            } catch let error as PcError {
                let verdict = switch error.kind {
                case .noDns: "Name does not resolve → " + error.message
                case .refused: "Connection refused → " + error.message
                case .unreachable: "No answer / no route → " + error.message
                case .badUrl: "Address problem → " + error.message
                default: "\(error.kind): \(error.message)"
                }
                pcText = "\(verdict)\n\nkind=\(error.kind)  error=\(error.causeName.isEmpty ? "PcError" : error.causeName)"
                    + (error.status == 0 ? "" : "  http=\(error.status)")
            } catch { pcText = "Unexpected: \(error)" }
        }
    }

    // ---------------------------------------------------------------- a word to the user
    func say(_ text: String) {
        toast = text
        toastAt = Date()
        UIAccessibility.post(notification: .announcement, argument: text)
        Task {
            try? await Task.sleep(for: .seconds(4))
            if Date().timeIntervalSince(toastAt) > 3.8 { toast = "" }
        }
    }

    func copy(_ text: String) {
        UIPasteboard.general.string = text
        say("Copied")
    }
}
