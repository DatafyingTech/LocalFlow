import CryptoKit
import XCTest
@testable import LocalFlow

/// ModelDownload with small made-up files and a server in this process.
@MainActor
final class EngineDownloadTests: XCTestCase {
    private var home: URL!
    private var prefs: UserDefaults!
    private let big = Data((0..<2_500).map { UInt8($0 % 251) }), small = Data("tokens".utf8)
    private var parts: [SpeechModel.Part] { [part("encoder.weights", big), part("tokens.txt", small)] }
    private var dir: URL { home.appendingPathComponent("parakeet-v2") }

    override func setUp() async throws {
        home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        prefs = UserDefaults(suiteName: UUID().uuidString)
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: home) }

    private func part(_ name: String, _ data: Data) -> SpeechModel.Part {
        .init(name: name, size: Int64(data.count), sha256: SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined())
    }

    private func download(_ parts: [SpeechModel.Part]? = nil, piece: Int64 = 1_000) -> ModelDownload {
        let parts = parts ?? self.parts
        return ModelDownload(base: "https://files.test", home: home, prefs: prefs, piece: piece, retrySeconds: 0.01, configuration: StubProtocol.configuration) { _ in parts }
    }

    /// Serves the files in pieces, as GitHub does.
    private func serve(_ change: @escaping (String, Data) -> Data = { $1 }) {
        let files = ["encoder.weights": big, "tokens.txt": small]
        StubProtocol.answer { r in
            let name = String(r.url!.lastPathComponent.dropFirst("parakeet-v2-".count))
            let range = r.value(forHTTPHeaderField: "Range")!.dropFirst(6).split(separator: "-").map { Int($0)! }
            return .init(code: 206, body: change(name, files[name]![range[0]...range[1]]))
        }
    }

    private func end(_ d: ModelDownload, _ seconds: Double = 20) async throws -> ModelDownload.State {
        let until = Date().addingTimeInterval(seconds)
        while Date() < until {
            switch d.state(.fast) {
            case .loading, .checking: try await Task.sleep(for: .milliseconds(20))
            case let s: return s
            }
        }
        return d.state(.fast)
    }

    func testEveryFileArrivesInPiecesAndIsComplete() async throws {
        serve()
        let d = download()
        XCTAssertEqual(d.state(.fast), .missing)
        XCTAssertNil(d.start(.fast, mobileData: false))
        guard case .loading(_, 2_506, _) = d.state(.fast) else { return XCTFail("\(d.state(.fast))") }
        let state = try await end(d)
        XCTAssertEqual(state, .ready)
        XCTAssertEqual(try Data(contentsOf: dir.appendingPathComponent("encoder.weights")), big)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: dir.path).sorted(), ["encoder.weights", "tokens.txt"])
        XCTAssertEqual(StubProtocol.requests.count, 4)
        XCTAssertTrue(StubProtocol.requests.allSatisfy { !$0.request.allowsCellularAccess && !$0.request.allowsExpensiveNetworkAccess })
        XCTAssertEqual(try home.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, true)
    }

    func testMobileDataOnlyWhenAllowed() async throws {
        serve()
        let d = download()
        XCTAssertNil(d.start(.fast, mobileData: true))
        _ = try await end(d)
        XCTAssertTrue(StubProtocol.requests.allSatisfy { $0.request.allowsCellularAccess && $0.request.allowsExpensiveNetworkAccess })
    }

    func testADamagedFileIsDeletedAndOnlyThatOneIsFetchedAgain() async throws {
        serve { name, data in name == "tokens.txt" ? Data("tokenz".utf8) : data }
        let slow = [part("tokens.txt", small)]
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try big.write(to: dir.appendingPathComponent("encoder.weights"))
        let d = download()
        XCTAssertNil(d.start(.fast, mobileData: false))
        let bad = try await end(d)
        XCTAssertEqual(bad, .failed("A file arrived damaged and was deleted. Download again: only that file is fetched."))
        XCTAssertFalse(slow[0].there(in: dir))
        serve()
        XCTAssertNil(d.start(.fast, mobileData: false))
        let good = try await end(d)
        XCTAssertEqual(good, .ready)
        XCTAssertEqual(StubProtocol.requests.map { $0.request.url!.lastPathComponent }, ["parakeet-v2-tokens.txt"])
    }

    func testGoesOnWhereItStopped() async throws {
        serve()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        // One piece and a bit of the next are joined, the third has arrived by itself.
        try big.prefix(1_300).write(to: dir.appendingPathComponent("encoder.weights.part"))
        try big.suffix(500).write(to: dir.appendingPathComponent("encoder.weights.2"))
        let d = download()
        XCTAssertNil(d.start(.fast, mobileData: false))
        let state = try await end(d)
        XCTAssertEqual(state, .ready)
        XCTAssertEqual(try Data(contentsOf: dir.appendingPathComponent("encoder.weights")), big)
        XCTAssertEqual(Set(StubProtocol.requests.map { $0.request.value(forHTTPHeaderField: "Range") }), ["bytes=1000-1999", "bytes=0-5"])
    }

    func testAServerInTroubleIsAskedAgain() async throws {
        serve()
        let (big, small) = (big, small)
        var calls = 0
        StubProtocol.answer { r in
            calls += 1
            if calls <= 6 { return .init(code: calls % 2 == 0 ? 503 : 0, error: calls % 2 == 0 ? nil : URLError(.networkConnectionLost)) }
            let range = r.value(forHTTPHeaderField: "Range")!.dropFirst(6).split(separator: "-").map { Int($0)! }
            return .init(code: 206, body: (r.url!.lastPathComponent.hasSuffix("txt") ? small : big)[range[0]...range[1]])
        }
        let d = download()
        XCTAssertNil(d.start(.fast, mobileData: false))
        let state = try await end(d)
        XCTAssertEqual(state, .ready)
    }

    func testAFileThatIsNotThere() async throws {
        StubProtocol.answer { _ in .init(code: 404) }
        let d = download()
        XCTAssertNil(d.start(.fast, mobileData: false))
        let state = try await end(d)
        XCTAssertEqual(state, .failed("The download stopped (404). Try again."))
        XCTAssertEqual(download().state(.fast), state, "still known after a restart")
    }

    func testNoRoom() {
        let d = download([.init(name: "huge", size: 1 << 50, sha256: "")], piece: 1 << 50)
        let why = d.start(.fast, mobileData: false)
        XCTAssertTrue(why?.hasPrefix("Not enough room: 1125900.4 GB needed, ") == true, why ?? "nil")
        XCTAssertEqual(d.state(.fast), .missing)
    }

    func testCancelKeepsWhatHasArrivedAndDeleteDoesNot() async throws {
        StubProtocol.answer { _ in
            Thread.sleep(forTimeInterval: 0.3)
            return .init(code: 503)
        }
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try big.prefix(1_000).write(to: dir.appendingPathComponent("encoder.weights.part"))
        let d = download()
        XCTAssertNil(d.start(.fast, mobileData: false))
        d.cancel(.fast)
        XCTAssertEqual(d.state(.fast), .missing)
        try await Task.sleep(for: .seconds(1))
        XCTAssertEqual(d.state(.fast), .missing)
        XCTAssertTrue(FileManager.default.fileExists(atPath: dir.appendingPathComponent("encoder.weights.part").path))
        d.delete(.fast)
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertFalse(FileManager.default.fileExists(atPath: dir.path))
    }

    func testADownloadGoesOnAfterTheAppHasEnded() async throws {
        serve()
        prefs.set("FAST", forKey: "download_model")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let state = try await end(download())
        XCTAssertEqual(state, .ready)
    }

    func testSizes() {
        XCTAssertEqual(ModelDownload.gigabytes(SpeechModel.accurate.bytes), "1.0 GB")
        XCTAssertEqual(ModelDownload.gigabytes(SpeechModel.fast.bytes), "0.7 GB")
    }
}
