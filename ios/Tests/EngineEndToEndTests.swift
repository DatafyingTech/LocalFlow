import XCTest
@testable import LocalFlow

/// The real models and the real rules, from the download to the text. Only where the folders for them are given
/// (see ios.yml): LOCALFLOW_MODELS for the models, LOCALFLOW_CLIPS with speech, LOCALFLOW_RESULTS for what came out.
/// The times and the memory are those of the Mac that plays iPhone, not of an iPhone.
final class EngineEndToEndTests: XCTestCase {
    private let env = ProcessInfo.processInfo.environment
    private let settings = FixedSettings()

    override func setUp() async throws {
        try XCTSkipIf(env["LOCALFLOW_MODELS"] == nil || env["LOCALFLOW_CLIPS"] == nil, "no folders for models and clips")
        executionTimeAllowance = 1200
    }

    private func samples(_ name: String) throws -> Data {
        let file = try Data(contentsOf: URL(fileURLWithPath: env["LOCALFLOW_CLIPS"]!).appendingPathComponent(name + ".wav"))
        let data = try XCTUnwrap(file.range(of: Data("data".utf8)))
        return file.suffix(from: data.upperBound + 4)
    }

    /// Now, and the most so far, in MB.
    private var memory: (now: Int, most: Int) {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        _ = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
        }
        return (Int(info.phys_footprint >> 20), Int(info.ledger_phys_footprint_peak >> 20))
    }

    private func say(_ s: String) { print("LOCALFLOW " + s) }

    /// Through the app's own download, unless the Mac still has the model from an earlier run.
    private func fetch(_ model: SpeechModel) async throws {
        if model.installed { return say("\(model.folder): kept from an earlier run") }
        let start = Date()
        let problem = await MainActor.run { ModelDownload.shared.start(model, mobileData: false) }
        XCTAssertNil(problem)
        var told = ""
        while true {
            let state = await MainActor.run { ModelDownload.shared.state(model) }
            if "\(state)" != told, Int(Date().timeIntervalSince(start)) % 10 == 0 { say("\(model.folder): \(state)") }
            told = "\(state)"
            switch state {
            case .ready: return say("\(model.folder): downloaded in \(Int(Date().timeIntervalSince(start))) s")
            case .failed(let why): throw XCTSkip("download: \(why)")
            default: try await Task.sleep(for: .seconds(1))
            }
            if Date().timeIntervalSince(start) > 900 { return XCTFail("\(model.folder): still \(state)") }
        }
    }

    private func dictate(_ model: SpeechModel) async throws {
        try await fetch(model)
        settings.speechModel = model
        let engine = PhoneEngine(settings: settings)
        engine.close()                                       // whatever an earlier test has loaded
        _ = await PhoneEngine.whenIdle()
        let before = memory.now, start = Date()
        let speech = PhoneEngine(settings: settings)
        speech.warm()
        let loaded = await PhoneEngine.whenIdle()
        XCTAssertTrue(loaded)
        say(String(format: "%@: ready after %.2f s; memory %d MB before, %d MB now", model.folder, Date().timeIntervalSince(start), before, memory.now))

        var results: [[String: Any]] = []
        for clip in ["sample", "correction", "shopping", "enter", "short", "long"] {
            let pcm = try samples(clip)
            // Spoken in real time, as far as the engine can tell, with a moment of quiet at the end.
            let recording = TestRecording()
            speech.begin(recording)
            for at in stride(from: 0, to: pcm.count, by: 6_400) {
                recording.add(pcm.dropFirst(at).prefix(6_400))
                try await Task.sleep(for: .milliseconds(200))
            }
            recording.add(Data(count: 8_000))
            let end = Date()
            let d = try await speech.dictate(recording, lineBreaks: true)
            let wait = Date().timeIntervalSince(end)
            // And once more without a head start: what a retry does.
            let again = Date()
            let second = try await speech.dictate(recording, lineBreaks: true)
            say(String(format: "%@: %@, %.1f s of speech: %.2f s after the end, %.2f s without a head start: %@", model.folder, clip, recording.seconds, wait,
                       Date().timeIntervalSince(again), d.text.replacingOccurrences(of: "\n", with: "\\n")))
            if d.text != second.text { say("\(model.folder): \(clip), the second time: \(second.text)") }
            XCTAssertFalse(d.empty)
            XCTAssertFalse(d.incomplete)
            results.append(["clip": clip, "raw": d.raw, "text": d.text, "pressEnter": d.pressEnter, "seconds": recording.seconds, "wait": wait])
            check(clip, d)
        }
        say("\(model.folder): memory \(memory.now) MB, at most \(memory.most) MB")

        // Nothing was said.
        let silence = try await speech.dictate(TestRecording(Data(count: 64_000)), lineBreaks: true)
        XCTAssertTrue(silence.empty)
        XCTAssertEqual(silence.text, "")

        if let folder = env["LOCALFLOW_RESULTS"] {
            try JSONSerialization.data(withJSONObject: results, options: .prettyPrinted)
                .write(to: URL(fileURLWithPath: folder).appendingPathComponent("speech-\(model.folder).json"))
        }

        // The memory is given back after a while, and when iOS asks for it.
        PhoneEngine.restSeconds = 1
        defer { PhoneEngine.restSeconds = 600 }
        speech.warm()
        try await Task.sleep(for: .seconds(4))
        var there = await PhoneEngine.whenIdle()
        XCTAssertFalse(there, "still loaded after its rest")
        say("\(model.folder): memory \(memory.now) MB after its rest")
        PhoneEngine.restSeconds = 600
        speech.warm()
        there = await PhoneEngine.whenIdle()
        XCTAssertTrue(there)
        await MainActor.run { NotificationCenter.default.post(name: UIApplication.didReceiveMemoryWarningNotification, object: nil) }
        there = await PhoneEngine.whenIdle()
        XCTAssertFalse(there, "still loaded although iOS is short of memory")
        speech.close()
    }

    private func check(_ clip: String, _ d: Dictation) {
        let text = d.text.lowercased()
        switch clip {
        case "sample": XCTAssertTrue(text.contains("this is the final test") && !text.contains("scratch"), d.text)
        case "correction": XCTAssertTrue(text.contains("wednesday") && !text.contains("tuesday") && text.contains("5:30"), d.text)
        case "shopping": XCTAssertTrue(text.contains("milk") && text.contains("apples"), d.text)
        case "enter": XCTAssertTrue(d.pressEnter && !text.contains("press enter") && text.contains("invoice"), d.text)
        case "short": XCTAssertTrue(text.contains("thank you"), d.text)
        default: XCTAssertTrue(text.contains("weather") && text.contains("bridges") && text.contains("until dinner"), d.text)
        }
    }

    func testFastModel() async throws { try await dictate(.fast) }
    func testAccurateModel() async throws { try await dictate(.accurate) }

    /// A download in the background from the real release, in pieces.
    func testRealDownload() async throws {
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: home) }
        let small = SpeechModel.fast.files.filter { $0.size < 10_000_000 }
        let d = await MainActor.run {
            ModelDownload(home: home, prefs: UserDefaults(suiteName: UUID().uuidString)!, piece: 3_000_000,
                          configuration: .background(withIdentifier: UUID().uuidString)) { _ in small }
        }
        let start = Date()
        let problem = await MainActor.run { d.start(.fast, mobileData: false) }
        XCTAssertNil(problem)
        var state = ModelDownload.State.missing
        repeat {
            try await Task.sleep(for: .milliseconds(200))
            state = await MainActor.run { d.state(.fast) }
            if case .failed = state { break }
        } while state != .ready && Date().timeIntervalSince(start) < 240
        XCTAssertEqual(state, .ready)
        say(String(format: "9 MB in the background in %.1f s", Date().timeIntervalSince(start)))
    }

    /// Damaged or missing files are an error, not the end of the app.
    func testDamagedFiles() async throws {
        try await fetch(.fast)
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer {
            try? FileManager.default.removeItem(at: dir)
            UserDefaults.standard.removeObject(forKey: "download_problem_parakeet-v2")
        }
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let detector = Rules.folder.appendingPathComponent("silero_vad.int8.onnx")
        for part in SpeechModel.fast.files where part.name != "encoder.int8.weights" {
            try FileManager.default.copyItem(at: SpeechModel.fast.dir.appendingPathComponent(part.name), to: dir.appendingPathComponent(part.name))
        }
        XCTAssertThrowsError(try Recognizer(.fast, detector: detector, from: dir), "the weights are missing")
        let tokens = dir.appendingPathComponent("tokens.txt")
        try Data(count: 9_384).write(to: tokens)
        XCTAssertThrowsError(try Recognizer(.fast, detector: detector, from: dir)) { XCTAssertEqual($0 as? SpeechError, .modelMissing) }
        XCTAssertFalse(FileManager.default.fileExists(atPath: tokens.path))
    }

    /// A recording that is thrown away, and the next one at once.
    func testDropAndGoOn() async throws {
        try await fetch(.fast)
        settings.speechModel = .fast
        let speech = PhoneEngine(settings: settings)
        let pcm = try samples("long")
        for _ in 0..<3 {
            let unwanted = TestRecording(pcm)
            speech.begin(unwanted)
            try await Task.sleep(for: .milliseconds(100))
            speech.drop(unwanted)
        }
        let wanted = TestRecording(try samples("short"))
        speech.begin(wanted)
        let d = try await speech.dictate(wanted, lineBreaks: false)
        check("short", d)
        speech.close()
        let there = await PhoneEngine.whenIdle()
        XCTAssertFalse(there)
    }

    func testWhereWordsBegin() {
        XCTAssertEqual(Recognizer.starts([" He", "llo", " you", "\u{2581}there"], [0.1, 0.2, 0.5, 0.9]), [0.1, 0.5, 0.9])
        XCTAssertNil(Recognizer.starts([], []))
        XCTAssertNil(Recognizer.starts(["a"], []))
    }
}
