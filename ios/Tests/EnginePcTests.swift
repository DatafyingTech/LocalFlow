import XCTest
@testable import LocalFlow

/// What goes over the wire, as docs/API.md has it, and who does the work. As ApiClientTest.kt and NetworkErrorTest.kt.
final class EnginePcTests: XCTestCase {
    private let settings = FixedSettings()
    private let good = #"{"text":"Hello.","raw":"hello","level":"medium","llm_used":true,"press_enter":true,"empty":false,"audio_s":2.0,"timings":{"total_ms":208}}"#
    private let wav = Wav.build(Data(repeating: 7, count: 64_000))
    private var client: PcClient { PcClient(settings: settings, configuration: StubProtocol.configuration) }

    override func setUp() {
        settings.serverUrl = "http://pc.test.ts.net"
        settings.token = "example-token"
        settings.place = .pc
    }

    private func failure(_ job: () async throws -> Dictation) async -> PcError? {
        do { _ = try await job() } catch { return error as? PcError }
        return nil
    }

    func testADictationIsOnePostWithTheWholeFile() async throws {
        StubProtocol.answer { [good] _ in .json(good) }
        let r = try await client.dictate(wav, handsfree: false, lastInsert: "commit", multiline: true)
        XCTAssertEqual(r, Dictation(text: "Hello.", raw: "hello", pressEnter: true, empty: false, audioSeconds: 2, totalMs: 208))
        let sent = StubProtocol.requests[0]
        XCTAssertEqual(sent.request.httpMethod, "POST")
        XCTAssertEqual(sent.request.url?.absoluteString, "http://pc.test.ts.net/v1/dictate?mode=ptt&last_insert=commit&multiline=1")
        XCTAssertEqual(sent.request.value(forHTTPHeaderField: "Authorization"), "Bearer example-token")
        XCTAssertEqual(sent.request.value(forHTTPHeaderField: "Content-Type"), "audio/wav")
        XCTAssertEqual(sent.body, wav)
    }

    func testTheWavFile() {
        XCTAssertEqual(wav.count, 64_044)
        XCTAssertEqual(wav.prefix(44).map { String(format: "%02x", $0) }.joined(),
                       "5249464624fa000057415645666d74201000000001000100803e0000007d0000020010006461746100fa0000")
    }

    func testHealth() async throws {
        StubProtocol.answer { _ in .json(#"{"ok":true,"version":"0.6.3","engine":"parakeet","gpu":true,"llm":"","llm_ok":false,"ready":true,"error":""}"#) }
        let h = try await client.health()
        XCTAssertEqual(h, PcHealth(ok: true, version: "0.6.3", engine: "parakeet", gpu: true, ready: true))
        XCTAssertNil(StubProtocol.requests[0].request.value(forHTTPHeaderField: "Authorization"))
    }

    func testWarm() async {
        for (answer, state) in [(StubProtocol.Answer.json("{}"), PcState.ready), (.json(#"{"error":"LocalFlow is paused"}"#, 503), .paused),
                                (.json(#"{"error":"models not loaded yet"}"#, 503), .loading), (.json(#"{"error":"not found"}"#, 404), nil),
                                (.init(error: URLError(.cannotConnectToHost)), nil)] {
            StubProtocol.answer { _ in answer }
            let said = await client.warm()
            XCTAssertEqual(said, state)
        }
    }

    func testWhatTheErrorsMean() async {
        let cases: [(StubProtocol.Answer, PcErrorKind, String, Bool)] = [
            (.json(#"{"error":"busy: the PC is still working"}"#, 503), .unavailable, "PC busy, tap to retry", true),
            (.json(#"{"error":"LocalFlow is paused"}"#, 503), .unavailable, "LocalFlow is paused on the PC. Resume it from the tray", true),
            (.json("", 503), .unavailable, "PC is warming up / paused", true),
            (.json(#"{"error":"restarting"}"#, 503), .unavailable, "restarting", true),
            (.json("", 401), .unauthorized, "Wrong token", true),
            (.json("", 413), .server, "Recording too long for the PC", false),
            (.json(#"{"error":"not audio"}"#, 400), .server, "not audio", false),
            (.json("", 500), .server, "PC error 500", false),
            (.json("<html>"), .server, "PC sent an unreadable reply", false),
            (.init(error: URLError(.cannotFindHost)), .noDns, "Tailscale is off on this phone, or the PC name is wrong", true),
            (.init(error: URLError(.cannotConnectToHost, userInfo: ["_kCFStreamErrorCodeKey": 61])), .refused, "The PC is on the network but LocalFlow is not running on it", true),
            (.init(error: URLError(.cannotConnectToHost, userInfo: ["_kCFStreamErrorCodeKey": 65])), .unreachable, "The PC is offline or asleep", true),
            (.init(error: URLError(.secureConnectionFailed)), .network, "Could not reach the PC", true),
        ]
        for (answer, kind, message, retryable) in cases {
            StubProtocol.answer { _ in answer }
            let e = await failure { try await client.dictate(wav, handsfree: false) }
            XCTAssertEqual(e?.kind, kind)
            XCTAssertEqual(e?.message, message)
            XCTAssertEqual(e?.retryable, retryable, message)
        }
        XCTAssertEqual(PcClient.kind(URLError(.timedOut), connected: true), .timeout)
        XCTAssertEqual(PcClient.kind(URLError(.timedOut), connected: false), .unreachable)
    }

    func testAConnectionThatHasGoneStaleLosesNothing() async throws {
        var calls = 0
        StubProtocol.answer { [good] _ in
            calls += 1
            return calls == 1 ? .init(error: URLError(.networkConnectionLost)) : .json(good)
        }
        let r = try await client.dictate(wav, handsfree: true)
        XCTAssertEqual(r.text, "Hello.")
        XCTAssertEqual(StubProtocol.requests.last?.request.url?.query, "mode=handsfree")
    }

    func testAddressesThatCannotBeUsed() async {
        for (url, message) in [("", "No PC address set. Paste the setup line from your PC."),
                               ("not an address", "That address does not look right. Expected http://pc-name.tailnet.ts.net")] {
            settings.serverUrl = url
            let e = await failure { try await client.dictate(wav, handsfree: false) }
            XCTAssertEqual(e, PcError(kind: .badUrl, message: message))
        }
    }

    /// A real socket: nobody listens there.
    func testAPcWithoutLocalFlow() async {
        settings.serverUrl = "http://127.0.0.1:9"
        let e = await failure { try await PcClient(settings: settings).dictate(wav, handsfree: false) }
        XCTAssertEqual(e?.kind, .refused)
    }

    /// An address that never answers: known after a few seconds, not after thirty.
    func testAPcThatIsOff() async {
        settings.serverUrl = "https://192.0.2.1"        // iOS refuses plain http to a strange number
        let start = Date(), away = PcClient(settings: settings, connectSeconds: 1)
        let e = await failure { try await away.dictate(wav, handsfree: false) }
        XCTAssertEqual(e?.kind, .unreachable)
        do {
            _ = try await away.health()
            XCTFail("nobody is there")
        } catch { XCTAssertEqual((error as? PcError)?.kind, .unreachable) }
        XCTAssertLessThan(Date().timeIntervalSince(start), 5)
    }

    // MARK: - the PC, this phone, or the PC with the phone as its stand-in

    private final class FakePhone: Speech, @unchecked Sendable {
        var ready = true, calls: [String] = []
        func available() -> Bool { ready }
        func warm() { calls.append("warm") }
        func begin(_ recording: Recording) { calls.append("begin") }
        func drop(_ recording: Recording) { calls.append("drop") }
        func close() { calls.append("close") }
        func dictate(_ recording: Recording, lineBreaks: Bool) async throws -> Dictation {
            calls.append("dictate")
            return Dictation(text: "from the phone", empty: false)
        }
    }

    private func chooser(_ phone: FakePhone) -> SpeechChooser {
        SpeechChooser(settings: settings, phone: phone, pc: PcSpeech(settings: settings, client: client))
    }

    /// The text of one dictation from beginning to end.
    private func dictate(_ c: SpeechChooser) async throws -> String {
        let recording = TestRecording(Data(repeating: 1, count: 32_000))
        c.begin(recording)
        try await Task.sleep(for: .milliseconds(300))         // the PC has answered to "audio is coming"
        return try await c.dictate(recording, lineBreaks: true).text
    }

    func testThePhoneAloneNeverAsksThePc() async throws {
        settings.place = .phone
        StubProtocol.answer { [good] _ in .json(good) }
        let phone = FakePhone(), c = chooser(phone)
        c.warm()
        let text = try await dictate(c)
        XCTAssertEqual(text, "from the phone")
        XCTAssertEqual(phone.calls, ["warm", "begin", "dictate"])
        XCTAssertTrue(StubProtocol.requests.isEmpty)
    }

    func testThePcAlone() async throws {
        StubProtocol.answer { [good] _ in .json(good) }
        let phone = FakePhone()
        let text = try await dictate(chooser(phone))
        XCTAssertEqual(text, "Hello.")
        XCTAssertFalse(phone.calls.contains("dictate") || phone.calls.contains("begin"))

        StubProtocol.answer { _ in .init(error: URLError(.cannotFindHost)) }
        do {
            _ = try await dictate(chooser(phone))
            XCTFail("the phone must not step in")
        } catch {
            XCTAssertEqual(error as? SpeechError, .noAnswer("Tailscale is off on this phone, or the PC name is wrong"))
        }
    }

    func testThePcWhileItAnswersOtherwiseThePhone() async throws {
        settings.place = .either
        let phone = FakePhone()
        StubProtocol.answer { [good] _ in .json(good) }
        var text = try await dictate(chooser(phone))
        XCTAssertEqual(text, "Hello.")

        StubProtocol.answer { r in r.url!.path.hasSuffix("warm") ? .json("{}") : .json(#"{"error":"busy"}"#, 503) }
        text = try await dictate(chooser(phone))
        XCTAssertEqual(text, "from the phone", "the PC said yes and then did not do it")

        StubProtocol.answer { _ in .init(error: URLError(.cannotConnectToHost)) }
        text = try await dictate(chooser(phone))
        XCTAssertEqual(text, "from the phone")
        XCTAssertFalse(StubProtocol.requests.contains { $0.request.url!.path.hasSuffix("dictate") }, "nobody waits for a PC that is known to be away")

        phone.ready = false
        StubProtocol.answer { [good] r in r.url!.path.hasSuffix("warm") ? .init(code: 404) : .json(good) }
        text = try await dictate(chooser(phone))
        XCTAssertEqual(text, "Hello.", "without a model the PC is asked in any case")
    }

    func testWhoIsThere() {
        let phone = FakePhone(), c = chooser(phone)
        for (place, ready, url, there) in [(SpeechPlace.phone, true, "", true), (.phone, false, "http://pc", false), (.pc, true, "", false),
                                           (.pc, false, "http://pc", true), (.either, false, "", false), (.either, true, "", true)] {
            (settings.place, phone.ready, settings.serverUrl) = (place, ready, url)
            XCTAssertEqual(c.available(), there, "\(place) \(ready) \(url)")
        }
    }

    func testTheDotShowsAPcThatIsPaused() async throws {
        StubProtocol.answer { _ in .json(#"{"error":"paused"}"#, 503) }
        let told = expectation(description: "paused")
        let c = chooser(FakePhone())
        c.onPc = { if $0 == .paused { told.fulfill() } }
        c.warm()
        await fulfillment(of: [told], timeout: 5)
        c.close()
    }
}
