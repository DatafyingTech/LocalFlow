import Foundation

final class Census {
    static var all: [String: Int] = [:]
    private let name: String
    init(_ name: String) { self.name = name; Self.all[name, default: 0] += 1 }
    deinit { Self.all[name, default: 0] -= 1 }
    static var line: String { all.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }.joined(separator: " ") }
}
