import ActivityKit
import AppIntents
import SwiftUI
import WidgetKit

@main
struct LocalFlowWidgets: WidgetBundle {
    var body: some Widget {
        ListeningLiveActivity()
        ListeningControl()
    }
}

struct ListeningLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: ListeningActivity.self) { context in
            ListeningBanner(state: context.state.state, until: context.state.until, gone: context.isStale)
                .activityBackgroundTint(Look.card)
        } dynamicIsland: { context in
            let state = context.isStale ? .paused : context.state.state
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) { DotView(state: state, still: true).frame(width: 52, height: 52) }
                DynamicIslandExpandedRegion(.trailing) { StopButton().frame(maxHeight: .infinity) }
                DynamicIslandExpandedRegion(.center) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(state.words).font(.headline)
                        ListeningUntil(until: context.state.until, gone: context.isStale).font(.subheadline).foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            } compactLeading: {
                DotView(state: state, still: true).frame(width: 28, height: 28).accessibilityLabel("LocalFlow")
            } compactTrailing: {
                Image(systemName: symbol(state)).foregroundStyle(tint(state)).accessibilityLabel(state.words)
            } minimal: {
                DotView(state: state, still: true).frame(width: 28, height: 28).accessibilityLabel(state.words)
            }
            .keylineTint(tint(state))
        }
    }

    private func symbol(_ state: DotState) -> String {
        switch state {
        case .listening, .handsfree: "waveform"
        case .processing: "ellipsis"
        case .error: "exclamationmark"
        case .asleep, .paused: "moon"
        default: "mic"
        }
    }

    private func tint(_ state: DotState) -> Color {
        switch state {
        case .listening, .error: Color(red: 1, green: 0.35, blue: 0.32)
        case .handsfree: Color(red: 1, green: 0.6, blue: 0.22)
        case .processing, .loading: Color(red: 0.38, green: 0.68, blue: 1)
        default: Color(red: 0.78, green: 0.82, blue: 0.87)
        }
    }
}

struct ListeningControl: ControlWidget {
    struct Provider: ControlValueProvider {
        let previewValue = false
        func currentValue() async throws -> Bool { AppGroup.defaults?.bool(forKey: ListeningControlKind.key) ?? false }
    }

    var body: some ControlWidgetConfiguration {
        StaticControlConfiguration(kind: ListeningControlKind.kind, provider: Provider()) { on in
            ControlWidgetToggle("LocalFlow", isOn: on, action: SetListening()) { on in
                Label(on ? "Ready" : "Off", systemImage: "waveform")
            }
        }
        .displayName("Start LocalFlow")
        .description("Gets the microphone ready for the dot in the keyboard.")
    }
}
