#if DEBUG
import AVFAudio
import Combine
import Foundation
import UIKit

/// Launch arguments for tests, such as `-micFile /path/some.wav`. None of this is in a release.
enum Demo {
    static func text(_ name: String) -> String? { UserDefaults.standard.string(forKey: name) }
    static func has(_ name: String) -> Bool { text(name) != nil }

    /// A line for the test that started the app: it cannot see what the app prints.
    static func note(_ line: String) {
        guard let path = ProcessInfo.processInfo.environment["LOCALFLOW_NOTES"] else { return }
        if !FileManager.default.fileExists(atPath: path) { FileManager.default.createFile(atPath: path, contents: nil) }
        guard let file = FileHandle(forWritingAtPath: path) else { return }
        _ = try? file.seekToEnd()
        try? file.write(contentsOf: Data((line + "\n").utf8))
        try? file.close()
    }

    /// What was recorded, beside the notes, so that a wrong text can be listened to.
    static func keep(_ recording: GrowingRecording) {
        guard let path = ProcessInfo.processInfo.environment["LOCALFLOW_NOTES"] else { return }
        let folder = URL(fileURLWithPath: path).deletingLastPathComponent().appendingPathComponent("clips")
        let name = "heard-\(Int(Date().timeIntervalSince1970 * 10)).wav"
        try? Wav.build(recording.since(0)).write(to: folder.appendingPathComponent(name))
    }
}

/// Plays a WAV file as the microphone, at the speed of real speech and through the same path after the tap.
@MainActor
final class FileMicrophone: Microphone {
    var events: (@MainActor (MicEvent) -> Void)?
    var permission: MicPermission = .granted
    var allows = true
    private let ear = Ear()
    private let audio: AVAudioPCMBuffer
    private var from: AVAudioFramePosition = 0
    private var given = ProcessInfo.processInfo.systemUptime
    private var timer: Timer?
    /// Silence. It keeps the app running behind another one, as the real microphone does.
    private let quiet = try? AVAudioPlayer(data: Tones.wav([Double](repeating: 0, count: 20)))
    private var awake = UIBackgroundTaskIdentifier.invalid

    init?(_ path: String) {
        let url = path.hasPrefix("/") ? URL(fileURLWithPath: path) : Bundle.main.url(forResource: path, withExtension: nil)
        guard let url, let file = try? AVAudioFile(forReading: url),
              let all = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(file.length)),
              (try? file.read(into: all)) != nil else { return nil }
        audio = all
        ear.heard = { [weak self] level in Task { @MainActor in self?.events?(.level(level)) } }
    }

    func ask() async -> Bool {
        permission = allows ? .granted : .denied
        return allows
    }

    func open() throws {
        guard ear.listen(to: audio.format) else { throw PhoneMicrophone.Unavailable() }
        try? AVAudioSession.sharedInstance().setCategory(.playback, options: .mixWithOthers)
        try? AVAudioSession.sharedInstance().setActive(true)
        quiet?.numberOfLoops = -1
        if quiet?.play() != true { print("LOCALFLOW no sound device: only a short time in the background") }
        if awake == .invalid { awake = UIApplication.shared.beginBackgroundTask { [weak self] in self?.sleep() } }
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in MainActor.assumeIsolated { self?.next() } }
    }

    /// As much as time has passed, also when the timer comes late on a busy machine; silence once the file is over.
    private func next() {
        let now = ProcessInfo.processInfo.systemUptime
        let count = AVAudioFrameCount(audio.format.sampleRate * min(5, now - given))
        given = now
        guard count > 0, let part = AVAudioPCMBuffer(pcmFormat: audio.format, frameCapacity: count), let to = part.floatChannelData, let all = audio.floatChannelData else { return }
        part.frameLength = count
        for channel in 0 ..< Int(audio.format.channelCount) {
            for i in 0 ..< Int(count) {
                let at = Int(from) + i
                to[channel][i] = at < Int(audio.frameLength) ? all[channel][at] : 0
            }
        }
        from += AVAudioFramePosition(count)
        ear.take(part)
    }

    func close() {
        timer?.invalidate()
        timer = nil
        ear.forget()
        quiet?.stop()
        sleep()
    }

    private func sleep() {
        if awake != .invalid { UIApplication.shared.endBackgroundTask(awake) }
        awake = .invalid
    }

    func record(into recording: GrowingRecording) {
        from = 0
        given = ProcessInfo.processInfo.systemUptime
        ear.target = recording
    }

    func stop() async { await ear.lastSyllable() }
    func discard() { ear.forget() }
    func check() {}
}

/// An engine that always hears the same.
final class FakeSpeech: Speech, @unchecked Sendable {
    let says: String
    init(_ says: String) { self.says = says }
    func available() -> Bool { true }
    func warm() {}
    func begin(_ recording: Recording) {}
    func drop(_ recording: Recording) {}
    func close() {}
    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation {
        try? await Task.sleep(for: .milliseconds(800))
        return Dictation(text: says, raw: says, empty: says.isEmpty, audioSeconds: Double(recording.since(0).count) / 32_000)
    }
}

/// Models in the state that a picture needs.
@MainActor
final class FakeModels: ModelStore {
    private let subject = PassthroughSubject<Void, Never>()
    private var now: ModelDownload.State
    var changes: AnyPublisher<Void, Never> { subject.eraseToAnyPublisher() }

    init(_ name: String) {
        now = switch name {
        case "loading": .loading(done: 420_000_000, total: SpeechModel.accurate.bytes, waiting: false)
        case "waiting": .loading(done: 420_000_000, total: SpeechModel.accurate.bytes, waiting: true)
        case "checking": .checking
        case "ready": .ready
        case "failed": .failed("The download was stopped. Try again.")
        default: .missing
        }
    }

    private func go(_ state: ModelDownload.State) {
        now = state
        subject.send()
    }

    func state(_ model: SpeechModel) -> ModelDownload.State { now }
    func start(_ model: SpeechModel, mobileData: Bool) -> String? {
        go(.loading(done: model.bytes / 10, total: model.bytes, waiting: false))
        return nil
    }
    func cancel(_ model: SpeechModel) { go(.missing) }
    func delete(_ model: SpeechModel) { go(.missing) }
    func onWifi() -> Bool { Demo.text("wifi") != "0" }
}

final class FakePc: PcLink {
    func health() async throws -> PcHealth {
        switch Demo.text("pc") {
        case "ready": return PcHealth(version: "0.6.3", engine: "parakeet", gpu: true, llm: "gemma3:4b", llmOk: true, ready: true)
        case "loading": return PcHealth(version: "0.6.3", engine: "parakeet", gpu: true)
        default: throw PcError(kind: .unreachable, message: "The PC is offline or asleep", causeName: "timedOut")
        }
    }
}
#endif
