import AVFAudio
import UIKit

enum MicEvent {
    /// Loudness (RMS, 0 to 1) of what was just added to the recording.
    case level(Float)
    /// A call, Siri or another app has taken the microphone, or it stopped working.
    case lost
    case back
}

enum MicPermission { case unasked, denied, granted }

/// Where the sound comes from. Open means that the microphone runs; what is not part of a recording is thrown away.
@MainActor
protocol Microphone: AnyObject {
    var events: (@MainActor (MicEvent) -> Void)? { get set }
    var permission: MicPermission { get }
    func ask() async -> Bool
    func open() throws
    func close()
    /// From now on everything heard goes into `recording`.
    func record(into recording: GrowingRecording)
    /// Ends that, once the last syllable has arrived too.
    func stop() async
    /// Ends that at once: nobody needs the audio.
    func discard()
    /// Looks after a microphone that has gone quiet. Called every second.
    func check()
}

/// The microphone of the iPhone: 16 kHz, one channel, 16 bits, while other apps' sound goes on playing.
@MainActor
final class PhoneMicrophone: Microphone {
    struct Unavailable: Error {}

    var events: (@MainActor (MicEvent) -> Void)?
    private var engine = AVAudioEngine()
    private let ear = Ear()
    private var isOpen = false, away = false
    private var seen: [NSObjectProtocol] = []

    init() {
        ear.heard = { [weak self] level in Task { @MainActor in self?.events?(.level(level)) } }
        watch(AVAudioSession.interruptionNotification) { mic, note in
            let kind = (note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt).flatMap(AVAudioSession.InterruptionType.init)
            if kind == .began { mic.lose() } else if kind == .ended { mic.comeBack() }
        }
        // Headphones plugged in or out: the engine has stopped, and the format may be another one.
        watch(.AVAudioEngineConfigurationChange) { mic, note in
            if note.object as AnyObject? === mic.engine, !mic.engine.isRunning { mic.startAgain() }
        }
        watch(AVAudioSession.mediaServicesWereResetNotification) { mic, _ in mic.startAgain() }
    }

    deinit { seen.forEach(NotificationCenter.default.removeObserver) }

    private func watch(_ name: Notification.Name, _ then: @escaping @MainActor (PhoneMicrophone, Notification) -> Void) {
        seen.append(NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] note in
            MainActor.assumeIsolated { if let self { then(self, note) } }
        })
    }

    var permission: MicPermission {
        switch AVAudioApplication.shared.recordPermission {
        case .granted: .granted
        case .denied: .denied
        default: .unasked
        }
    }

    func ask() async -> Bool { await AVAudioApplication.requestRecordPermission() }

    func open() throws {
        do {
            try start()
            isOpen = true
            away = false
        } catch {
            shut()
            throw error
        }
    }

    private func start() throws {
        let session = AVAudioSession.sharedInstance()
        // Music goes on, through the loudspeaker or the headphones and in full quality, because the iPhone's own
        // microphone is used and not the headphones'.
        try session.setCategory(.playAndRecord, mode: .default, options: [.mixWithOthers, .allowBluetoothA2DP, .defaultToSpeaker])
        try? session.setAllowHapticsAndSystemSoundsDuringRecording(true)          // or the keyboard could not vibrate
        try? session.setPrefersNoInterruptionsFromSystemAlerts(true)              // a call interrupts when it is answered
        try? session.setPreferredIOBufferDuration(0.02)
        try session.setActive(true)

        // A new engine each time: an old one may go on believing in the format of headphones that are gone.
        engine.stop()
        engine = AVAudioEngine()
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0, ear.listen(to: format) else { throw Unavailable() }
        input.installTap(onBus: 0, bufferSize: AVAudioFrameCount(format.sampleRate / 50), format: format, block: ear.tap())
        engine.prepare()
        try engine.start()
    }

    private func shut() {
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    func close() {
        guard isOpen else { return }
        isOpen = false
        away = false
        ear.forget()
        shut()
    }

    func record(into recording: GrowingRecording) { ear.target = recording }
    func stop() async { await ear.lastSyllable() }
    func discard() { ear.forget() }

    private func startAgain() {
        guard isOpen, !away else { return }
        do { try start() } catch { lose() }
    }

    private func lose() {
        guard isOpen, !away else { return }
        away = true
        events?(.lost)
    }

    private func comeBack() {
        guard isOpen, away, (try? start()) != nil else { return }                 // otherwise the next tap opens the app
        away = false
        events?(.back)
    }

    func check() {
        guard isOpen, !away else { return }
        if !engine.isRunning || ear.quietFor > 3 { startAgain() }
    }
}

/// The part that lives on the audio thread: turns what the microphone gives into 16 kHz and adds it to the recording,
/// or drops it when there is none.
final class Ear: @unchecked Sendable {
    private let lock = NSLock()
    private var converter: AVAudioConverter?
    private var recording: GrowingRecording?
    private var ending: CheckedContinuation<Void, Never>?
    private var heardAt = Date()
    var heard: (@Sendable (Float) -> Void)?

    static let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: Double(GrowingRecording.rate), channels: 1, interleaved: true)!

    var target: GrowingRecording? {
        get { lock.withLock { recording } }
        set { lock.withLock { recording = newValue } }
    }

    var quietFor: TimeInterval { lock.withLock { Date().timeIntervalSince(heardAt) } }

    func listen(to format: AVAudioFormat) -> Bool {
        lock.withLock {
            converter = AVAudioConverter(from: format, to: Self.format)
            heardAt = Date()
            return converter != nil
        }
    }

    func tap() -> AVAudioNodeTapBlock { { [self] buffer, _ in take(buffer) } }

    func take(_ buffer: AVAudioPCMBuffer) {
        let (recording, converter) = lock.withLock {
            heardAt = Date()
            return (self.recording, self.converter)
        }
        guard let recording, let converter else { return }                        // not part of a dictation: gone
        let room = AVAudioFrameCount(Double(buffer.frameLength) * Self.format.sampleRate / buffer.format.sampleRate) + 32
        guard let out = AVAudioPCMBuffer(pcmFormat: Self.format, frameCapacity: room) else { return }
        var given = false
        converter.convert(to: out, error: nil) { _, status in
            status.pointee = given ? .noDataNow : .haveData
            defer { given = true }
            return given ? nil : buffer
        }
        if let samples = out.int16ChannelData?[0], out.frameLength > 0 {
            let heardNow = UnsafeBufferPointer(start: samples, count: Int(out.frameLength))
            recording.add(heardNow)
            heard?(Self.loudest(heardNow))
        }
        end()
    }

    /// The loudest 20 ms, so that the bars of the dot follow the voice as on Android.
    static func loudest(_ samples: UnsafeBufferPointer<Int16>) -> Float {
        var most = 0.0
        for from in stride(from: 0, to: samples.count, by: 320) {
            let part = samples[from ..< min(from + 320, samples.count)]
            most = max(most, part.reduce(0.0) { $0 + Double($1) * Double($1) } / Double(part.count))
        }
        return Float(most.squareRoot() / 32768)
    }

    /// Waits for the sound that is still under way, but never long.
    func lastSyllable() async {
        guard target != nil else { return }
        let late = Task { [self] in
            do { try await Task.sleep(for: .milliseconds(250)) } catch { return }
            end()
        }
        await withCheckedContinuation { (waiting: CheckedContinuation<Void, Never>) in
            let before = lock.withLock { () -> CheckedContinuation<Void, Never>? in
                defer { ending = waiting }
                return ending
            }
            before?.resume()
        }
        late.cancel()
    }

    private func end() {
        let waiting = lock.withLock { () -> CheckedContinuation<Void, Never>? in
            guard let waiting = ending else { return nil }
            ending = nil
            recording = nil
            return waiting
        }
        waiting?.resume()
    }

    func forget() {
        end()
        target = nil
    }
}
