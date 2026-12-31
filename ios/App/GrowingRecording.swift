import Foundation

/// A recording while it grows. The microphone adds to it on its own thread, the engine reads it on another.
final class GrowingRecording: Recording, @unchecked Sendable {
    static let rate = 16_000
    let handsfree: Bool
    /// How the text before this one was delivered (`last_insert` in docs/API.md); nil before the first.
    let lastInsert: String?
    private let lock = NSLock()
    private var pcm = Data(capacity: 320_000)
    private var closed = false

    init(handsfree: Bool = false, lastInsert: String? = nil) { (self.handsfree, self.lastInsert) = (handsfree, lastInsert) }

    var seconds: Double { lock.withLock { Double(pcm.count / 2) / Double(Self.rate) } }

    func add(_ samples: UnsafeBufferPointer<Int16>) {
        lock.withLock { if !closed { pcm.append(samples) } }      // iPhones are little-endian
    }

    /// Nothing more is added after this, not even by a microphone that answers late.
    func close() { lock.withLock { closed = true } }

    func since(_ first: Int) -> Data {
        lock.withLock { first * 2 >= pcm.count ? Data() : pcm.subdata(in: first * 2 ..< pcm.count) }
    }
}
