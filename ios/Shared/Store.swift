import Foundation
import Security

/// Where the letters between the app and its keyboard lie. Every call may come from any process at any time.
protocol Store: AnyObject {
    func put(_ data: Data, as name: String)
    func get(_ name: String) -> Data?
    func names() -> [String]
    /// True for the one caller that really removed it, so a letter can be claimed only once.
    @discardableResult func remove(_ name: String) -> Bool
    /// The shortest useful time between two writes of the loudness.
    var pace: TimeInterval { get }
}

enum Stores {
    /// Files in the App Group. Where a signing tool has dropped the group, the keychain, which app and
    /// extensions then have in common. Nil when neither works.
    static let shared: Store? = {
        if let folder = AppGroup.folder, let files = FileStore(folder.appendingPathComponent("Library/Caches/mailbox")) { return files }
        let keychain = KeychainStore()
        return keychain.works() ? keychain : nil
    }()
}

/// One small file for each letter. A file appears complete or not at all.
final class FileStore: Store {
    private let folder: URL
    let pace = 0.05

    init?(_ folder: URL) {
        self.folder = folder
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        } catch {
            return nil
        }
    }

    private func path(_ name: String) -> URL { folder.appendingPathComponent(name + ".json") }

    func put(_ data: Data, as name: String) {
        try? data.write(to: path(name), options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }

    func get(_ name: String) -> Data? { try? Data(contentsOf: path(name)) }

    func names() -> [String] {
        ((try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? [])
            .filter { $0.hasSuffix(".json") }.map { String($0.dropLast(5)) }.sorted()
    }

    /// Two processes that delete a file at the same moment can both be told that it was them. So one at a time.
    func remove(_ name: String) -> Bool {
        let lock = open(folder.appendingPathComponent("lock").path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
        guard lock >= 0, flock(lock, LOCK_EX) == 0 else {
            if lock >= 0 { close(lock) }
            return false
        }
        defer { close(lock) }                                  // which also unlocks it
        return unlink(path(name).path) == 0
    }
}

/// Generic passwords in the access group that this program was signed with, whichever that is.
final class KeychainStore: Store {
    private let service: String
    let pace = 0.3

    init(service: String = "LocalFlow mailbox") { self.service = service }

    private func query(_ name: String?) -> [CFString: Any] {
        var q: [CFString: Any] = [kSecClass: kSecClassGenericPassword, kSecAttrService: service]
        if let name { q[kSecAttrAccount] = name }
        return q
    }

    func put(_ data: Data, as name: String) { write(data, name) }

    @discardableResult private func write(_ data: Data, _ name: String) -> OSStatus {
        let change: [CFString: Any] = [kSecValueData: data]
        let done = SecItemUpdate(query(name) as CFDictionary, change as CFDictionary)
        guard done == errSecItemNotFound else { return done }
        var item = query(name)
        item[kSecValueData] = data
        item[kSecAttrAccessible] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        return SecItemAdd(item as CFDictionary, nil)
    }

    func get(_ name: String) -> Data? {
        var q = query(name)
        q[kSecReturnData] = true
        var out: CFTypeRef?
        return SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess ? out as? Data : nil
    }

    func names() -> [String] {
        var q = query(nil)
        q[kSecReturnAttributes] = true
        q[kSecMatchLimit] = kSecMatchLimitAll
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let items = out as? [[CFString: Any]] else { return [] }
        return items.compactMap { $0[kSecAttrAccount] as? String }.sorted()
    }

    func remove(_ name: String) -> Bool { SecItemDelete(query(name) as CFDictionary) == errSecSuccess }

    func works() -> Bool {
        let name = "probe-" + UUID().uuidString
        defer { remove(name) }
        return write(Data([1]), name) == errSecSuccess && get(name) == Data([1])
    }
}
