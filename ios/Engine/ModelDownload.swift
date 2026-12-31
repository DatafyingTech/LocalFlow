import Combine
import Foundation
import Network
import os

/// Fetches a `SpeechModel`: goes on where it stopped, also while the app is closed, waits for Wi-Fi unless mobile
/// data is allowed, and gives a file its real name only when its checksum was right. The same as ModelDownload.kt.
///
/// iOS does the fetching (a background URLSession). It gets each file in pieces, all at once, because it is slow to
/// begin anything new for an app that is not in front. What has arrived stays in `name.part` and `name.0`, `name.1`, ...
/// Used on the main thread; it publishes every change.
final class ModelDownload: NSObject, ObservableObject, @unchecked Sendable {
    enum State: Equatable, Sendable {
        case missing
        /// `waiting`: for Wi-Fi, or for the network to come back.
        case loading(done: Int64, total: Int64, waiting: Bool)
        case checking, ready
        case failed(String)
    }

    static let shared = ModelDownload()

    /// From the app delegate's handleEventsForBackgroundURLSession: called when everything that arrived is stored.
    var finishEvents: (() -> Void)?

    private static let log = Logger(subsystem: "tech.datafying.localflow", category: "download")
    private static let spare: Int64 = 500 << 20
    private static let attempts = 40

    private let base: String
    private let home: URL
    private let parts: (SpeechModel) -> [SpeechModel.Part]
    private let piece: Int64
    private let prefs: UserDefaults
    private let retrySeconds: Double

    private var asked: SpeechModel?                               // on the main thread
    private var now: (model: SpeechModel, state: State)?          // on the main thread
    private let network = NWPathMonitor()
    private let work = DispatchQueue(label: "localflow-download") // everything below; also hears from the session
    private var session: URLSession!
    private var turn: (model: SpeechModel, mobileData: Bool)?
    private var arriving: [String: Int64] = [:]                   // bytes of the pieces under way
    private var failures = 0
    private var toldAt = Date.distantPast

    /// Everything but the defaults is for tests.
    init(base: String = "https://github.com/DatafyingTech/LocalFlow/releases/download/phone-models-1", home: URL = SpeechModel.home,
         prefs: UserDefaults = .standard, piece: Int64 = 64_000_000, retrySeconds: Double = 2,
         configuration: URLSessionConfiguration = .background(withIdentifier: "tech.datafying.localflow.models"),
         parts: @escaping (SpeechModel) -> [SpeechModel.Part] = { $0.files }) {
        (self.base, self.home, self.prefs, self.piece, self.retrySeconds, self.parts) = (base, home, prefs, piece, retrySeconds, parts)
        super.init()
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
        configuration.httpAdditionalHeaders = ["User-Agent": "LocalFlow-iPhone/\(version)", "Accept-Encoding": "identity"]
        configuration.urlCache = nil
        configuration.httpMaximumConnectionsPerHost = 4
        configuration.timeoutIntervalForResource = 7 * 24 * 3600
        let queue = OperationQueue()
        queue.underlyingQueue = work
        queue.maxConcurrentOperationCount = 1
        session = URLSession(configuration: configuration, delegate: self, delegateQueue: queue)
        network.pathUpdateHandler = { [weak self] _ in self?.tell() }
        network.start(queue: work)
        // A download from an earlier run of the app goes on.
        if let model = prefs.string(forKey: Self.wanted).flatMap(SpeechModel.init(rawValue:)) {
            begin(model, prefs.bool(forKey: Self.wantedMobile))
        }
    }

    deinit { network.cancel() }

    // MARK: - for the screens

    /// How it stands. Cheap enough to ask at any time.
    func state(_ model: SpeechModel) -> State {
        if let now, now.model == model { return now.state }
        if parts(model).allSatisfy({ $0.there(in: dir(model)) }) { return .ready }
        let problem = prefs.string(forKey: Self.problem(model)) ?? ""
        return problem.isEmpty ? .missing : .failed(problem)
    }

    /// Nil when it has begun, otherwise why not.
    func start(_ model: SpeechModel, mobileData: Bool) -> String? {
        do {
            try FileManager.default.createDirectory(at: dir(model), withIntermediateDirectories: true)
            var folder = home
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try folder.setResourceValues(values)
        } catch {
            return Self.noRoomNow
        }
        let need = left(model) + Self.spare
        let free = room()
        if free < need {
            return "Not enough room: \(Self.gigabytes(need)) needed, \(Self.gigabytes(free)) free. Make some room and try again."
        }
        prefs.removeObject(forKey: Self.problem(model))
        prefs.set(model.rawValue, forKey: Self.wanted)
        prefs.set(mobileData, forKey: Self.wantedMobile)
        begin(model, mobileData)
        return nil
    }

    /// Ends it. What has arrived stays, and the next start goes on from there.
    func cancel(_ model: SpeechModel) {
        prefs.removeObject(forKey: Self.problem(model))
        guard asked == model else { return objectWillChange.send() }
        prefs.removeObject(forKey: Self.wanted)
        show(model, nil)
        work.async { [self] in
            turn = nil
            stopAll()
        }
    }

    /// Gives the room back.
    func delete(_ model: SpeechModel) {
        cancel(model)
        work.async { [self] in
            try? FileManager.default.removeItem(at: dir(model))
            DispatchQueue.main.async { self.objectWillChange.send() }
        }
    }

    /// On a network that costs nothing extra.
    func onWifi() -> Bool { network.currentPath.status == .satisfied && !network.currentPath.isExpensive }

    static func gigabytes(_ bytes: Int64) -> String { String(format: "%.1f GB", Double(bytes) / 1e9) }

    /// A file that was right once is damaged now: only that one is fetched again.
    static func damaged(_ model: SpeechModel, _ file: URL) {
        log.error("\(file.lastPathComponent) is damaged")
        try? FileManager.default.removeItem(at: file)
        UserDefaults.standard.set(isDamaged, forKey: problem(model))
        DispatchQueue.main.async { shared.objectWillChange.send() }
    }

    // MARK: - the work

    private static let wanted = "download_model", wantedMobile = "download_mobile_data"
    private static func problem(_ model: SpeechModel) -> String { "download_problem_\(model.folder)" }
    private static let noRoomNow = "The phone ran out of room. Make some and try again."
    private static let isDamaged = "A file arrived damaged and was deleted. Download again: only that file is fetched."

    private func dir(_ model: SpeechModel) -> URL { home.appendingPathComponent(model.folder, isDirectory: true) }
    private func room() -> Int64 {
        // A new URL each time, because it remembers its answers. (The simulator may know only the plain number.)
        let v = try? URL(fileURLWithPath: home.path).resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey, .volumeAvailableCapacityKey])
        return max(v?.volumeAvailableCapacityForImportantUsage ?? 0, Int64(v?.volumeAvailableCapacity ?? 0))
    }

    private func pieces(_ part: SpeechModel.Part) -> Int { Int((part.size + piece - 1) / piece) }
    private func length(_ part: SpeechModel.Part, _ i: Int) -> Int64 { min(piece, part.size - Int64(i) * piece) }
    private func growing(_ part: SpeechModel.Part, _ dir: URL) -> URL { dir.appendingPathComponent(part.name + ".part") }
    private func file(_ part: SpeechModel.Part, _ i: Int, _ dir: URL) -> URL { dir.appendingPathComponent("\(part.name).\(i)") }
    /// The pieces that are in `name.part` already.
    private func joined(_ part: SpeechModel.Part, _ dir: URL) -> Int {
        let have = growing(part, dir).fileSize
        return have >= part.size ? pieces(part) : Int(have / piece)
    }
    private func missing(_ part: SpeechModel.Part, _ dir: URL) -> [Int] {
        part.there(in: dir) ? [] : (joined(part, dir)..<pieces(part)).filter { file(part, $0, dir).fileSize != length(part, $0) }
    }
    private func left(_ model: SpeechModel) -> Int64 {
        parts(model).reduce(0) { sum, part in sum + missing(part, dir(model)).reduce(0) { $0 + length(part, $1) } }
    }

    private func begin(_ model: SpeechModel, _ mobileData: Bool) {
        let total = parts(model).reduce(0) { $0 + $1.size }
        asked = model
        show(model, .loading(done: total - left(model), total: total, waiting: !mobileData && network.currentPath.isExpensive))
        work.async { [self] in
            turn = (model, mobileData)
            failures = 0
            arriving = [:]
            session.getAllTasks { [self] tasks in
                work.async { [self] in
                    guard turn?.model == model else { return }
                    // iOS may still be at it since the last time the app ran.
                    let prefix = "\(model.folder)/\(mobileData)/"
                    var running = Set<String>()
                    for t in tasks where t.state == .running || t.state == .suspended {
                        if let name = t.taskDescription, name.hasPrefix(prefix) { running.insert(name) } else { t.cancel() }
                    }
                    for part in parts(model) {
                        for i in missing(part, dir(model)) where !running.contains("\(prefix)\(part.name)/\(i)") { fetch(model, part, i) }
                    }
                    parts(model).forEach { join(model, $0) }
                    tell()
                }
            }
        }
    }

    private func fetch(_ model: SpeechModel, _ part: SpeechModel.Part, _ i: Int, after seconds: Double = 0) {
        guard let turn, let url = URL(string: "\(base)/\(model.folder)-\(part.name)") else { return }
        var request = URLRequest(url: url)
        request.allowsCellularAccess = turn.mobileData
        request.allowsExpensiveNetworkAccess = turn.mobileData
        let from = Int64(i) * piece
        request.setValue("bytes=\(from)-\(from + length(part, i) - 1)", forHTTPHeaderField: "Range")
        let task = session.downloadTask(with: request)
        task.taskDescription = "\(model.folder)/\(turn.mobileData)/\(part.name)/\(i)"
        task.countOfBytesClientExpectsToReceive = length(part, i)
        if seconds > 0 { task.earliestBeginDate = Date(timeIntervalSinceNow: seconds) }
        task.resume()
    }

    /// The part and the piece that a task fetches; nil when nobody wants it any more.
    private func subject(_ task: URLSessionTask) -> (SpeechModel, SpeechModel.Part, Int)? {
        guard let turn, let name = task.taskDescription?.split(separator: "/"), name.count == 4, name[0] == turn.model.folder, name[1] == "\(turn.mobileData)",
              let part = parts(turn.model).first(where: { $0.name == name[2] }), let i = Int(name[3]), i < pieces(part) else { return nil }
        return (turn.model, part, i)
    }

    /// Makes one file of the pieces that have arrived, as far as there is no gap; the last one makes it complete.
    private func join(_ model: SpeechModel, _ part: SpeechModel.Part) {
        let dir = dir(model), growing = growing(part, dir)
        guard turn?.model == model, !part.there(in: dir) else { return finishIfComplete(model) }
        do {
            var next = joined(part, dir)
            while next < pieces(part), file(part, next, dir).fileSize == length(part, next) {
                if next == 0, growing.fileSize == 0 {
                    try? FileManager.default.removeItem(at: growing)
                    try FileManager.default.moveItem(at: file(part, 0, dir), to: growing)
                } else {
                    let out = try FileHandle(forWritingTo: growing)
                    defer { try? out.close() }
                    try out.truncate(atOffset: UInt64(Int64(next) * piece))     // whatever an interrupted attempt left
                    try out.seekToEnd()
                    try out.write(contentsOf: Data(contentsOf: file(part, next, dir), options: .alwaysMapped))
                    try out.close()
                    try? FileManager.default.removeItem(at: file(part, next, dir))
                }
                next += 1
            }
            guard next == pieces(part) else { return }
            show(model, .checking)
            guard try SpeechModel.sha256(growing) == part.sha256 else {
                try? FileManager.default.removeItem(at: growing)
                return fail(model, Self.isDamaged)
            }
            try FileManager.default.moveItem(at: growing, to: dir.appendingPathComponent(part.name))
        } catch {
            Self.log.error("\(part.name): \(String(describing: error))")
            return fail(model, Self.noRoomNow)
        }
        toldAt = .distantPast
        tell()
        finishIfComplete(model)
    }

    private func finishIfComplete(_ model: SpeechModel) {
        guard turn?.model == model, parts(model).allSatisfy({ $0.there(in: dir(model)) }) else { return }
        turn = nil
        prefs.removeObject(forKey: Self.wanted)
        show(model, nil)
    }

    private func fail(_ model: SpeechModel, _ why: String) {
        turn = nil
        stopAll()
        prefs.removeObject(forKey: Self.wanted)
        prefs.set(why, forKey: Self.problem(model))
        show(model, nil)
    }

    private func stopAll() { session.getAllTasks { $0.forEach { $0.cancel() } } }

    /// Shows how far it is.
    private func tell() {
        guard let turn else { return }
        let total = parts(turn.model).reduce(0) { $0 + $1.size }
        let path = network.currentPath
        let waiting = path.status != .satisfied || !turn.mobileData && path.isExpensive || failures > 0
        show(turn.model, .loading(done: min(total, total - left(turn.model) + arriving.values.reduce(0, +)), total: total, waiting: waiting))
    }

    /// Nil when it is over. Late news about a download that nobody wants any more is ignored.
    private func show(_ model: SpeechModel, _ state: State?) {
        let set = { [self] in
            guard asked == model else { return }
            objectWillChange.send()
            now = state.map { (model, $0) }
            if state == nil { asked = nil }
        }
        if Thread.isMainThread { set() } else { DispatchQueue.main.async(execute: set) }
    }
}

extension ModelDownload: URLSessionDownloadDelegate {
    func urlSession(_ session: URLSession, downloadTask task: URLSessionDownloadTask, didWriteData new: Int64, totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        guard subject(task) != nil, let name = task.taskDescription else { return }
        arriving[name] = totalBytesWritten
        failures = 0
        if Date().timeIntervalSince(toldAt) > 0.5 {
            toldAt = Date()
            tell()
        }
    }

    func urlSession(_ session: URLSession, downloadTask task: URLSessionDownloadTask, didFinishDownloadingTo temporary: URL) {
        guard let (model, part, i) = subject(task), let code = (task.response as? HTTPURLResponse)?.statusCode else { return }
        // 200: the whole file although a piece was asked for, which is fine when the file is one piece.
        guard code == 206 || code == 200 && pieces(part) == 1, temporary.fileSize == length(part, i) else { return }
        let to = file(part, i, dir(model))
        try? FileManager.default.removeItem(at: to)
        do { try FileManager.default.moveItem(at: temporary, to: to) } catch { Self.log.error("\(part.name) \(i): \(String(describing: error))") }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if let name = task.taskDescription { arriving[name] = nil }
        let error = error as? URLError
        guard let (model, part, i) = subject(task), error?.code != .cancelled else { return }
        // It is there, perhaps joined to the file already together with the piece before it.
        if !missing(part, dir(model)).contains(i) { return join(model, part) }
        let code = (task.response as? HTTPURLResponse)?.statusCode ?? 0
        if [.cannotCreateFile, .cannotWriteToFile, .cannotMoveFile].contains(error?.code) || room() < 1 << 20 { return fail(model, Self.noRoomNow) }
        if error == nil, code < 500, code != 429, code != 416, code != 206 { return fail(model, "The download stopped (\(code)). Try again.") }
        // No network, or a server in trouble: later.
        failures += 1
        Self.log.info("\(part.name) \(i): HTTP \(code), \(error?.code.rawValue ?? 0), attempt \(self.failures)")
        if failures >= Self.attempts { return fail(model, "The download was stopped. Try again.") }
        fetch(model, part, i, after: retrySeconds * Double(min(failures, 10)))
        tell()
    }

    func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        DispatchQueue.main.async { [self] in
            finishEvents?()
            finishEvents = nil
        }
    }
}
