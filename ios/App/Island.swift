import ActivityKit
import AppIntents
import WidgetKit

/// Keeps the Live Activity and the switch in Control Center in step with the app.
@MainActor
final class Island: Outside {
    /// iOS cannot ask an app that it has ended, so what it shows goes grey when nothing new comes for so long.
    private static let trust = 20 * 60.0
    private var activity: Activity<ListeningActivity>?
    private var last: ListeningActivity.ContentState?
    private var updatedAt = Date.distantPast

    func show(_ state: DotState, until: Date?) {
        let new = ListeningActivity.ContentState(state: state == .done ? .ready : state, until: until)
        if new == last && Date().timeIntervalSince(updatedAt) < Self.trust / 2 { return }
        let first = last == nil
        last = new
        updatedAt = Date()
        let content = ActivityContent(state: new, staleDate: Date().addingTimeInterval(Self.trust))
        if let activity, activity.activityState == .active || activity.activityState == .stale {
            Task { await activity.update(content) }
        } else if ActivityAuthorizationInfo().areActivitiesEnabled {
            activity = try? Activity.request(attributes: ListeningActivity(), content: content)
        }
        if first { ControlCenter.shared.reloadControls(ofKind: ListeningControlKind.kind) }
    }

    func end() {
        last = nil
        activity = nil
        for old in Activity<ListeningActivity>.activities { Task { await old.end(nil, dismissalPolicy: .immediate) } }
        ControlCenter.shared.reloadControls(ofKind: ListeningControlKind.kind)
    }

    /// The app is being closed: iOS waits a moment for this.
    nonisolated static func endNow() {
        let done = DispatchSemaphore(value: 0)
        Task.detached {
            for old in Activity<ListeningActivity>.activities { await old.end(nil, dismissalPolicy: .immediate) }
            done.signal()
        }
        _ = done.wait(timeout: .now() + 2)
    }
}

struct Shortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: StartListening(), phrases: ["Start \(.applicationName)", "Dictate with \(.applicationName)"],
                    shortTitle: "Start LocalFlow", systemImageName: "waveform")
    }
}
