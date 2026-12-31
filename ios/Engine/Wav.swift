import Foundation

/// A WAV file around raw little-endian 16-bit samples of one channel.
enum Wav {
    static let rate = 16_000

    static func build(_ pcm: Data) -> Data {
        var out = Data(capacity: 44 + pcm.count)
        func put<T: FixedWidthInteger>(_ v: T) { withUnsafeBytes(of: v.littleEndian) { out.append(contentsOf: $0) } }
        out.append(contentsOf: Array("RIFF".utf8))
        put(UInt32(36 + pcm.count))
        out.append(contentsOf: Array("WAVEfmt ".utf8))
        put(UInt32(16))                      // size of this part
        put(UInt16(1))                       // plain samples
        put(UInt16(1))                       // channels
        put(UInt32(rate))
        put(UInt32(rate * 2))                // bytes per second
        put(UInt16(2))                       // bytes per sample
        put(UInt16(16))
        out.append(contentsOf: Array("data".utf8))
        put(UInt32(pcm.count))
        out.append(pcm)
        return out
    }
}
