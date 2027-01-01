import AVFAudio
import SwiftUI
import XCTest
@testable import LocalFlow

final class AppSettingsTests: XCTestCase {
    private func settings() -> AppSettings {
        let store = UserDefaults(suiteName: "settings-test")!
        store.removePersistentDomain(forName: "settings-test")
        return AppSettings(store: store, keychain: Keychain(service: "settings-test"))
    }

    func testTheDefaultsAreAndroids() {
        let settings = settings()
        XCTAssertEqual(settings.place, .phone)
        XCTAssertEqual(settings.speechModel, .accurate)
        XCTAssertTrue(settings.pressEnter)
        XCTAssertTrue(settings.haptics)
        XCTAssertFalse(settings.sounds)
        XCTAssertEqual(settings.idle, .fifteenMinutes)
        XCTAssertFalse(settings.hasPc)
    }

    func testWhatIsSetStays() {
        let settings = settings()
        settings.place = .either
        settings.idle = .never
        settings.serverUrl = " pc.tail.ts.net/ "
        settings.token = " secret\n"
        let again = AppSettings(store: UserDefaults(suiteName: "settings-test")!, keychain: Keychain(service: "settings-test"))
        XCTAssertEqual(again.place, .either)
        XCTAssertEqual(again.idle, .never)
        XCTAssertNil(again.idle.seconds)
        XCTAssertEqual(again.serverUrl, "http://pc.tail.ts.net")
        XCTAssertEqual(again.token, "secret")
        XCTAssertTrue(again.hasPc)
        XCTAssertFalse(UserDefaults(suiteName: "settings-test")!.dictionaryRepresentation().values.contains { "\($0)" == "secret" })
        again.token = ""
        XCTAssertEqual(Keychain(service: "settings-test").read(), "")
    }

    func testSetupLines() {
        XCTAssertEqual(AppSettings.parseSetupLine("http://pc.tail.ts.net|abc")?.url, "http://pc.tail.ts.net")
        XCTAssertEqual(AppSettings.parseSetupLine("Setup:\r\n pc.tail.ts.net/ | abc \r\n")?.url, "http://pc.tail.ts.net")
        XCTAssertEqual(AppSettings.parseSetupLine("https://pc|abc")?.token, "abc")
        for bad in [nil, "", "hello", "|abc", "http://pc|", "http://pc|a|b", "one|two"] { XCTAssertNil(AppSettings.parseSetupLine(bad)) }
    }
}

final class AppSetupStatusTests: XCTestCase {
    private var well: PcHealth {
        var h = PcHealth()
        (h.ok, h.version, h.engine, h.gpu, h.llm, h.llmOk, h.ready) = (true, "0.5.1", "parakeet", true, "gemma3:4b", true, true)
        return h
    }

    private func pc(_ pc: SetupStatus.Pc, connected: Bool = true, missing: [SetupStatus.Need] = [], listening: Bool = true) -> SetupStatus.Headline {
        SetupStatus.of(connected: connected, missing: missing, listening: listening, pc: pc, place: .pc, model: .missing)
    }

    private func phone(_ model: ModelDownload.State, missing: [SetupStatus.Need] = [], listening: Bool = true) -> SetupStatus.Headline {
        SetupStatus.of(connected: false, missing: missing, listening: listening, pc: .unknown, place: .phone, model: model)
    }

    func testSaysTheFirstThingThatIsInTheWay() {
        XCTAssertEqual(pc(.unknown, connected: false, missing: [.microphone]).title, "Connect your PC")
        XCTAssertEqual(pc(.failed("x"), missing: [.microphone]).title, "One step to go")
        XCTAssertEqual(pc(.answered(well), missing: [.microphone, .keyboard]).title, "2 steps to go")
        XCTAssertEqual(pc(.failed("x")).title, "Not connected")
        XCTAssertEqual(pc(.answered(well), listening: false).title, "The microphone is off")
        XCTAssertEqual(pc(.answered(well)).title, "Ready")
    }

    func testAPcThatWillNotBecomeReadyByItselfSaysWhy() {
        var broken = well
        broken.ready = false
        XCTAssertEqual(pc(.answered(broken)).mark, .loading)
        broken.error = "The disk is full"
        XCTAssertEqual(pc(.answered(broken)).mark, .error)
        XCTAssertTrue(SetupStatus.describe(broken, hasToken: true).hasSuffix("\nThe disk is full"))
    }

    func testDescribesThePcInOneLine() {
        XCTAssertEqual(SetupStatus.describe(well, hasToken: true), "Connected: LocalFlow 0.5.1 · parakeet on GPU · gemma3:4b · ready")
        XCTAssertTrue(SetupStatus.describe(well, hasToken: false).contains("401"))
    }

    func testOnThePhoneAloneItIsAboutTheModelAndNeverAboutAPc() {
        XCTAssertEqual(phone(.missing, missing: [.microphone]).title, "Download the speech model")
        XCTAssertTrue(phone(.loading(done: 250, total: 1000, waiting: false)).detail.hasPrefix("25 %"))
        XCTAssertEqual(phone(.loading(done: 250, total: 1000, waiting: true)).title, "Waiting for Wi-Fi")
        XCTAssertEqual(phone(.failed("No room")).mark, .error)
        XCTAssertEqual(phone(.ready, missing: [.fullAccess]).detail, "Still needed: Full Access")
        XCTAssertEqual(phone(.ready).title, "Ready")
    }

    func testWithBothAPcThatIsAwayIsNoProblem() {
        func both(_ model: ModelDownload.State) -> String {
            SetupStatus.of(connected: true, missing: [], listening: true, pc: .failed("x"), place: .either, model: model).title
        }
        XCTAssertEqual(both(.ready), "Ready")
        XCTAssertEqual(both(.missing), "Not connected")
    }
}

final class AppMicrophoneTests: XCTestCase {
    /// What an iPhone gives (48 kHz, and two channels from some headsets) becomes 16 kHz of the right length and loudness.
    func testTheEarTurnsWhatItHearsInto16kHz() async throws {
        for (rate, channels) in [(48_000.0, 1), (44_100.0, 1), (24_000.0, 1), (48_000.0, 2)] {
            let format = AVAudioFormat(standardFormatWithSampleRate: rate, channels: AVAudioChannelCount(channels))!
            let ear = Ear(), recording = GrowingRecording()
            let levels = Levels()
            ear.heard = { levels.add($0) }
            XCTAssertTrue(ear.listen(to: format))
            func hear(_ from: Int) {
                let count = Int(rate / 10)
                let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count))!
                buffer.frameLength = AVAudioFrameCount(count)
                for c in 0 ..< channels {
                    for i in 0 ..< count { buffer.floatChannelData![c][i] = 0.5 * Float(sin(2 * .pi * 440 * Double(from * count + i) / rate)) }
                }
                ear.take(buffer)
            }
            hear(0)
            XCTAssertEqual(recording.seconds, 0, "nobody is dictating")
            ear.target = recording
            for i in 1 ... 20 { hear(i) }
            let last = Task { await ear.lastSyllable() }
            try await Task.sleep(for: .milliseconds(50))
            hear(21)
            await last.value
            hear(22)
            XCTAssertEqual(recording.seconds, 2.1, accuracy: 0.02, "\(rate) Hz, \(channels) channels")
            XCTAssertEqual(levels.most, 0.354, accuracy: 0.03)
        }
    }

    /// The pieces come in every size on a busy phone. A sample that is lost or doubled between two of them would shift
    /// the tone, and then no single sine fits all of it any more.
    func testNothingIsLostWhereThePiecesMeet() {
        for rate in [16_000.0, 22_050, 24_000, 44_100, 48_000] {
            let format = AVAudioFormat(standardFormatWithSampleRate: rate, channels: 1)!
            let ear = Ear(), recording = GrowingRecording()
            XCTAssertTrue(ear.listen(to: format))
            ear.target = recording
            var at = 0
            for part in 0 ..< 60 {
                let count = [4800, 480, 1023, 9600, 4410, 37, 20_000][part % 7]
                let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count))!
                buffer.frameLength = AVAudioFrameCount(count)
                for i in 0 ..< count { buffer.floatChannelData![0][i] = 0.5 * Float(sin(2 * .pi * 440 * Double(at + i) / rate)) }
                at += count
                ear.take(buffer)
            }
            let heard = recording.since(0).withUnsafeBytes { Array($0.bindMemory(to: Int16.self)).map { Double($0) / 32768 } }
            XCTAssertEqual(Double(heard.count) / 16_000, Double(at) / rate, accuracy: 0.01, "\(rate) Hz")
            let range = 400 ..< heard.count - 400
            var a = 0.0, b = 0.0, all = 0.0
            for i in range {
                let angle = 2 * Double.pi * 440 * Double(i) / 16_000
                a += heard[i] * sin(angle)
                b += heard[i] * cos(angle)
                all += heard[i] * heard[i]
            }
            let fits = 2 * (a * a + b * b) / Double(range.count) / all
            XCTAssertGreaterThan(fits, 0.999, "\(rate) Hz")
        }
    }

    func testTheLastSyllableIsNotWaitedForForEver() async {
        let ear = Ear()
        ear.target = GrowingRecording()
        let before = Date()
        await ear.lastSyllable()
        XCTAssertLessThan(Date().timeIntervalSince(before), 1.5)
        XCTAssertNil(ear.target)
    }

    func testARecordingThatIsClosedStaysAsItIs() {
        let recording = GrowingRecording()
        [Int16](1 ... 100).withUnsafeBufferPointer { recording.add($0) }
        recording.close()
        [Int16](1 ... 100).withUnsafeBufferPointer { recording.add($0) }
        XCTAssertEqual(recording.since(0).count, 200)
        XCTAssertEqual(Array(recording.since(98)), [99, 0, 100, 0])
        XCTAssertEqual(recording.since(100), Data())
    }

    private final class Levels: @unchecked Sendable {
        private(set) var most: Float = 0
        func add(_ level: Float) { most = max(most, level) }
    }
}

@MainActor
final class AppIntentTests: XCTestCase {
    func testTheButtonsOutsideTheAppReachIt() async throws {
        let before = (Switchboard.on, Switchboard.off)
        defer { (Switchboard.on, Switchboard.off) = before }
        var calls: [String] = [], problem: String?
        Switchboard.on = { calls.append("on"); return problem }
        Switchboard.off = { calls.append("off") }
        _ = try await StartListening().perform()
        _ = try await StopListening().perform()
        let control = SetListening()
        control.value = true
        _ = try await control.perform()
        control.value = false
        _ = try await control.perform()
        XCTAssertEqual(calls, ["on", "off", "on", "off"])
        problem = "Open LocalFlow and allow the microphone first"
        do {
            _ = try await StartListening().perform()
            XCTFail("it has to say why it cannot")
        } catch { XCTAssertEqual((error as? CannotListen)?.why, problem) }
    }
}

@MainActor
final class AppPictureTests: XCTestCase {
    func testTheKeyboardInsideTheAppIsFound() {
        XCTAssertEqual(AppModel.keyboardId, "tech.datafying.localflow.keyboard")
    }

    func testTheLiveActivityInEveryState() {
        let until = Date(timeIntervalSince1970: 1_800_000_000)
        for scheme in [ColorScheme.light, .dark] {
            let page = VStack(spacing: 8) {
                ForEach(DotState.allCases, id: \.self) {
                    ListeningBanner(state: $0, until: $0 == .error ? nil : until).background(Look.card, in: .rect(cornerRadius: 24))
                }
                ListeningBanner(state: .ready, until: until, gone: true).background(Look.card, in: .rect(cornerRadius: 24))
            }
            .padding(16).frame(width: 393).background(Color.gray).environment(\.colorScheme, scheme)
            let picture = ImageRenderer(content: page)
            picture.scale = 2
            guard let image = picture.uiImage else { return XCTFail("no picture") }
            let shot = XCTAttachment(image: image)
            shot.name = "app-live-activity-\(scheme == .dark ? "dark" : "light")"
            shot.lifetime = .keepAlways
            add(shot)
        }
    }
}
