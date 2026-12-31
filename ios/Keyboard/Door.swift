import SwiftUI
import UIKit

/// Opens the app from the keyboard. Keyboards have no call for that of their own; a SwiftUI link is the public
/// way that works. So while the app is asleep an invisible link lies over the dot.
final class Door: UIView {
    static let app = URL(string: "localflow://listen")!

    fileprivate final class Way { var open: ((URL, @escaping (Bool) -> Void) -> Void)? }
    private let way = Way()
    private var host: UIViewController?
    var used: () -> Void = {}

    private struct Knob: View {
        let way: Way, used: () -> Void
        @Environment(\.openURL) private var openURL

        var body: some View {
            Link(destination: Door.app) { Color.black.opacity(0.011).contentShape(Rectangle()) }
                .simultaneousGesture(TapGesture().onEnded { used() })
                .accessibilityLabel("LocalFlow: asleep. Tap to open the app")
                .accessibilityIdentifier("door")
                .onAppear { way.open = { url, done in openURL(url) { done($0) } } }
        }
    }

    /// SwiftUI takes a moment and some memory to start, so it only does when it is needed.
    func build(in parent: UIViewController) {
        guard host == nil else { return }
        let host = UIHostingController(rootView: Knob(way: way, used: { [weak self] in self?.used() }))
        host.view.backgroundColor = .clear
        parent.addChild(host)
        addSubview(host.view)
        host.didMove(toParent: parent)
        self.host = host
        setNeedsLayout()
    }

    /// The same without a finger on the link, for VoiceOver and for a finger that rested.
    func open(_ done: @escaping (Bool) -> Void) {
        guard let open = way.open else { return done(false) }
        open(Self.app, done)
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        host?.view.frame = bounds
    }
}
