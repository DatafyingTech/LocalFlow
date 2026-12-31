import Foundation
import os
import UIKit

/// Dictation without a PC: the speech model and the PC's Python files in this process. The same as PhoneEngine.kt.
final class PhoneEngine: Speech, @unchecked Sendable {
    /// Loading takes seconds at most, so the memory is not kept for the rest of the day.
    static var restSeconds = 10 * 60.0

    private static let log = Logger(subsystem: "tech.datafying.localflow", category: "speech")
    /// Everything below happens on this thread, one thing after the other; there is one Python and one model.
    private static let worker = Worker("localflow-speech")
    private static var loaded: Recognizer?
    private static var listening: (to: Recording, number: Int64)?
    private static var numbers: Int64 = 0

    private let settings: SpeechSettings
    private var rest: DispatchWorkItem?                      // on the main thread
    private var closed = false                               // on the worker
    private var warning: NSObjectProtocol?

    init(settings: SpeechSettings) {
        self.settings = settings
        warning = NotificationCenter.default.addObserver(forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: nil) { [weak self] _ in
            Self.log.notice("iOS is short of memory")
            self?.later { $0.leaveIfIdle() }
        }
    }

    deinit { if let warning { NotificationCenter.default.removeObserver(warning) } }

    func available() -> Bool { settings.speechModel.installed }

    func warm() {
        guard available() else { return }
        later { engine in engine.quietly { try engine.load() } }
    }

    func begin(_ recording: Recording) {
        guard available() else { return }
        later { engine in engine.quietly { _ = try engine.listen(recording) } }
    }

    func drop(_ recording: Recording) {
        later { if Self.listening?.to === recording { $0.forget() } }
    }

    func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation {
        guard available() else { throw SpeechError.modelMissing }
        return try await withCheckedThrowingContinuation { done in
            Self.worker.run { done.resume(with: Result { try self.write(recording, lineBreaks) }) }
        }
    }

    /// What is being written down is finished first.
    func close() {
        later { engine in
            engine.closed = true
            engine.leave()
        }
    }

    /// For tests.
    static func whenIdle() async -> Bool {
        await withCheckedContinuation { done in worker.run { done.resume(returning: loaded != nil) } }
    }

    // MARK: - on the worker

    private func later(_ job: @escaping (PhoneEngine) -> Void) {
        Self.worker.run { if !self.closed { job(self) } }
    }

    private func quietly(_ job: () throws -> Void) {
        do { try job() } catch { Self.log.error("speech model: \(String(describing: error))") }   // the dictation itself reports it
    }

    private struct Answer: Decodable {
        var text: String, raw: String, press_enter: Bool, empty: Bool, why: String
        var audio_s: Double, total_ms: Double, lost_s: Double, runs: Int
    }

    private func write(_ recording: Recording, _ lineBreaks: Bool) throws -> Dictation {
        defer { if closed { leave() } else { restLater() } }
        do {
            let number = try listen(recording)
            defer { forget(cancel: false) }
            let a = try JSONDecoder().decode(Answer.self, from: Data(try Rules.call("finish", [number, "", lineBreaks]).utf8))
            Self.log.info("\(a.audio_s, format: .fixed(precision: 1)) s of speech: \(a.total_ms, format: .fixed(precision: 0)) ms, \(a.runs) runs while speaking, \(a.why.isEmpty ? "text" : a.why)")
            if a.why == "not understood" { throw SpeechError.notUnderstood }
            return Dictation(text: a.text, raw: a.raw, pressEnter: a.press_enter, empty: a.empty, incomplete: a.lost_s > 0,
                             audioSeconds: a.audio_s, totalMs: a.total_ms)
        } catch SpeechError.notUnderstood {
            throw SpeechError.notUnderstood
        } catch SpeechError.modelMissing {
            throw SpeechError.modelMissing
        } catch {                                            // no memory, or a fault in the rules
            Self.log.error("dictation on the phone failed: \(String(describing: error))")
            leave()
            throw SpeechError.noAnswer("The speech model on this phone did not work")
        }
    }

    /// Listens to the recording from its beginning, however late this is called.
    private func listen(_ recording: Recording) throws -> Int64 {
        if let l = Self.listening {
            if l.to === recording { return l.number }
            forget()
        }
        try load()
        Self.numbers += 1
        let number = Self.numbers
        Rules.know(recording, as: number)
        Self.listening = (recording, number)
        do { try Rules.call("begin", [number]) } catch {
            forget(cancel: false)
            throw error
        }
        return number
    }

    private func forget(cancel: Bool = true) {
        guard let l = Self.listening else { return }
        Self.listening = nil
        if cancel { quietly { try Rules.call("cancel", [l.number]) } }
        Rules.know(nil, as: l.number)
    }

    private func load() throws {
        let model = settings.speechModel
        restLater()
        if Self.loaded?.model == model { return }
        leave()
        let start = Date()
        let fresh = try Recognizer(model, detector: Rules.folder.appendingPathComponent("silero_vad.int8.onnx"))
        do {
            Rules.use(fresh)
            try Rules.call("setup", [String(contentsOf: Rules.folder.appendingPathComponent("cleanup.json"), encoding: .utf8)])
            // The first run reads the weights from the storage. (For digital silence some models make up a sentence.)
            let noise = (0..<Wav.rate).map { _ in Float.random(in: -0.017...0.017) }
            guard fresh.transcribe(noise, noise.count) != nil else { throw SpeechError.failed("the speech model did not work") }
        } catch {
            Rules.use(nil)
            throw error
        }
        Self.loaded = fresh
        Self.log.info("\(model.rawValue) ready in \(Int(Date().timeIntervalSince(start) * 1000)) ms")
    }

    private func leaveIfIdle() {
        if Self.listening == nil { leave() } else { restLater() }
    }

    private func leave() {
        forget()
        Rules.use(nil)
        Self.loaded?.close()
        Self.loaded = nil
    }

    private func restLater() {
        let job = DispatchWorkItem { [weak self] in self?.later { $0.leaveIfIdle() } }
        DispatchQueue.main.async { [self] in
            rest?.cancel()
            rest = job
            DispatchQueue.main.asyncAfter(deadline: .now() + Self.restSeconds, execute: job)
        }
    }
}
