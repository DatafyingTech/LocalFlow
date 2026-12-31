import Foundation
import os

/// The PC, this phone, or the PC with this phone as its stand-in, as the settings say. The same rules as in OverlayService.kt.
final class SpeechChooser: Speech, @unchecked Sendable {
    /// What a resting dot should show. Asked again by itself while the PC is loading or paused.
    var onPc: (@Sendable (PcState) -> Void)?

    static let warmSeconds = 60.0, recordingSeconds = 30.0, loadingSeconds = 3.0, pausedSeconds = 15.0
    /// So long an answer of the PC is believed.
    static let readySeconds = 90.0
    /// With the phone as a stand-in nobody waits long for a PC that has gone to sleep.
    static let patienceSeconds = 5.0

    private static let log = Logger(subsystem: "tech.datafying.localflow", category: "speech")
    private let settings: SpeechSettings
    private let phone: Speech
    private let pc: PcSpeech
    private let lock = NSLock()
    private var readyAt = Date.distantPast
    private var askedAt = Date.distantPast
    private var recording: Recording?
    private var again: Task<Void, Never>?

    init(settings: SpeechSettings, phone: Speech? = nil, pc: PcSpeech? = nil) {
        self.settings = settings
        self.phone = phone ?? PhoneEngine(settings: settings)
        self.pc = pc ?? PcSpeech(settings: settings)
    }

    var phoneReady: Bool { phone.available() }
    var hasPc: Bool { settings.hasPc }

    func available() -> Bool { settings.place != .phone && hasPc || settings.place != .pc && phoneReady }

    func warm() {
        if settings.place != .pc { phone.warm() }
        if settings.place == .phone { onPc?(.ready) }
        let due: Bool = lock.withLock {
            guard Date().timeIntervalSince(askedAt) >= Self.warmSeconds else { return false }
            askedAt = Date()
            return true
        }
        if due { askPc() }
    }

    func begin(_ recording: Recording) {
        lock.withLock { self.recording = recording }
        if settings.place != .pc { phone.begin(recording) }
        askPc()
    }

    func drop(_ recording: Recording) {
        lock.withLock { if self.recording === recording { self.recording = nil } }
        phone.drop(recording)
    }

    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation {
        lock.withLock { if self.recording === recording { self.recording = nil } }
        let place = settings.place
        let standIn = place == .either && phoneReady
        let ready = lock.withLock { Date().timeIntervalSince(readyAt) < Self.readySeconds }
        guard place == .pc || place == .either && hasPc && (ready || !standIn) else {
            return try await phone.dictate(recording, lineBreaks: lineBreaks)
        }
        do {
            let seconds = Double(recording.since(0).count) / 2 / Double(Wav.rate)
            let done = try await pc.dictate(recording, lineBreaks: lineBreaks, within: standIn ? Self.patienceSeconds + 0.3 * seconds : nil)
            phone.drop(recording)
            onPc?(.ready)                                   // whatever the PC said before, it works now
            return done
        } catch let e as SpeechError where standIn {
            Self.log.notice("the PC did not do it (\(e.message)), so the phone does")
            lock.withLock { readyAt = .distantPast }
            return try await phone.dictate(recording, lineBreaks: lineBreaks)
        }
    }

    func close() {
        lock.withLock {
            again?.cancel()
            recording = nil
        }
        phone.close()
    }

    /// Asks the PC to get ready, and again while somebody speaks or as long as it is not.
    private func askPc() {
        guard settings.place != .phone, hasPc else { return }
        lock.withLock {
            again?.cancel()
            again = Task { [weak self] in
                while let self, !Task.isCancelled, settings.place != .phone {
                    let answer = await pc.client.warm()
                    if Task.isCancelled { return }
                    lock.withLock { self.readyAt = answer == .ready ? Date() : .distantPast }
                    // When the phone steps in there is nothing to wait for.
                    let shown: PcState? = settings.place == .either ? .ready : answer
                    if let shown { onPc?(shown) }
                    let speaking = lock.withLock { self.recording != nil }
                    let pause: Double
                    if speaking { pause = Self.recordingSeconds } else if shown == .loading { pause = Self.loadingSeconds }
                    else if shown == .paused { pause = Self.pausedSeconds } else { return }
                    try? await Task.sleep(for: .seconds(pause))
                }
            }
        }
    }
}
