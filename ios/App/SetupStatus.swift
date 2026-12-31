import Foundation

/// The headline of the main screen: the one thing that is worth knowing now. Pure, so it can be tested.
enum SetupStatus {
    enum Pc: Equatable { case unknown, checking, answered(PcHealth), failed(String) }

    /// What dictating cannot do without.
    enum Need: String { case microphone, keyboard = "LocalFlow keyboard", fullAccess = "Full Access" }

    struct Headline: Equatable { var mark: DotState, title: String, detail: String }

    static func of(connected: Bool, missing: [Need], listening: Bool, pc: Pc, place: SpeechPlace, model: ModelDownload.State) -> Headline {
        // With both, one of them is enough, and what the PC is doing is no reason to worry.
        place == .pc || place == .either && model != .ready && connected
            ? ofPc(connected, missing, listening, pc) : ofPhone(missing, listening, model)
    }

    private static func ofPhone(_ missing: [Need], _ listening: Bool, _ model: ModelDownload.State) -> Headline {
        switch model {
        case .loading(let done, let total, let waiting):
            return Headline(mark: .loading, title: waiting ? "Waiting for Wi-Fi" : "Downloading the speech model",
                            detail: "\(100 * done / max(1, total)) %. You can close the app meanwhile")
        case .checking: return Headline(mark: .loading, title: "Almost there", detail: "Checking the speech model")
        case .failed(let why): return Headline(mark: .error, title: "The download stopped", detail: why)
        case .missing:
            return Headline(mark: .ready, title: "Download the speech model", detail: "Then you can dictate without a PC and without internet")
        case .ready: return missing.isEmpty ? rest(listening) : steps(missing)
        }
    }

    private static func ofPc(_ connected: Bool, _ missing: [Need], _ listening: Bool, _ pc: Pc) -> Headline {
        if !connected { return Headline(mark: .ready, title: "Connect your PC", detail: "Paste the setup line from LocalFlow on your PC") }
        if !missing.isEmpty { return steps(missing) }
        switch pc {
        case .failed(let why): return Headline(mark: .error, title: "Not connected", detail: why)
        case .checking: return Headline(mark: .loading, title: "Connecting", detail: "Looking for your PC")
        case .answered(let health) where !health.error.isEmpty:
            return Headline(mark: .error, title: "The PC has a problem", detail: health.error)
        case .answered(let health) where !health.ready:
            return Headline(mark: .loading, title: "Almost there", detail: "The PC is warming up, or paused from its tray menu")
        default: return rest(listening)
        }
    }

    private static func rest(_ listening: Bool) -> Headline {
        listening ? Headline(mark: .ready, title: "Ready", detail: "Tap into a text field and choose the LocalFlow keyboard")
            : Headline(mark: .paused, title: "The microphone is off", detail: "Switch it on here, or tap the dot in the LocalFlow keyboard")
    }

    private static func steps(_ missing: [Need]) -> Headline {
        Headline(mark: .ready, title: missing.count == 1 ? "One step to go" : "\(missing.count) steps to go",
                 detail: "Still needed: " + missing.map(\.rawValue).joined(separator: ", "))
    }

    /// One line about the PC, for the connection card.
    static func describe(_ h: PcHealth, hasToken: Bool) -> String {
        var text = "Connected: LocalFlow \(h.version) · \(h.engine)" + (h.gpu ? " on GPU" : " on CPU")
        if !h.llm.isEmpty { text += " · " + h.llm + (h.llmOk ? "" : " (LLM down)") }
        text += h.ready ? " · ready" : h.error.isEmpty ? " · PC is warming up, try again in a minute" : "\n" + h.error
        if !hasToken { text += "\nNo token yet: dictation will get 401 until you paste one." }
        return text
    }
}
