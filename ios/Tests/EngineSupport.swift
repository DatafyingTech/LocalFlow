import Foundation
import XCTest
@testable import LocalFlow

final class FixedSettings: SpeechSettings, @unchecked Sendable {
    var place = SpeechPlace.phone
    var speechModel = SpeechModel.fast
    var serverUrl = "", token = ""
}

/// A recording that is complete, or grows as a test says.
final class TestRecording: Recording, @unchecked Sendable {
    private let lock = NSLock()
    private var pcm: Data
    var handsfree = false

    init(_ pcm: Data = Data()) { self.pcm = pcm }

    func add(_ more: Data) { lock.withLock { pcm.append(more) } }
    func since(_ first: Int) -> Data { lock.withLock { first * 2 < pcm.count ? Data(pcm.dropFirst(first * 2)) : Data() } }
    var seconds: Double { Double(lock.withLock { pcm.count }) / 32_000 }
}

/// Stands in for every server.
final class StubProtocol: URLProtocol {
    struct Answer {
        var code = 200, body = Data(), error: URLError?
        static func json(_ s: String, _ code: Int = 200) -> Answer { Answer(code: code, body: Data(s.utf8)) }
    }

    private static let lock = NSLock()
    private static var handler: ((URLRequest) -> Answer)?
    private static var seen: [(request: URLRequest, body: Data)] = []

    static var requests: [(request: URLRequest, body: Data)] { lock.withLock { seen } }
    static func answer(_ new: @escaping (URLRequest) -> Answer) {
        lock.withLock {
            handler = new
            seen = []
        }
    }
    static var configuration: URLSessionConfiguration {
        let c = URLSessionConfiguration.ephemeral
        c.protocolClasses = [StubProtocol.self]
        return c
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}

    override func startLoading() {
        var body = Data()
        if let from = request.httpBodyStream {
            from.open()
            var some = [UInt8](repeating: 0, count: 65_536)
            while case let n = from.read(&some, maxLength: some.count), n > 0 { body.append(contentsOf: some[0..<n]) }
            from.close()
        }
        let handler = Self.lock.withLock {
            Self.seen.append((request, body))
            return Self.handler
        }
        let a = handler?(request) ?? Answer(code: 500)
        if let e = a.error { client?.urlProtocol(self, didFailWithError: e); return }
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: a.code, httpVersion: "HTTP/1.1",
                                                              headerFields: ["Content-Length": "\(a.body.count)"])!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: a.body)
        client?.urlProtocolDidFinishLoading(self)
    }
}
