import ActivityKit
import AppIntents
import SwiftUI

/// The Live Activity while the microphone is ready. Updated by the app itself, never by push.
struct ListeningActivity: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var state: DotState
        /// When the microphone goes off by itself.
        var until: Date?
    }
}

enum ListeningControlKind {
    static let kind = "tech.datafying.localflow.listening"
    static let key = "listening"
}

/// The way from a button outside the app to the app: iOS runs these intents in the app's own process.
@MainActor
enum Switchboard {
    /// Returns why it could not, nil when the microphone is ready.
    static var on: () async -> String? = { "Open LocalFlow once" }
    static var off: () -> Void = {}
}

struct CannotListen: Error, CustomLocalizedStringResourceConvertible {
    let why: String
    var localizedStringResource: LocalizedStringResource { "\(why)" }
}

/// For the Action button, Shortcuts and Siri. iOS lets such an intent start the microphone while another app is in
/// front, as long as a Live Activity shows it.
struct StartListening: AudioRecordingIntent, LiveActivityIntent {
    static let title: LocalizedStringResource = "Start LocalFlow"
    static let description = IntentDescription("Gets the microphone ready, so that the dot in the LocalFlow keyboard records at once.")

    @MainActor
    func perform() async throws -> some IntentResult {
        if let why = await Switchboard.on() { throw CannotListen(why: why) }
        return .result()
    }
}

/// The button on the Live Activity.
struct StopListening: LiveActivityIntent {
    static let title: LocalizedStringResource = "Switch LocalFlow's microphone off"

    @MainActor
    func perform() async throws -> some IntentResult {
        Switchboard.off()
        return .result()
    }
}

/// The switch in Control Center.
struct SetListening: SetValueIntent, AudioRecordingIntent, LiveActivityIntent {
    static let title: LocalizedStringResource = "LocalFlow microphone"
    static let isDiscoverable = false

    @Parameter(title: "On")
    var value: Bool

    @MainActor
    func perform() async throws -> some IntentResult {
        if !value { Switchboard.off() } else if let why = await Switchboard.on() { throw CannotListen(why: why) }
        return .result()
    }
}

extension DotState {
    /// In a few words, for the Live Activity.
    var words: String {
        switch self {
        case .asleep: "The microphone is off"
        case .loading: "The PC is warming up"
        case .ready: "Ready to dictate"
        case .listening: "Recording"
        case .handsfree: "Recording hands-free"
        case .processing: "Writing"
        case .done: "Text ready"
        case .error: "Something went wrong"
        case .paused: "Paused on the PC"
        }
    }
}

/// What the Lock Screen shows.
struct ListeningBanner: View {
    let state: DotState
    let until: Date?
    /// The app has not been heard of for a while: iOS has ended it.
    var gone = false

    init(state: DotState, until: Date?, gone: Bool = false) {
        (self.state, self.until, self.gone) = (state, until, gone || state == .asleep)
    }

    var body: some View {
        HStack(spacing: 12) {
            DotView(state: gone ? .paused : state, still: true).frame(width: 52, height: 52)
            VStack(alignment: .leading, spacing: 2) {
                Text(gone ? "The microphone is off" : state.words).font(.headline).foregroundStyle(Look.text)
                ListeningUntil(until: gone ? nil : until, gone: gone).font(.subheadline).foregroundStyle(Look.soft)
            }
            Spacer(minLength: 4)
            if !gone { StopButton() }
        }
        .padding(14)
    }
}

struct ListeningUntil: View {
    let until: Date?
    var gone = false
    var body: some View {
        if gone { Text("Open LocalFlow to go on") }
        else if let until { Text("On until \(until, style: .time)") }
        else { Text("On until you switch it off") }
    }
}

struct StopButton: View {
    var body: some View {
        Button(intent: StopListening()) { Text("Off").font(.subheadline.weight(.semibold)).lineLimit(1).fixedSize().padding(.horizontal, 6) }
            .buttonStyle(.borderedProminent).buttonBorderShape(.capsule).tint(Look.tonal).foregroundStyle(Look.onTonal)
            .accessibilityLabel("Switch the microphone off")
    }
}
