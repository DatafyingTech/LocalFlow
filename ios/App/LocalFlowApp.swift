import SwiftUI
import UIKit

final class AppDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        _ = ModelDownload.shared                             // picks up a download from an earlier run
        return true
    }

    func application(_ application: UIApplication, handleEventsForBackgroundURLSession identifier: String, completionHandler: @escaping () -> Void) {
        ModelDownload.shared.finishEvents = completionHandler
    }

    func applicationWillTerminate(_ application: UIApplication) {
        MainActor.assumeIsolated { Switchboard.off() }
        Island.endNow()
    }
}

@main
struct LocalFlowApp: App {
    @UIApplicationDelegateAdaptor private var delegate: AppDelegate
    /// Made at once and not with the first window: a button outside the app may start it without one.
    @StateObject private var model: AppModel
    @Environment(\.scenePhase) private var phase

    init() {
        let model = AppModel()
        _model = StateObject(wrappedValue: model)
    }

    var body: some Scene {
        WindowGroup {
            HomeScreen()
                .environmentObject(model)
                .onOpenURL { model.open($0) }
                #if DEBUG
                .preferredColorScheme(Demo.text("look") == "dark" ? .dark : nil)
                #endif
        }
        .onChange(of: phase, initial: true) { _, phase in
            if phase == .active { model.becameActive() } else if phase == .background { model.leftScreen() }
        }
    }
}
