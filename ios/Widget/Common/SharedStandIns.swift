import SwiftUI

// Stand-ins with the names and shapes of ios/Shared (AppGroup, DotArt, DotView): delete this file once the real ones are there.

enum AppGroup {
    static let id = Bundle.main.object(forInfoDictionaryKey: "LocalFlowGroup") as? String
    static var defaults: UserDefaults? { id.flatMap(UserDefaults.init(suiteName:)) }
    static let missing = "The app and its keyboard cannot reach each other. Install LocalFlow again with a tool that keeps App Groups."
}

enum DotArt {
    static func loudness(_ rms: Float) -> Float { min(1, max(0, log10(max(rms, 1e-6) / 0.001) / log10(120))) }
}

struct DotView: View {
    var state: DotState, level: Float = 0, still = false, open = false
    var body: some View {
        Circle().fill(Color(red: 0.13, green: 0.16, blue: 0.21)).overlay { Text(state.rawValue).font(.caption2).foregroundStyle(.white) }.padding(6)
            .accessibilityHidden(true)
    }
}
