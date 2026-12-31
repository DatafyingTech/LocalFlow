import SwiftUI
import UIKit

/// Opens the app from the keyboard. UIKit has no call for that which works in a keyboard
/// (`extensionContext.open` does nothing there), but SwiftUI's `openURL` does.
final class Door: UIView {
    static let app = URL(string: "localflow://listen")!

    fileprivate final class Way { var open: OpenURLAction? }
    private let way = Way()
    private var host: UIViewController?

    private struct Knob: View {
        let way: Way
        @Environment(\.openURL) private var openURL
        var body: some View { Color.clear.onAppear { way.open = openURL } }
    }

    /// SwiftUI takes a moment and some memory to start, so it only does when the app is asleep.
    func build(in parent: UIViewController) {
        guard host == nil else { return }
        let host = UIHostingController(rootView: Knob(way: way))
        host.view.backgroundColor = .clear
        host.view.frame = bounds
        parent.addChild(host)
        addSubview(host.view)
        host.didMove(toParent: parent)
        self.host = host
    }

    func open() { way.open?(Self.app) }
}
