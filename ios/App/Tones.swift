import AVFAudio

/// Short tones for the start and the end of a dictation, off unless the user wants them.
@MainActor
final class Tones {
    private var players: [Coordinator.Cue: AVAudioPlayer] = [:]

    func play(_ cue: Coordinator.Cue) {
        if players[cue] == nil { players[cue] = try? AVAudioPlayer(data: Self.wav(Self.notes(cue))) }
        players[cue]?.volume = 0.4
        players[cue]?.play()
    }

    private static func notes(_ cue: Coordinator.Cue) -> [Double] {
        switch cue {
        case .hold: [660]
        case .handsfree: [660, 0, 660]
        case .sent: [660, 880]
        case .failed: [440, 0, 330]
        }
    }

    /// A note of 60 ms for each frequency; 0 is a pause.
    static func wav(_ notes: [Double]) -> Data {
        let rate = 22_050.0, length = Int(rate * 0.06)
        let samples = notes.flatMap { note in
            (0 ..< length).map { i -> Int16 in
                let edge = min(1, Double(min(i, length - i)) / (rate * 0.006))       // no click at the ends
                return Int16(12_000 * edge * sin(2 * .pi * note * Double(i) / rate))
            }
        }
        var data = Data()
        func put<T: FixedWidthInteger>(_ value: T) { withUnsafeBytes(of: value.littleEndian) { data.append(contentsOf: $0) } }
        data.append(Data("RIFF".utf8)); put(UInt32(36 + samples.count * 2)); data.append(Data("WAVEfmt ".utf8))
        put(UInt32(16)); put(UInt16(1)); put(UInt16(1)); put(UInt32(rate)); put(UInt32(rate) * 2); put(UInt16(2)); put(UInt16(16))
        data.append(Data("data".utf8)); put(UInt32(samples.count * 2)); samples.forEach { put($0) }
        return data
    }
}
