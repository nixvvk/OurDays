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

    struct Hint: Hashable, Sendable {
        let crc: Int
        let size: Int
    }

    struct StreamBuffers {
        var raw: [UInt8]
        var out: [UInt8]
        init(chunkSize: Int = 65_536) {
            raw = [UInt8](repeating: 0, count: chunkSize)
            out = [UInt8](repeating: 0, count: chunkSize)
        }
    }

    typealias ChunkConsumer = (_ expectedSize: Int, _ chunk: UnsafeRawBufferPointer) -> Void

    struct Entry: Sendable {
        let path: String
        let stamp: TakeoutFolder.Stamp?
        let hint: Hint?
        let stream: @Sendable (_ buffers: inout StreamBuffers, _ checkCancel: () throws -> Void, _ consume: ChunkConsumer) throws -> Bool

        init(path: String, stamp: TakeoutFolder.Stamp? = nil, hint: Hint? = nil,
             stream: @escaping @Sendable (_ buffers: inout StreamBuffers, _ checkCancel: () throws -> Void, _ consume: ChunkConsumer) throws -> Bool) {
            self.path = path
            self.stamp = stamp
            self.hint = hint
            self.stream = stream
        }

        func load() throws -> Data {
            var buffers = StreamBuffers()
            var output = Data()
            var reserved = false
            let ok = try stream(&buffers, { try Task.checkCancellation() }) { expectedSize, chunk in
                if !reserved {
                    output.reserveCapacity(expectedSize)
                    reserved = true
                }
                if let base = chunk.baseAddress, chunk.count > 0 {
                    output.append(base.assumingMemoryBound(to: UInt8.self), count: chunk.count)
                }
            }
            return ok ? output : Data()
        }
    }

    static let formats = Set(["jpeg","jpg","heif","heic","png","webp"])
    static let videoFormats: Set<String> = ["mov","mp4","m4v"]
    /// Sent only to an album that names them. Otherwise they are counted and never read.
    static let oldVideoFormats: Set<String> = ["3g2","3gp","asf","avi","divx","dv","m2ts","mkv","mpeg","mpg","mts","webm","wmv"]
    static let otherVideoFormats = oldVideoFormats.union(["flv","ogv","vob"])
    static let videoLimit = 4 * 1024 * 1024 * 1024
    static func limit(_ ext: String) -> Int {
        if videoFormats.contains(ext) || oldVideoFormats.contains(ext) { return videoLimit }
        return ext == "json" ? 2_097_152 : 128 * 1_024 * 1_024
    }

    func entries(skipping: inout Set<String>, pool: ZipHandlePool? = nil) throws -> [Entry] {
        switch self {
        case .archives(let parts): return try TakeoutZip.entries(parts, pool: pool)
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
    private static let prefixBytes = 512 * 1024
    private static let hexDigits = Array("0123456789abcdef".utf8)

    private struct MediaProbe: Sendable {
        let valid: Bool
        let taken: Date?
    }

    private final class MediaCache: @unchecked Sendable {
        private let lock = NSLock()
        private var byID = [String: MediaProbe]()
        private var byHint = [TakeoutSource.Hint: String]()

        func hasHint(_ hint: TakeoutSource.Hint) -> Bool {
            lock.lock()
            defer { lock.unlock() }
            return byHint[hint] != nil
        }

        func lookup(id: String) -> MediaProbe? {
            lock.lock()
            defer { lock.unlock() }
            return byID[id]
        }

        func store(id: String, hint: TakeoutSource.Hint?, media: MediaProbe) {
            lock.lock()
            byID[id] = media
            if let hint, byHint[hint] == nil {
                byHint[hint] = id
            }
            lock.unlock()
        }
    }

    private enum EntryOutcome: Sendable {
        case skippedPhotoFolder
        case emptyTakeout(Takeout.Metadata, Bool)
        case photo(id: String, taken: Date?, meta: Takeout.Metadata, screenshot: Bool)
    }

    private final class ScanQueue: @unchecked Sendable {
        private let lock = NSLock()
        private let total: Int
        private var nextIndex = 0
        private var stopIndex: Int
        private var completed = 0
        private var cancelled = false
        private var outcomes: [EntryOutcome?]
        private var errors = [Int: Error]()

        init(count: Int) {
            self.total = count
            self.stopIndex = count
            self.outcomes = [EntryOutcome?](repeating: nil, count: count)
        }

        func checkCancel() throws {
            if Task.isCancelled {
                lock.lock()
                cancelled = true
                stopIndex = 0
                lock.unlock()
                throw CancellationError()
            }
            lock.lock()
            let flag = cancelled
            lock.unlock()
            if flag { throw CancellationError() }
        }

        func next() -> Int? {
            if Task.isCancelled {
                lock.lock()
                cancelled = true
                stopIndex = 0
                lock.unlock()
                return nil
            }
            lock.lock()
            defer { lock.unlock() }
            guard !cancelled, nextIndex < stopIndex else { return nil }
            let idx = nextIndex
            nextIndex += 1
            return idx
        }

        func recordSuccess(_ index: Int, _ outcome: EntryOutcome) -> Int? {
            lock.lock()
            outcomes[index] = outcome
            completed += 1
            let report = (!cancelled && errors.isEmpty && completed < total && completed.isMultiple(of: 10)) ? completed : nil
            lock.unlock()
            return report
        }

        func recordFailure(_ index: Int, _ error: Error) {
            lock.lock()
            if error is CancellationError {
                cancelled = true
                stopIndex = 0
            } else {
                errors[index] = error
                if index < stopIndex { stopIndex = index }
            }
            lock.unlock()
        }

        func finish() throws -> [EntryOutcome] {
            if Task.isCancelled { throw CancellationError() }
            lock.lock()
            let wasCancelled = cancelled
            let firstFailure = errors.min(by: { $0.key < $1.key })?.value
            let snapshot = outcomes
            lock.unlock()
            if wasCancelled { throw CancellationError() }
            if let error = firstFailure { throw error }
            return snapshot.map { $0! }
        }
    }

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

    private static func hex<D: Sequence>(_ digest: D) -> String where D.Element == UInt8 {
        var chars = [UInt8]()
        chars.reserveCapacity(64)
        for byte in digest {
            chars.append(hexDigits[Int(byte >> 4)])
            chars.append(hexDigits[Int(byte & 0x0f)])
        }
        return String(decoding: chars, as: UTF8.self)
    }

    static func key(_ bytes: Data, _ secret: Data) -> String {
        hex(HMAC<SHA256>.authenticationCode(for: bytes, using: SymmetricKey(data: secret)))
    }

    private static func makeClock(in zone: TimeZone) -> DateFormatter {
        let clock = DateFormatter()
        clock.locale = Locale(identifier: "en_US_POSIX")
        clock.calendar = Calendar(identifier: .gregorian)
        clock.dateFormat = "yyyy:MM:dd HH:mm:ss"
        clock.timeZone = zone
        return clock
    }

    private static func inspectMedia(_ bytes: Data, formatter: DateFormatter) -> MediaProbe {
        autoreleasepool {
            guard let source = CGImageSourceCreateWithData(bytes as CFData, nil),
                  CGImageSourceGetCount(source) > 0 else {
                return MediaProbe(valid: false, taken: nil)
            }
            var taken: Date?
            if let fields = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
               let exif = fields[kCGImagePropertyExifDictionary as String] as? [String: Any],
               let text = exif[kCGImagePropertyExifDateTimeOriginal as String] as? String {
                taken = formatter.date(from: text)
            }
            return MediaProbe(valid: true, taken: taken)
        }
    }

    private static func inspectEntry(_ entry: TakeoutSource.Entry, isPhotoFolder: Bool, index: Takeout,
                                     secret: Data, symmetricKey: SymmetricKey, mediaCache: MediaCache,
                                     clock: DateFormatter, buffers: inout TakeoutSource.StreamBuffers,
                                     checkCancel: () throws -> Void) throws -> EntryOutcome {
        var totalBytes = 0
        var hmac = HMAC<SHA256>(key: symmetricKey)
        let hinted = entry.hint.map { mediaCache.hasHint($0) } ?? false
        var collecting = !hinted
        var prefixChecked = false
        var prefixMedia: MediaProbe?
        var collected = Data()
        var reserved = false

        let ok = try entry.stream(&buffers, checkCancel) { expectedSize, chunk in
            guard chunk.count > 0, let base = chunk.baseAddress else { return }
            totalBytes += chunk.count
            hmac.update(data: chunk)
            guard collecting else { return }
            if !reserved {
                collected.reserveCapacity(min(expectedSize, prefixBytes))
                reserved = true
            }
            let ptr = base.assumingMemoryBound(to: UInt8.self)
            if !prefixChecked && expectedSize > prefixBytes {
                let remaining = prefixBytes - collected.count
                if chunk.count < remaining {
                    collected.append(ptr, count: chunk.count)
                    return
                }
                if remaining > 0 {
                    collected.append(ptr, count: remaining)
                }
                prefixChecked = true
                let probe = inspectMedia(collected, formatter: clock)
                if probe.valid && probe.taken != nil {
                    prefixMedia = probe
                    collecting = false
                    collected.removeAll(keepingCapacity: false)
                    return
                }
                collected.reserveCapacity(expectedSize)
                let tail = chunk.count - remaining
                if tail > 0 {
                    collected.append(ptr.advanced(by: remaining), count: tail)
                }
            } else {
                collected.append(ptr, count: chunk.count)
            }
        }

        guard ok && totalBytes > 0 else {
            if isPhotoFolder { return .skippedPhotoFolder }
            return .emptyTakeout(index.match(entry.path), screenshot(entry.path))
        }

        let id = hex(hmac.finalize())
        let media: MediaProbe
        if let cached = mediaCache.lookup(id: id) {
            media = cached
        } else if let fast = prefixMedia {
            media = fast
            mediaCache.store(id: id, hint: entry.hint, media: fast)
        } else if collected.count == totalBytes {
            let probed = inspectMedia(collected, formatter: clock)
            media = probed
            mediaCache.store(id: id, hint: entry.hint, media: probed)
        } else {
            // Reachable only if two distinct files share an identical 32-bit CRC and exact length.
            collected.removeAll(keepingCapacity: false)
            let full = try entry.load()
            guard !full.isEmpty, key(full, secret) == id else { throw ImportProblem.changed }
            let probed = inspectMedia(full, formatter: clock)
            media = probed
            mediaCache.store(id: id, hint: nil, media: probed)
        }
        collected.removeAll(keepingCapacity: false)

        if isPhotoFolder && !media.valid {
            return .skippedPhotoFolder
        }
        return .photo(id: id, taken: media.taken, meta: index.match(entry.path), screenshot: screenshot(entry.path))
    }

    public static func read(_ source: TakeoutSource, history: History, zone: TimeZone = .current,
                            progress: @Sendable (Int, Int) -> Void = { _,_ in }) throws -> Self {
        guard let secret = history.takeoutKey, source.isPhotoFolder == history.isPhotoFolder else { throw ImportProblem.changed }
        guard !history.unfinished || history.takeoutZone == zone.identifier else { throw TakeoutIssue.zone }
        let zipPool = ZipHandlePool()
        defer { zipPool.endSession() }
        var entries = [TakeoutSource.Entry](), sidecars = [Takeout.Sidecar]()
        let before = try archiveStamps(source)
        var inaccessible = Set<String>()
        let listing = try source.entries(skipping: &inaccessible, pool: zipPool)
        let snapshot = try before ?? stamps(listing)
        var used = 0, skipped = 0, invalid = 0
        var jsonBuffers = TakeoutSource.StreamBuffers()
        for item in listing.sorted(by: { $0.path < $1.path }) {
            try Task.checkCancellation()
            if item.path.lowercased().hasSuffix(".json") {
                try autoreleasepool {
                    var data = Data()
                    var reserved = false
                    let ok = try item.stream(&jsonBuffers, { try Task.checkCancellation() }) { expected, chunk in
                        if !reserved {
                            data.reserveCapacity(expected)
                            reserved = true
                        }
                        if let base = chunk.baseAddress, chunk.count > 0 {
                            data.append(base.assumingMemoryBound(to: UInt8.self), count: chunk.count)
                        }
                    }
                    if !ok { data.removeAll(keepingCapacity: false) }
                    used += data.count
                    guard used <= 256 * 1024 * 1024 else { throw TakeoutIssue.tooLarge }
                    let sidecar = Takeout.Sidecar(path: item.path, bytes: data)
                    if sidecar.invalid { invalid += 1 }
                    sidecars.append(sidecar)
                }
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

        let localZone = TimeZone.current
        let clock = makeClock(in: localZone)
        let trip = clock.copy() as! DateFormatter
        trip.timeZone = zone
        let wire = ISO8601DateFormatter()
        wire.timeZone = zone

        let outcomes: [EntryOutcome]
        if entries.isEmpty {
            outcomes = []
        } else {
            try Task.checkCancellation()
            progress(0, entries.count)
            let isPhotoFolder = source.isPhotoFolder
            let mediaCache = MediaCache()
            let queue = ScanQueue(count: entries.count)
            let totalCount = entries.count
            let scannedEntries = entries
            let workerCount = min(6, max(1, ProcessInfo.processInfo.activeProcessorCount), totalCount)

            @Sendable func runWorker() {
                var buffers = TakeoutSource.StreamBuffers()
                let workerClock = makeClock(in: localZone)
                let symmetricKey = SymmetricKey(data: secret)
                while let idx = queue.next() {
                    do {
                        let outcome = try autoreleasepool {
                            try inspectEntry(scannedEntries[idx], isPhotoFolder: isPhotoFolder, index: index,
                                             secret: secret, symmetricKey: symmetricKey, mediaCache: mediaCache,
                                             clock: workerClock, buffers: &buffers, checkCancel: queue.checkCancel)
                        }
                        if let done = queue.recordSuccess(idx, outcome) {
                            progress(done, totalCount)
                        }
                    } catch {
                        queue.recordFailure(idx, error)
                    }
                }
            }

            if workerCount == 1 {
                runWorker()
            } else {
                DispatchQueue.concurrentPerform(iterations: workerCount) { _ in
                    runWorker()
                }
            }
            outcomes = try queue.finish()
        }

        var files = [String:TakeoutSource.Entry](), names = [String:Person]()
        var shots = [String:Shot](), archived = Set<String>(), conflicts = Set<String>()
        var unreliable = Set<String>(), skippedCards = Set<String>()
        var unsafeCopy = false, skippedArchive = false
        var cardCache = [String:String]()
        func cardID(_ label: String) -> String {
            let normalized = label.precomposedStringWithCanonicalMapping.lowercased()
            if let existing = cardCache[normalized] { return existing }
            let computed = key(Data(normalized.utf8), secret)
            cardCache[normalized] = computed
            return computed
        }

        for (i, outcome) in outcomes.enumerated() {
            switch outcome {
            case .skippedPhotoFolder:
                skipped += 1
            case .emptyTakeout(let meta, let isScreen):
                skipped += 1
                if meta.match != "matched" || meta.trashed == true || isScreen {
                    unsafeCopy = true
                } else {
                    for label in meta.people {
                        let card = cardID(label)
                        names[card] = Person(id: card, name: label)
                        skippedCards.insert(card)
                    }
                }
                if meta.archived == true { skippedArchive = true }
            case .photo(let id, let cameraTaken, let meta, let isScreen):
                var item = shots[id] ?? Shot(id: id, cards: [])
                var taken = cameraTaken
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
                    if taken != nil { item.guessedDate = cameraTaken == nil && meta.guessedDate }
                } else if taken != nil && (cameraTaken != nil || !meta.guessedDate) {
                    item.guessedDate = false
                }
                if source.isPhotoFolder && cameraTaken == nil,
                   let modified = entries[i].stamp?.modified,
                   (1...253_402_300_799).contains(modified) {
                    let saved = Date(timeIntervalSince1970: Double(modified))
                    if item.fileTime == nil || saved < item.fileTime! { item.fileTime = saved }
                }
                // The source id already changes with the bytes. File mtimes are not revisions.
                item.revision = Date(timeIntervalSince1970: 0)
                if !source.isPhotoFolder && meta.match != "matched" { unreliable.insert(id) }
                item.needsReview = conflicts.contains(id) || unreliable.contains(id)
                item.screenshot = item.screenshot || isScreen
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
                files[id] = entries[i]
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
