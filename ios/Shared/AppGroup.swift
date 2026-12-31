import Foundation

/// The App Group that the app, the keyboard and the widget share. Tools that sign the app again for another
/// Apple ID give it another name, so it is looked up when the program starts.
enum AppGroup {
    /// Nil when the app was signed without one.
    static let id: String? = candidates(in: bundles).first { folder(of: $0) != nil }

    static var folder: URL? { id.flatMap(folder(of:)) }

    static let defaults: UserDefaults? = id.flatMap { UserDefaults(suiteName: $0) }

    /// What to tell the user when the keyboard and the app have no way to reach each other.
    static let missing = "This copy of LocalFlow was signed without its App Group, so its keyboard cannot reach the app. Install it again and keep “App Groups” switched on"

    private static func folder(of id: String) -> URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: id)
    }

    /// This bundle, and for an extension also the app around it (LocalFlow.app/PlugIns/Keyboard.appex).
    private static var bundles: [URL] {
        let own = Bundle.main.bundleURL
        guard own.pathExtension == "appex" else { return [own] }
        return [own, own.deletingLastPathComponent().deletingLastPathComponent()]
    }

    static func candidates(in bundles: [URL]) -> [String] {
        var found: [String] = []
        for bundle in bundles {
            let info = NSDictionary(contentsOf: bundle.appendingPathComponent("Info.plist")) as? [String: Any] ?? [:]
            let profile = try? Data(contentsOf: bundle.appendingPathComponent("embedded.mobileprovision"))
            for id in candidates(info: info, profile: profile) where !found.contains(id) { found.append(id) }
        }
        return found
    }

    /// The names to try, the most likely one first. The order depends on the names only, so that the app and
    /// its keyboard end up with the same one.
    static func candidates(info: [String: Any], profile: Data?) -> [String] {
        let own = info["LocalFlowGroup"] as? String
        let renamed = info["ALTAppGroups"] as? [String] ?? []
        let signed = profile.map(groups(inProfile:)) ?? []
        func ours(_ ids: [String]) -> [String] { ids.filter { $0.lowercased().contains("localflow") }.sorted() }
        var all = ours(renamed) + ours(signed)
        if let own, !own.isEmpty { all.append(own) }
        all += renamed.sorted() + signed.sorted()
        var seen = Set<String>()
        return all.filter { seen.insert($0).inserted }
    }

    /// The groups in embedded.mobileprovision: a signed envelope with a property list in it.
    static func groups(inProfile data: Data) -> [String] {
        guard let from = data.range(of: Data("<?xml".utf8)),
              let to = data.range(of: Data("</plist>".utf8), in: from.lowerBound..<data.endIndex),
              let list = try? PropertyListSerialization.propertyList(from: data.subdata(in: from.lowerBound..<to.upperBound), format: nil),
              let rights = (list as? [String: Any])?["Entitlements"] as? [String: Any]
        else { return [] }
        return rights["com.apple.security.application-groups"] as? [String] ?? []
    }
}
