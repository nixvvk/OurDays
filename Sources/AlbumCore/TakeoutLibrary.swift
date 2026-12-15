import CryptoKit
import Foundation
import ImageIO

public enum TakeoutSource: Sendable {
    case folder(URL)

    struct Entry: Sendable {
        let path: String
        let load: @Sendable () throws -> Data
    }

    static let formats = Set(["jpeg","jpg","heif","heic","png","webp"])
    static func limit(_ ext: String) -> Int { ext == "json" ? 2_097_152 : 128 * 1_024 * 1_024 }

    func entries() throws -> [Entry] {
        switch self {
        case .folder(let url):
            let root = url.standardizedFileURL.resolvingSymlinksInPath()
            let fm = FileManager.default
            var entries = [Entry]()
            var dirs = [root]
            while let dir = dirs.popLast() {
                try Task.checkCancellation()
                guard dir.resolvingSymlinksInPath().path == dir.path else { throw ImportProblem.changed }
                for entry in try fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: [.isSymbolicLinkKey,
                        .isDirectoryKey, .isRegularFileKey, .fileSizeKey], options: .skipsHiddenFiles) {
                    let file = dir.appendingPathComponent(entry.lastPathComponent)
                    let info = try entry.resourceValues(forKeys: [.isSymbolicLinkKey,.isDirectoryKey,.isRegularFileKey,.fileSizeKey])
                    if info.isSymbolicLink == true { continue }
                    if info.isDirectory == true { dirs.append(file); continue }
                    let ext = file.pathExtension.lowercased()
                    guard info.isRegularFile == true, ext == "json" || Self.formats.contains(ext) else { continue }
                    let path = String(file.path.dropFirst(root.path.count+1))
                    let size = info.fileSize
                    entries.append(Entry(path: path) {
                        guard file.resolvingSymlinksInPath().path == file.path,
                              file.path.hasPrefix(root.path + "/"),
                              let count = size, count <= Self.limit(ext) else { throw ImportProblem.changed }
                        let handle = try FileHandle(forReadingFrom: file)
                        defer { try? handle.close() }
                        guard let data = try handle.read(upToCount: count+1), data.count == count else {
                            throw ImportProblem.changed
                        }
                        return data
                    })
                }
            }
            return entries
        }
    }
}

public struct TakeoutLibrary: Sendable {
    public let catalog: Catalog
    public let source: TakeoutSource
    public let zone: TimeZone
    public let archived: Set<String>
    public let copies, conflicts: Int
    public struct Totals: Sendable {
        public let trashed, archived, unlabelled, unreadable: Int
    }
    public let totals: Totals
    private let files: [String:TakeoutSource.Entry]
    private let secret: Data

    private static func key(_ bytes: Data, _ secret: Data) -> String {
        HMAC<SHA256>.authenticationCode(for: bytes, using: SymmetricKey(data: secret))
            .map { String(format: "%02x", $0) }.joined()
    }

    public static func read(_ source: TakeoutSource, history: History, zone: TimeZone = .current,
                            progress: @Sendable (Int, Int) -> Void = { _,_ in }) throws -> Self {
        guard let secret = history.takeoutKey else { throw ImportProblem.changed }
        var entries = [TakeoutSource.Entry](), sidecars = [Takeout.Sidecar]()
        for item in try source.entries().sorted(by: { $0.path < $1.path }) {
            try Task.checkCancellation()
            if item.path.lowercased().hasSuffix(".json") {
                sidecars.append(.init(path: item.path, bytes: try item.load()))
            } else { entries.append(item) }
        }
        let index = Takeout(paths: entries.map(\.path), sidecars: sidecars)
        var files = [String:TakeoutSource.Entry](), names = [String:Person]()
        var shots = [String:Shot](), archived = Set<String>(), conflicts = Set<String>()
        var unreliable = Set<String>()
        let clock = DateFormatter()
        clock.locale = Locale(identifier: "en_US_POSIX")
        clock.calendar = Calendar(identifier: .gregorian)
        clock.dateFormat = "yyyy:MM:dd HH:mm:ss"
        clock.timeZone = .current
        let trip = clock.copy() as! DateFormatter
        trip.timeZone = zone
        for (i, entry) in entries.enumerated() {
            try Task.checkCancellation()
            if i.isMultiple(of: 10) { progress(i,entries.count) }
            try autoreleasepool {
                let data = try entry.load()
                let id = key(data, secret)
                let meta = index.match(entry.path)
                var item = shots[id] ?? Shot(id: id, cards: [])
                let taken = localTime(data, fallback: meta.taken, formatter: clock, trip: trip)
                if let prior = item.date, let taken, prior != taken { conflicts.insert(id) }
                item.date = item.date ?? taken
                // The source id already changes with the bytes. File mtimes are not revisions.
                item.revision = Date(timeIntervalSince1970: 0)
                if meta.match == "ambiguous" || meta.match == "invalid" { unreliable.insert(id) }
                if unreliable.contains(id) && (!item.cards.isEmpty || !meta.people.isEmpty) {
                    // A valid sidecar on a second copy cannot override an unresolved restriction.
                    conflicts.insert(id)
                }
                item.needsReview = conflicts.contains(id)
                item.hidden = item.hidden || meta.trashed == true
                item.favorite = item.favorite || meta.favorite == true
                if meta.archived == true { archived.insert(id) }
                if let point = meta.location?.split(separator:",").compactMap({ Double($0) }), point.count == 2 {
                    item.location = item.location ?? Coordinates(latitude: point[0], longitude: point[1])
                }
                for label in meta.people {
                    let card = key(Data(label.precomposedStringWithCanonicalMapping.lowercased().utf8), secret)
                    names[card] = Person(id: card, name: label)
                    item.cards.insert(card)
                }
                shots[id] = item
                files[id] = entry
            }
        }
        progress(entries.count, entries.count)
        guard !shots.isEmpty else { throw ImportProblem.unavailable }
        let sorted = shots.values.sorted {
            if $0.date == $1.date { return $0.id < $1.id }
            return ($0.date ?? .distantPast) > ($1.date ?? .distantPast)
        }
        let visible = sorted.reduce(into: Set<String>()) { if !$1.hidden { $0.formUnion($1.cards) } }
        let people = names.values.filter { visible.contains($0.id) }
            .sorted { ($0.name,$0.id) < ($1.name,$1.id) }
        let visibleShots = sorted.filter { !$0.hidden }
        let totals = Totals(trashed: sorted.count - visibleShots.count,
                            archived: visibleShots.filter { archived.contains($0.id) }.count,
                            unlabelled: visibleShots.filter { $0.cards.isEmpty }.count,
                            unreadable: visibleShots.filter { $0.cards.isEmpty && unreliable.contains($0.id) }.count)
        return Self(catalog: Catalog(people: people, shots: sorted), source: source, zone: zone,
                    archived: archived, copies: entries.count - sorted.count, conflicts: conflicts.count,
                    totals: totals, files: files, secret: secret)
    }

    /// Embedded capture dates are camera wall times. For a Takeout instant, use the chosen zone.
    private static func localTime(_ bytes: Data, fallback: Date?, formatter: DateFormatter, trip: DateFormatter) -> Date? {
        if let source = CGImageSourceCreateWithData(bytes as CFData, nil),
           let fields = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String:Any],
           let exif = fields[kCGImagePropertyExifDictionary as String] as? [String:Any],
           let text = exif[kCGImagePropertyExifDateTimeOriginal as String] as? String,
           let date = formatter.date(from: text) { return date }
        guard let fallback else { return nil }
        return formatter.date(from: trip.string(from: fallback))
    }

    public func thumbnail(_ id: String, size: Int) throws -> CGImage? {
        guard let file = files[id] else { throw ImportProblem.changed }
        let bytes = try file.load()
        guard Self.key(bytes, secret) == id,
              let source = CGImageSourceCreateWithData(bytes as CFData, nil) else { return nil }
        return CGImageSourceCreateThumbnailAtIndex(source, 0, [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: size
        ] as CFDictionary)
    }

    public func image(_ shot: Shot) throws -> CurrentFile {
        guard let file = files[shot.id] else { throw ImportProblem.changed }
        let bytes = try file.load()
        guard Self.key(bytes, secret) == shot.id else { throw ImportProblem.changed }
        guard let source = CGImageSourceCreateWithData(bytes as CFData, nil),
              let type = CGImageSourceGetType(source) else { throw ImportProblem.noImage }
        return try CurrentFile(bytes: bytes, type: type as String)
    }
}
