import Foundation

/// Tells the other processes that there is something in the mailbox. It carries nothing itself, and a ring
/// that nobody hears is lost: whoever listens also looks from time to time.
final class Bell {
    enum Name: String {
        case toApp = "tech.datafying.localflow.command"
        case toKeyboard = "tech.datafying.localflow.news"
    }

    private let heard: () -> Void

    init(_ name: Name, _ heard: @escaping () -> Void) {
        self.heard = heard
        CFNotificationCenterAddObserver(
            CFNotificationCenterGetDarwinNotifyCenter(), Unmanaged.passUnretained(self).toOpaque(),
            { _, bell, _, _, _ in
                guard let bell else { return }
                Unmanaged<Bell>.fromOpaque(bell).takeUnretainedValue().heard()
            },
            name.rawValue as CFString, nil, .deliverImmediately)
    }

    deinit {
        CFNotificationCenterRemoveEveryObserver(CFNotificationCenterGetDarwinNotifyCenter(), Unmanaged.passUnretained(self).toOpaque())
    }

    static func ring(_ name: Name) {
        CFNotificationCenterPostNotification(
            CFNotificationCenterGetDarwinNotifyCenter(), CFNotificationName(name.rawValue as CFString), nil, nil, true)
    }
}
