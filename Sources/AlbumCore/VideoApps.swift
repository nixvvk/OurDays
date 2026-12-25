import Foundation

/// The app that a video came from, so that a family can leave out, for example, everything from WhatsApp.
/// It stays on this Mac: the album never hears of it.
public enum VideoApp {
    /// Stands for the videos of which nothing says where they came from.
    public static let unknown = ""

    /// WhatsApp names its files itself: "VID-20260101-WA0001.mp4" on a phone and "WhatsApp Video 2026-01-01 at …" on a
    /// computer. A file that somebody renamed says nothing. The Windows app has the same rule (`Fixtures/VideoApps.json`).
    public static func named(_ file: String) -> String? {
        let own = #"^VID[-_][0-9]{8}[-_]WA[0-9]{4}|(^|[^\p{L}\p{N}])WhatsApp[^\p{L}\p{N}].*[0-9]{4}"#
        return file.range(of: own, options: [.regularExpression, .caseInsensitive]) == nil ? nil : "WhatsApp"
    }

    /// Normalizes the app name and bundle ID stored by Apple Photos in `ZADDITIONALASSETATTRIBUTES`.
    /// Combines known variants of the same messenger (for example WhatsApp and WhatsApp Business) into one label.
    public static func fromPhotos(displayName: String?, bundleID: String?) -> String? {
        let name = displayName?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let bundle = bundleID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let lowBundle = bundle.lowercased()
        let lowName = name.lowercased()

        if lowBundle.hasPrefix("net.whatsapp.") || lowBundle == "desktop.whatsapp" ||
            lowName == "whatsapp" || lowName.hasPrefix("whatsapp ") {
            return "WhatsApp"
        }
        if lowBundle == "ph.telegra.telegraph" || lowBundle.hasPrefix("ru.keepcoder.telegram") ||
            lowBundle.hasPrefix("org.telegram.") || lowName == "telegram" || lowName.hasPrefix("telegram ") {
            return "Telegram"
        }
        if lowBundle.hasPrefix("org.whispersystems.signal") || lowName == "signal" { return "Signal" }
        if lowBundle.hasPrefix("com.viber") || lowName == "viber" { return "Viber" }
        if lowBundle == "com.burbn.instagram" || lowName == "instagram" { return "Instagram" }
        if lowBundle == "com.facebook.messenger" || lowName == "messenger" { return "Messenger" }
        if lowBundle == "com.apple.camera" { return name.isEmpty ? "Camera" : name }
        if lowBundle == "com.apple.mobilesms" { return name.isEmpty ? "Messages" : name }
        if lowBundle == "com.apple.mobilesafari" || lowBundle == "com.apple.safari" { return name.isEmpty ? "Safari" : name }
        if !name.isEmpty { return name }
        guard !bundle.isEmpty else { return nil }
        let tail = bundle.split(separator: ".").last.map(String.init) ?? ""
        return tail.isEmpty ? nil : tail
    }

    public struct Line: Identifiable, Equatable, Sendable {
        public let app: String      // `unknown` for the last line
        public let count: Int
        public var id: String { app }
    }

    /// One line for each app, the ones without an app last. Empty when that would tell nothing: no app is known, and
    /// none of these videos stays out for its app.
    static func lines(_ clips: [Clip], leftOut: Set<String>) -> [Line] {
        let counts = Dictionary(grouping: clips) { $0.app ?? unknown }.mapValues(\.count)
        guard counts.keys.contains(where: { $0 != unknown || leftOut.contains($0) }) else { return [] }
        return counts.map { Line(app: $0.key, count: $0.value) }
            .sorted { ($0.app == unknown ? 1 : 0, $0.app) < ($1.app == unknown ? 1 : 0, $1.app) }
    }
}
