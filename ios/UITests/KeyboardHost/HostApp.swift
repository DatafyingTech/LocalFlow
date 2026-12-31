import SwiftUI
import UIKit

/// Only for the tests: an app with a few text fields that also plays the part of LocalFlow, so that the
/// keyboard has somebody to talk to. What it does is chosen with FAKE and TEXT in the environment.
@main
struct HostApp: App {
    @StateObject private var fake = FakeApp()
    var body: some Scene { WindowGroup { HostScreen(fake: fake).preferredColorScheme(ProcessInfo.processInfo.environment["DARK"] == nil ? .light : .dark) } }
}

@MainActor final class FakeApp: ObservableObject {
    @Published var log = ""
    private let mode: String, text: String
    private let box = AppMailbox()
    private var status = Status()
    private var voice: Timer?

    init() {
        let env = ProcessInfo.processInfo.environment
        mode = env["FAKE"] ?? "ready"
        text = env["TEXT"] ?? "This is what I said."
        // Nothing left over from the test before.
        if let store = Stores.shared { for old in Letters(store: store).results() { _ = Letters(store: store).take(old.recording) } }
        AppGroup.defaults?.set(env["BARE"] != nil, forKey: "bare")
        guard mode != "none" else { return }
        if mode != "asleep" { tell(.ready) }
        box?.commands { [weak self] in self?.obey($0) }
    }

    private func tell(_ state: DotState, _ recording: UUID? = nil, level: Float = 0, _ message: String = "") {
        status = Status(state: state, recording: recording, level: level, message: message)
        box?.publish(status)
    }

    private func obey(_ command: Command) {
        log += command.kind.rawValue + " "
        if mode == "deaf" { return }
        let id = command.recording
        switch command.kind {
        case .start:
            if mode == "mic" { return tell(.error, nil, "Microphone is busy or unavailable") }
            let state = command.handsfree ? DotState.handsfree : .listening
            tell(state, id)
            var beat = 0.0
            voice = .scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in
                MainActor.assumeIsolated {
                    beat += 1
                    self?.tell(state, id, level: Float(0.5 + 0.4 * sin(beat * 0.9)))
                }
            }
        case .cancel:
            voice?.invalidate()
            tell(.ready)
        case .finish, .retry:
            voice?.invalidate()
            tell(.processing, id)
            let fails = mode == "failing" && command.kind == .finish
            DispatchQueue.main.asyncAfter(deadline: .now() + (mode == "slow" ? 9 : 0.8)) { [self] in
                if fails { return tell(.error, id, "The PC is offline or asleep") }
                box?.deliver(Dictated(recording: id, text: mode == "empty" ? "" : text, pressEnter: mode == "enter", empty: mode == "empty"))
                tell(.ready)
            }
        }
    }
}

struct HostScreen: View {
    @ObservedObject var fake: FakeApp
    @State private var sent = 0
    private let numbers = ProcessInfo.processInfo.environment["KIND"] ?? ""

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Field(name: "first", box: true).frame(height: 90).border(.gray)
            Field(name: "second", box: false, enter: .send) { sent += 1 }.frame(height: 34).border(.gray)
            Field(name: "third", box: false, kind: numbers == "email" ? .emailAddress : numbers == "url" ? .URL : numbers == "number" ? .decimalPad : .webSearch, enter: .search)
                .frame(height: 34).border(.gray)
            Text("sent \(sent)").accessibilityIdentifier("sent")
            TimelineView(.periodic(from: .now, by: 1)) { _ in
                Text(AppGroup.defaults?.string(forKey: "facts") ?? "").accessibilityIdentifier("facts")
            }
            Button("hide") { UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil) }
            Text(fake.log).accessibilityIdentifier("log")
            Spacer()
        }
        .padding()
    }
}

/// UIKit's own text view and text field, as most apps use them.
struct Field: UIViewRepresentable {
    var name: String, box: Bool, kind = UIKeyboardType.default, enter = UIReturnKeyType.default
    var sent: () -> Void = {}

    final class Watcher: NSObject, UITextFieldDelegate {
        var sent: () -> Void = {}
        func textFieldShouldReturn(_ field: UITextField) -> Bool {
            sent()
            return false
        }
    }

    func makeCoordinator() -> Watcher { Watcher() }

    func makeUIView(context: Context) -> UIView {
        if box {
            let view = UITextView()
            view.font = .systemFont(ofSize: 17)
            view.keyboardType = kind
            view.accessibilityIdentifier = name
            return view
        }
        let field = UITextField()
        field.keyboardType = kind
        field.returnKeyType = enter
        field.delegate = context.coordinator
        field.accessibilityIdentifier = name
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return field
    }

    func updateUIView(_ view: UIView, context: Context) { context.coordinator.sent = sent }
}
