import Foundation
import Security

/// The token of the PC. Readable while the phone is locked, because a dictation may go on then; never in a backup.
struct Keychain {
    var service = "tech.datafying.localflow.token"

    private var query: [CFString: Any] { [kSecClass: kSecClassGenericPassword, kSecAttrService: service, kSecAttrAccount: "pc"] }

    func read() -> String {
        var found: CFTypeRef?
        let ask = query.merging([kSecReturnData: true, kSecMatchLimit: kSecMatchLimitOne]) { $1 }
        guard SecItemCopyMatching(ask as CFDictionary, &found) == errSecSuccess, let data = found as? Data else { return "" }
        return String(decoding: data, as: UTF8.self)
    }

    @discardableResult
    func write(_ value: String) -> Bool {
        SecItemDelete(query as CFDictionary)
        if value.isEmpty { return true }
        let item = query.merging([kSecValueData: Data(value.utf8), kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]) { $1 }
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
    }
}
