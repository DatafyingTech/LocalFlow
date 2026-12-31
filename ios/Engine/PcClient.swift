import Foundation
import os

/// Kept apart because they are different jobs for the user: turn Tailscale on, start LocalFlow on the PC, wake the PC up.
enum PcErrorKind: Sendable { case unauthorized, unavailable, timeout, noDns, refused, unreachable, network, server, badUrl, phone }

struct PcError: Error, Equatable {
    var kind: PcErrorKind
    var message: String
    var status = 0
    /// What actually failed, for the Diagnose button. Never shown in a toast.
    var causeName = ""

    /// True when the same audio may well succeed later: it is kept, so a tap can send it again.
    var retryable: Bool { kind != .server && kind != .badUrl }
}

/// What the PC answered when it was told that audio is coming.
enum PcState: Sendable { case ready, loading, paused }

struct PcHealth: Equatable, Sendable {
    var ok = false, version = "?", engine = "?", gpu = false, llm = "", llmOk = false, ready = false
    /// Why the PC will not become ready by itself; "" normally.
    var error = ""
}

/// The phone side of docs/API.md, the same as ApiClient.kt.
final class PcClient: @unchecked Sendable {
    private let settings: SpeechSettings
    private let session: URLSession
    /// How long the connection may take.
    private let connectSeconds: Double

    init(settings: SpeechSettings, configuration: URLSessionConfiguration = .ephemeral, connectSeconds: Double = 5) {
        self.settings = settings
        self.connectSeconds = connectSeconds
        configuration.httpAdditionalHeaders = ["User-Agent": "LocalFlow-iPhone/\(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?")"]
        configuration.waitsForConnectivity = false
        configuration.urlCache = nil
        session = URLSession(configuration: configuration)
    }

    /// GET /v1/health (no token). The PC answers it at once or not at all.
    func health() async throws -> PcHealth {
        let (code, body) = try await send(request("v1/health", method: "GET", token: false), seconds: connectSeconds)
        guard code == 200 else { throw PcError(kind: .server, message: Self.errorMessage(body, code), status: code) }
        let j = try Self.json(body)
        return PcHealth(ok: j["ok"] as? Bool ?? false, version: j["version"] as? String ?? "?", engine: j["engine"] as? String ?? "?",
                        gpu: j["gpu"] as? Bool ?? false, llm: j["llm"] as? String ?? "", llmOk: j["llm_ok"] as? Bool ?? false,
                        ready: j["ready"] as? Bool ?? false, error: j["error"] as? String ?? "")
    }

    /// POST /v1/dictate with a complete WAV file. `within`: give up after so many seconds; nil = the usual patience.
    func dictate(_ wav: Data, handsfree: Bool, lastInsert: String? = nil, multiline: Bool? = nil, within: Double? = nil) async throws -> Dictation {
        var query = [URLQueryItem(name: "mode", value: handsfree ? "handsfree" : "ptt")]
        if let lastInsert, !lastInsert.isEmpty { query.append(URLQueryItem(name: "last_insert", value: lastInsert)) }
        if let multiline { query.append(URLQueryItem(name: "multiline", value: multiline ? "1" : "0")) }
        var r = try request("v1/dictate", method: "POST", query: query)
        r.setValue("audio/wav", forHTTPHeaderField: "Content-Type")
        let (code, body) = try await send(r, upload: wav, seconds: handsfree ? 120 : 30, within: within)
        switch code {
        case 200: break
        case 401: throw PcError(kind: .unauthorized, message: Self.message(.unauthorized), status: code)
        case 503: throw PcError(kind: .unavailable, message: Self.unavailable(Self.serverError(body)), status: code)
        case 413: throw PcError(kind: .server, message: "Recording too long for the PC", status: code)
        default: throw PcError(kind: .server, message: Self.errorMessage(body, code), status: code)
        }
        let j = try Self.json(body)
        return Dictation(text: j["text"] as? String ?? "", raw: j["raw"] as? String ?? "", pressEnter: j["press_enter"] as? Bool ?? false,
                         empty: j["empty"] as? Bool ?? false, audioSeconds: j["audio_s"] as? Double ?? 0,
                         totalMs: (j["timings"] as? [String: Any])?["total_ms"] as? Double ?? 0)
    }

    /// POST /v1/warm: hides the PC's reload and the opening of the connection behind the user speaking. Nil when the PC
    /// said nothing about itself; the dictation reports real problems.
    func warm() async -> PcState? {
        guard let r = try? request("v1/warm", method: "POST"), let (code, body) = try? await send(r, upload: Data(), seconds: 5) else { return nil }
        return Self.state(code, Self.serverError(body))
    }

    // MARK: - what the answers mean

    static func message(_ kind: PcErrorKind) -> String {
        switch kind {
        case .noDns: "Tailscale is off on this phone, or the PC name is wrong"
        case .refused: "The PC is on the network but LocalFlow is not running on it"
        case .unreachable: "The PC is offline or asleep"
        case .network: "Could not reach the PC"
        case .timeout: "PC busy, tap to retry"
        case .unauthorized: "Wrong token"
        case .unavailable: "PC is warming up / paused"
        case .badUrl: "That address does not look right. Expected http://pc-name.tailnet.ts.net"
        case .server: "The PC answered with an error"
        case .phone: "The speech model on this phone did not work"
        }
    }

    /// A 503 means one of several things, and the PC says which one.
    static func unavailable(_ error: String) -> String {
        if error.lowercased().hasPrefix("busy") { return message(.timeout) }
        switch state(503, error) {
        case .paused: return "LocalFlow is paused on the PC. Resume it from the tray"
        case .loading: return message(.unavailable)
        default: return error.isEmpty ? message(.unavailable) : error   // "restarting", or why the speech engine did not load
        }
    }

    /// The PC's state from its answer to /v1/warm; nil when the answer says nothing about it.
    static func state(_ code: Int, _ error: String) -> PcState? {
        if code == 200 { return .ready }
        guard code == 503 else { return nil }
        let e = error.lowercased()
        if e.contains("paused") { return .paused }
        return e.contains("not ready") || e.contains("not loaded") ? .loading : nil
    }

    /// Which failure is this? `connected`: something had been sent or received when it happened.
    static func kind(_ e: URLError, connected: Bool) -> PcErrorKind {
        switch e.code {
        case .cannotFindHost, .dnsLookupFailed, .notConnectedToInternet: return .noDns
        case .timedOut: return connected ? .timeout : .unreachable
        case .badURL, .unsupportedURL, .appTransportSecurityRequiresSecureConnection: return .badUrl
        case .cannotConnectToHost:
            // The system's own number says whether the PC answered with a no, or nothing answered.
            let inner = (e.userInfo[NSUnderlyingErrorKey] as? NSError)?.userInfo["_kCFStreamErrorCodeKey"] ?? e.userInfo["_kCFStreamErrorCodeKey"]
            return [EHOSTUNREACH, ENETUNREACH, EHOSTDOWN, ETIMEDOUT].contains(((inner as? NSNumber)?.int32Value) ?? 0) ? .unreachable : .refused
        default: return .network
        }
    }

    private static func json(_ body: Data) throws -> [String: Any] {
        guard let j = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else {
            throw PcError(kind: .server, message: "PC sent an unreadable reply")
        }
        return j
    }

    private static func serverError(_ body: Data) -> String { (try? json(body))?["error"] as? String ?? "" }
    private static func errorMessage(_ body: Data, _ code: Int) -> String {
        let said = serverError(body)
        return said.isEmpty ? "PC error \(code)" : said
    }

    // MARK: - the way there

    private func request(_ path: String, method: String, query: [URLQueryItem] = [], token: Bool = true) throws -> URLRequest {
        let raw = settings.serverUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        if raw.isEmpty { throw PcError(kind: .badUrl, message: "No PC address set. Paste the setup line from your PC.") }
        guard var c = URLComponents(string: raw), c.scheme == "http" || c.scheme == "https", c.host?.isEmpty == false else {
            throw PcError(kind: .badUrl, message: Self.message(.badUrl))
        }
        c.path = (c.path.hasSuffix("/") ? c.path : c.path + "/") + path
        if !query.isEmpty { c.queryItems = query }
        guard let url = c.url else { throw PcError(kind: .badUrl, message: Self.message(.badUrl)) }
        var r = URLRequest(url: url)
        r.httpMethod = method
        if token { r.setValue("Bearer \(settings.token)", forHTTPHeaderField: "Authorization") }
        return r
    }

    /// `seconds`: how long the PC may say nothing. A kept connection that has gone stale is no reason to fail: once more.
    private func send(_ request: URLRequest, upload: Data? = nil, seconds: Double, within: Double? = nil) async throws -> (Int, Data) {
        do {
            return try await once(request, upload, seconds, within)
        } catch let e as PcError where e.causeName == "\(URLError.Code.networkConnectionLost.rawValue)" {
            return try await once(request, upload, seconds, within)
        }
    }

    private func once(_ plain: URLRequest, _ upload: Data?, _ seconds: Double, _ within: Double?) async throws -> (Int, Data) {
        var request = plain
        request.timeoutInterval = seconds
        let box = Box()
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { done in
                let finish = { @Sendable (data: Data?, response: URLResponse?, error: Error?) in
                    if let r = response as? HTTPURLResponse, error == nil { return done.resume(returning: (r.statusCode, data ?? Data())) }
                    let e = box.gaveUp ?? (error as? URLError) ?? URLError(.unknown)
                    let kind = Self.kind(e, connected: box.connected)
                    done.resume(throwing: PcError(kind: kind, message: Self.message(kind), causeName: "\(e.code.rawValue)"))
                }
                let task: URLSessionDataTask = if let upload { session.uploadTask(with: request, from: upload, completionHandler: finish) }
                    else { session.dataTask(with: request, completionHandler: finish) }
                task.delegate = box
                box.task = task
                task.resume()
                // URLSession has one patience for everything; connecting gets less. Only a body on its way shows a connection.
                if connectSeconds < seconds, upload?.isEmpty == false { DispatchQueue.global().asyncAfter(deadline: .now() + connectSeconds) { box.giveUp(unlessConnected: true) } }
                if let within { DispatchQueue.global().asyncAfter(deadline: .now() + within) { box.giveUp(unlessConnected: false) } }
            }
        } onCancel: { box.task?.cancel() }
    }

    /// What is known about one request.
    private final class Box: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
        var task: URLSessionTask?
        private(set) var gaveUp: URLError?
        private var sent = false, met = false

        var connected: Bool { sent || met || (task?.countOfBytesReceived ?? 0) > 0 || (task?.countOfBytesSent ?? 0) > 0 }

        func giveUp(unlessConnected: Bool) {
            guard let task, task.state == .running, !(unlessConnected && connected) else { return }
            gaveUp = URLError(.timedOut)
            task.cancel()
        }

        func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytes: Int64, totalBytesSent: Int64, totalBytesExpectedToSend: Int64) { sent = true }

        func urlSession(_ session: URLSession, task: URLSessionTask, didFinishCollecting metrics: URLSessionTaskMetrics) {
            met = metrics.transactionMetrics.contains { $0.connectEndDate != nil || $0.isReusedConnection }
        }
    }
}
