import Foundation

/// One thread that does one thing after the other. (Python needs a bigger stack than a dispatch queue gives.)
final class Worker: @unchecked Sendable {
    private let changed = NSCondition()
    private var jobs: [() -> Void] = []

    init(_ name: String) {
        let thread = Thread { [self] in while true { autoreleasepool { next()() } } }
        thread.name = name
        thread.stackSize = 16 << 20
        thread.qualityOfService = .userInitiated
        thread.start()
    }

    func run(_ job: @escaping () -> Void) {
        changed.lock()
        jobs.append(job)
        changed.signal()
        changed.unlock()
    }

    private func next() -> () -> Void {
        changed.lock()
        defer { changed.unlock() }
        while jobs.isEmpty { changed.wait() }
        return jobs.removeFirst()
    }
}
