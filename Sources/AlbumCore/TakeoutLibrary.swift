import CryptoKit
import Foundation
import ImageIO

public enum TakeoutSource: Sendable {
    case folder(URL)
    case photos(URL)

    public var isPhotoFolder: Bool {
        if case .photos = self { return true }
        return false
    }
    case archives([URL])

    struct Entry: Sendable {
        let path: String
        let stamp: TakeoutFolder.Stamp?
        let load: @Sendable () throws -> Data

        init(path: String, stamp: TakeoutFolder.Stamp? = nil, load: @escaping @Sendable () throws -> Data) {
            self.path = path
            self.stamp = stamp
            self.load = load
        }
    }

    static let formats = Set(["jpeg","jpg","heif","heic","png","webp"])
    static func limit(_ ext: String) -> Int { ext == "json" ? 2_097_152 : 128 * 1_024 * 1_024 }

    func entries(skipping: inout Set<String>) throws -> [Entry] {
        switch self {
        case .archives(let parts): return try TakeoutZip.entries(parts)
        case .photos(let url):
            return try TakeoutFolder.entries(url, skipping: &skipping, plain: true)
        case .folder(let url):
            return try TakeoutFolder.entries(url, skipping: &skipping)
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
        public let trashed, archived, unlabelled, unreadable, skippedFiles, skippedFolders, invalidJSON: Int
    }
    public let totals: Totals
    private let files: [String:TakeoutSource.Entry]
    private let secret: Data
    private let snapshot: [String:TakeoutFolder.Stamp]
    private let skipped, skippedCards: Set<String>
    private let unsafeCopy, skippedArchive: Bool

    // Without readable bytes, an excluded copy could be any selected image.
    // Keep preview local, and evaluate against the final choices on every send.
    public var hasArchivedFiles: Bool { totals.archived > 0 || skippedArchive }

    public func transferIssue(for policy: Policy) -> TakeoutIssue? {
        if !skipped.isEmpty { return .skippedFolder }
        if unsafeCopy || (skippedArchive && !policy.includesArchived) { return .uncheckedCopy }
        if skippedCards.contains(where: { policy.effectiveRule($0) == .exclude }) { return .excludedCopy }
        if policy.scansPets && skippedCards.contains(where: { policy.takeoutKinds?[$0] == nil }) {
            return .skippedLabel
        }
        return nil
    }

    private let localZone: TimeZone

    private static func stamps(_ entries: [TakeoutSource.Entry]) throws -> [String:TakeoutFolder.Stamp] {
        var result = [String:TakeoutFolder.Stamp]()
        for entry in entries {
            if let stamp = entry.stamp, result.updateValue(stamp, forKey:entry.path) != nil {
                throw ImportProblem.changed
            }
        }
        return result
    }

    private static func archiveStamps(_ source: TakeoutSource) throws -> [String:TakeoutFolder.Stamp]? {
        guard case .archives(let parts) = source else { return nil }
        guard !parts.isEmpty, parts.count <= 1000 else { throw TakeoutArchiveIssue.parts }
        var result = [String:TakeoutFolder.Stamp]()
        for part in parts {
            try Task.checkCancellation()
            guard try result.updateValue(TakeoutFolder.zipStamp(part), forKey:part.path) == nil
            else { throw TakeoutArchiveIssue.parts }
        }
        return result
    }

    public func checkedCatalog(history: History) throws -> Catalog {
        var inaccessible = Set<String>()
        guard history.takeoutKey == secret, localZone == .current,
              history.takeoutZone == nil || history.takeoutZone == zone.identifier,
              try (Self.archiveStamps(source) ?? Self.stamps(source.entries(skipping: &inaccessible))) == snapshot,
              inaccessible == skipped else { throw ImportProblem.changed }
        if let issue = transferIssue(for: history.policy) { throw issue }
        return catalog
    }

    static func screenshot(_ path: String) -> Bool {
        let name = (path as NSString).lastPathComponent
        return name.range(of: #"^(?:screen[ _-]?shot|screen[ _-]?capture|знімок екрана|скриншот)"#,
                          options: [.regularExpression, .caseInsensitive]) != nil
    }

    private static func key(_ bytes: Data, _ secret: Data) -> String {
        HMAC<SHA256>.authenticationCode(for: bytes, using: SymmetricKey(data: secret))
            .map { String(format: "%02x", $0) }.joined()
    }

    public static func read(_ source: TakeoutSource, history: History, zone: TimeZone = .current,
                            progress: @Sendable (Int, Int) -> Void = { _,_ in }) throws -> Self {
        guard let secret = history.takeoutKey, source.isPhotoFolder == history.isPhotoFolder else { throw ImportProblem.changed }
        guard !history.unfinished || history.takeoutZone == zone.identifier else { throw TakeoutIssue.zone }
        var entries = [TakeoutSource.Entry](), sidecars = [Takeout.Sidecar]()
        let before = try archiveStamps(source)
        var inaccessible = Set<String>()
        let listing = try source.entries(skipping: &inaccessible)
        let snapshot = try before ?? stamps(listing)
        var used = 0, skipped = 0, invalid = 0
        for item in listing.sorted(by: { $0.path < $1.path }) {
            try Task.checkCancellation()
            if item.path.lowercased().hasSuffix(".json") {
                let data = try item.load()
                used += data.count
                guard used <= 256 * 1024 * 1024 else { throw TakeoutIssue.tooLarge }
                let sidecar = Takeout.Sidecar(path: item.path, bytes: data)
                if sidecar.invalid { invalid += 1 }
                sidecars.append(sidecar)
            } else { entries.append(item) }
        }
        let index = Takeout(paths: entries.map(\.path), sidecars: sidecars)
        let photosFolder: Bool
        if case .folder(let url) = source {
            photosFolder = TakeoutFolder.folders.contains(url.lastPathComponent.lowercased())
        } else { photosFolder = false }
        if before != nil {
            // Other albums in the same archive can have unlabelled copies.
            guard entries.contains(where: {
                TakeoutFolder.inPhotos($0.path, archive: true) || index.match($0.path).match != "missing"
            }) else { throw TakeoutIssue.layout }
        } else if !photosFolder && !source.isPhotoFolder {
            // In a renamed album only open images from directories with a
            // plausible sidecar. A settings.json file is not a photo label.
            var matched = Set<String>()
            for entry in entries {
                try Task.checkCancellation()
                let dir = (entry.path as NSString).deletingLastPathComponent
                if !matched.contains(dir), index.match(entry.path).match != "missing" { matched.insert(dir) }
            }
            entries = entries.filter {
                TakeoutFolder.inPhotos($0.path)
                    || matched.contains(($0.path as NSString).deletingLastPathComponent)
            }
            guard !entries.isEmpty else { throw TakeoutIssue.layout }
        }
        var files = [String:TakeoutSource.Entry](), names = [String:Person]()
        var shots = [String:Shot](), archived = Set<String>(), conflicts = Set<String>()
        var unreliable = Set<String>(), skippedCards = Set<String>()
        var unsafeCopy = false, skippedArchive = false
        func cardID(_ label: String) -> String {
            key(Data(label.precomposedStringWithCanonicalMapping.lowercased().utf8), secret)
        }
        let clock = DateFormatter()
        clock.locale = Locale(identifier: "en_US_POSIX")
        clock.calendar = Calendar(identifier: .gregorian)
        clock.dateFormat = "yyyy:MM:dd HH:mm:ss"
        let localZone = TimeZone.current
        clock.timeZone = localZone
        let trip = clock.copy() as! DateFormatter
        trip.timeZone = zone
        let wire = ISO8601DateFormatter()
        wire.timeZone = zone
        for (i, entry) in entries.enumerated() {
            try Task.checkCancellation()
            if i.isMultiple(of: 10) { progress(i,entries.count) }
            try autoreleasepool {
                let data = try entry.load()
                let meta = index.match(entry.path)
                if source.isPhotoFolder {
                    guard !data.isEmpty, let image = CGImageSourceCreateWithData(data as CFData, nil),
                          CGImageSourceGetCount(image) > 0 else { skipped += 1; return }
                }
                guard !data.isEmpty else {
                    skipped += 1
                    if meta.match != "matched" || meta.trashed == true || screenshot(entry.path) {
                        unsafeCopy = true
                    } else {
                        for label in meta.people {
                            let card = cardID(label)
                            names[card] = Person(id:card, name:label)
                            skippedCards.insert(card)
                        }
                    }
                    if meta.archived == true { skippedArchive = true }
                    return
                }
                let id = key(data, secret)
                var item = shots[id] ?? Shot(id: id, cards: [])
                var taken = cameraTime(data, formatter: clock)
                var timestamp: String?
                if taken == nil, let instant = meta.taken {
                    // Date filters use the Mac calendar. In a local clock gap
                    // keep the trip day for preview and the exact instant for upload.
                    let wall = trip.string(from: instant)
                    taken = clock.date(from: wall) ?? clock.date(from: String(wall.prefix(10)) + " 12:00:00")
                    timestamp = wire.string(from: instant)
                }
                if let prior = item.date, let taken, prior != taken { conflicts.insert(id) }
                if let previous = item.takeoutTimestamp, let timestamp, previous != timestamp { conflicts.insert(id) }
                if item.date == nil {
                    item.date = taken
                    item.takeoutTimestamp = timestamp
                }
                // The source id already changes with the bytes. File mtimes are not revisions.
                item.revision = Date(timeIntervalSince1970: 0)
                if !source.isPhotoFolder && meta.match != "matched" { unreliable.insert(id) }
                item.needsReview = conflicts.contains(id) || unreliable.contains(id)
                item.screenshot = item.screenshot || screenshot(entry.path)
                item.googleLabels = !source.isPhotoFolder
                item.fileSource = true
                item.hidden = item.hidden || meta.trashed == true
                item.favorite = item.favorite || meta.favorite == true
                if meta.archived == true { item.archived = true; archived.insert(id) }
                if let point = meta.location?.split(separator:",").compactMap({ Double($0) }), point.count == 2 {
                    item.location = item.location ?? Coordinates(latitude: point[0], longitude: point[1])
                }
                for label in meta.people {
                    let card = cardID(label)
                    names[card] = Person(id: card, name: label)
                    item.cards.insert(card)
                }
                shots[id] = item
                files[id] = entry
            }
        }
        progress(entries.count, entries.count)
        guard try archiveStamps(source) == before else { throw ImportProblem.changed }
        guard !shots.isEmpty else {
            if source.isPhotoFolder { throw TransferError.emptyFolder }
            throw TakeoutIssue.layout
        }
        let sorted = shots.values.sorted {
            if $0.date == $1.date { return $0.id < $1.id }
            return ($0.date ?? .distantPast) > ($1.date ?? .distantPast)
        }
        let visible = sorted.reduce(into: Set<String>()) { if !$1.hidden { $0.formUnion($1.cards) } }
        let people = names.values.filter { visible.contains($0.id) || skippedCards.contains($0.id) }
            .sorted { ($0.name,$0.id) < ($1.name,$1.id) }
        // A trash mark on any exact copy vetoes even a stale thumbnail or file request.
        for shot in sorted where shot.hidden { files.removeValue(forKey: shot.id) }
        let visibleShots = sorted.filter { !$0.hidden }
        let totals = Totals(trashed: sorted.count - visibleShots.count,
                            archived: visibleShots.filter { archived.contains($0.id) }.count,
                            unlabelled: visibleShots.filter { $0.cards.isEmpty }.count,
                            unreadable: visibleShots.filter { unreliable.contains($0.id) }.count,
                            skippedFiles: skipped, skippedFolders: inaccessible.count, invalidJSON: invalid)
        return Self(catalog: Catalog(people: people, shots: sorted), source: source, zone: zone,
                    archived: archived, copies: entries.count - skipped - sorted.count, conflicts: conflicts.count,
                    totals: totals, files: files, secret: secret, snapshot: snapshot, skipped: inaccessible,
                    skippedCards: skippedCards, unsafeCopy: unsafeCopy, skippedArchive: skippedArchive, localZone: localZone)
    }

    private static func cameraTime(_ bytes: Data, formatter: DateFormatter) -> Date? {
        if let source = CGImageSourceCreateWithData(bytes as CFData, nil),
           let fields = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String:Any],
           let exif = fields[kCGImagePropertyExifDictionary as String] as? [String:Any],
           let text = exif[kCGImagePropertyExifDateTimeOriginal as String] as? String,
           let date = formatter.date(from: text) { return date }
        return nil
    }

    public func thumbnail(_ id: String, size: Int, includingArchived: Bool = false) throws -> CGImage? {
        guard includingArchived || !archived.contains(id), let file = files[id] else { throw ImportProblem.changed }
        let bytes = try file.load()
        guard Self.key(bytes, secret) == id,
              let source = CGImageSourceCreateWithData(bytes as CFData, nil) else { return nil }
        return CGImageSourceCreateThumbnailAtIndex(source, 0, [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: size
        ] as CFDictionary)
    }

    public func image(_ shot: Shot, includingArchived: Bool = false) throws -> CurrentFile {
        guard !shot.hidden, includingArchived || !archived.contains(shot.id),
              let file = files[shot.id] else { throw ImportProblem.changed }
        let bytes = try file.load()
        guard Self.key(bytes, secret) == shot.id else { throw ImportProblem.changed }
        guard let source = CGImageSourceCreateWithData(bytes as CFData, nil),
              let type = CGImageSourceGetType(source) else { throw ImportProblem.noImage }
        return try CurrentFile(bytes: bytes, type: type as String)
    }
}
