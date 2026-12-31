import Foundation

/// The PC's own Python files in this process: the text rules and writing while somebody still speaks.
enum Rules {
    struct Failure: Error { let why: String }

    /// What Python uses at the moment. One model and any number of recordings.
    private static let lock = NSLock()
    private static var recognizer: Recognizer?
    private static var recordings: [Int64: Recording] = [:]

    static func use(_ new: Recognizer?) { lock.withLock { recognizer = new } }
    static func know(_ recording: Recording?, as number: Int64) { lock.withLock { recordings[number] = recording } }

    static let folder = Bundle.main.bundleURL.appendingPathComponent("python", isDirectory: true)

    private static let problem: String? = {
        let host = RulesHost(
            transcribe: { samples, count in
                pthread_set_qos_class_self_np(QOS_CLASS_USER_INITIATED, 0)
                guard let heard = lock.withLock({ recognizer })?.transcribe(samples, Int(count)) else { return nil }
                var answer: [String: Any] = ["text": heard.text]
                answer["starts"] = heard.starts
                guard let json = try? JSONSerialization.data(withJSONObject: answer) else { return nil }
                return strdup(String(decoding: json, as: UTF8.self))
            },
            voice: { samples, frames, out in
                lock.withLock({ recognizer })?.voice(samples, frames: Int(frames), into: out) ?? false
            },
            since: { recording, first, bytes in
                guard let some = lock.withLock({ recordings[recording] })?.since(Int(first)), !some.isEmpty,
                      let copy = malloc(some.count) else { return nil }
                some.copyBytes(to: copy.assumingMemoryBound(to: UInt8.self), count: some.count)
                bytes.pointee = some.count
                return copy
            })
        guard let why = rules_start(Bundle.main.executablePath ?? "", folder.path, host) else { return nil }
        defer { free(why) }
        return String(cString: why)
    }()

    /// A function of `iphone.py`. Only from a `Worker`.
    @discardableResult
    static func call(_ function: String, _ arguments: [Any]) throws -> String {
        if let problem { throw Failure(why: problem) }
        let json = String(decoding: try JSONSerialization.data(withJSONObject: arguments), as: UTF8.self)
        var error: UnsafeMutablePointer<CChar>?
        guard let answer = rules_call(function, json, &error) else {
            defer { free(error) }
            throw Failure(why: error.map { String(cString: $0) } ?? "no answer")
        }
        defer { free(answer) }
        return String(cString: answer)
    }
}
