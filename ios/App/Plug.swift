import Combine
import Foundation

/// The one place where this part meets the speech engine (ios/Engine) and the mailbox (ios/Shared).
@MainActor
enum Plug {
    /// Nil when the app was signed without its App Group: then the app cannot reach its keyboard.
    static func mailbox() -> Mailbox? { AppMailbox() }
    static func models() -> ModelStore { ModelDownload.shared }
    static func pc(_ settings: AppSettings) -> PcLink { PcClient(settings: settings) }
    static func speech(_ settings: AppSettings, onPc: @escaping @MainActor (PcState) -> Void) -> Speech {
        let chooser = SpeechChooser(settings: settings)
        chooser.onPc = { state in Task { @MainActor in onPc(state) } }
        return chooser
    }
}

/// What the app needs of the mailbox between itself and the keyboard.
@MainActor
protocol Mailbox: AnyObject {
    func publish(_ status: Status)
    func deliver(_ result: Dictated)
    /// `take` gets every command from now on, also while the app is in the background.
    func commands(_ take: @escaping @MainActor (Command) -> Void)
    /// When the keyboard was last on screen with Full Access; nil when never.
    var keyboardSeen: Date? { get }
    /// What the keyboard has typed, and whether the text was seen to arrive.
    var insertions: [Letters.Insertion] { get }
}

extension AppMailbox: Mailbox {}

/// Keeps everything in this process: for tests, and for an app that has no App Group.
@MainActor
final class MemoryMailbox: Mailbox {
    private(set) var statuses: [Status] = []
    private(set) var results: [Dictated] = []
    var keyboardSeen: Date?
    var insertions: [Letters.Insertion] = []
    private var take: ((Command) -> Void)?
    func publish(_ status: Status) { statuses = statuses.suffix(499) + [status] }
    func deliver(_ result: Dictated) { results = results.suffix(49) + [result] }
    func commands(_ take: @escaping @MainActor (Command) -> Void) { self.take = take }
    func send(_ command: Command) { take?(command) }
}

/// What the screens need of the model download.
@MainActor
protocol ModelStore: AnyObject {
    var changes: AnyPublisher<Void, Never> { get }
    func state(_ model: SpeechModel) -> ModelDownload.State
    func start(_ model: SpeechModel, mobileData: Bool) -> String?
    func cancel(_ model: SpeechModel)
    func delete(_ model: SpeechModel)
    func onWifi() -> Bool
}

extension ModelDownload: ModelStore {
    var changes: AnyPublisher<Void, Never> { objectWillChange.map { _ in }.receive(on: RunLoop.main).eraseToAnyPublisher() }
}

/// What the screens need of the PC.
protocol PcLink: AnyObject {
    func health() async throws -> PcHealth
}

extension PcClient: PcLink {}
