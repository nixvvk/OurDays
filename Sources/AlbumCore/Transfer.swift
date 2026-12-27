import Foundation

public struct UploadLimits: Decodable, Sendable {
    let enabled, indexReady, keepsOriginals: Bool
    let maxFileBytes, maxBatch: Int
    let formats: [String]
    let error: String
}

extension Shot {
    public var captureTimestamp: String? {
        if let takeoutTimestamp { return takeoutTimestamp }
        guard let date else { return nil }
        let capture = ISO8601DateFormatter()
        capture.timeZone = .current
        return capture.string(from: date)
    }

    func fileTimeHeader(hasExifDate: Bool) -> String? {
        guard !hasExifDate else { return nil }
        if !fileSource { return captureTimestamp }
        if googleLabels { return guessedDate ? captureTimestamp : nil }
        guard let fileTime else { return nil }
        let saved = ISO8601DateFormatter()
        saved.timeZone = .current
        return saved.string(from: fileTime)
    }
}

// A known-photo query has no member fields. It still uses exactly the same
// selection safeguards, identifier checks and date encoding as a transfer.
protocol SourceRevision {
    var sourceID: String { get }
    var revision: Date { get }
}

extension SourceRevision {
    var rev: String {
        let formatter = ISO8601DateFormatter()
        if revision.timeIntervalSince1970.rounded() != revision.timeIntervalSince1970 {
            formatter.formatOptions.insert(.withFractionalSeconds)
        }
        return formatter.string(from: revision)
    }
}

struct SelectedRevision: SourceRevision {
    let sourceID, id: String
    let revision: Date

    init(_ shot: Shot, policy: Policy) throws {
        guard policy.conflicts.isEmpty, policy.evaluate(shot) == .ready, let date = shot.revision,
              shot.id.utf8.allSatisfy({ (33...126).contains($0) }) else { throw TransferError.changed }
        let prefix = String(shot.id.prefix(while: { $0 != "/" }))
        guard (1...100).contains(prefix.count),
              prefix.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_") })
        else { throw TransferError.changed }
        sourceID = shot.id
        id = prefix
        revision = date
    }
}

public struct ImportItem: Codable, Equatable, Sendable, SourceRevision {
    let sourceID, id: String
    let revision: Date
    let members: [String]
    let pet: Bool
    let petFound: Bool?
    let recognize: Bool?

    init(_ shot: Shot, policy: Policy) throws {
        let photo = try SelectedRevision(shot, policy: policy)
        sourceID = photo.sourceID
        id = photo.id
        revision = photo.revision
        pet = policy.viaPet(shot)
        petFound = policy.needsPetReview(shot) ? true : nil
        let cards = policy.selectedCards(in: shot)
        let mapped = cards.compactMap { policy.aliases[$0] }
        recognize = policy.recognizeOnAlbum(shot) ? true : nil
        guard cards.count == mapped.count, pet || !mapped.isEmpty || recognize == true else { throw TransferError.changed }
        members = Set(mapped).sorted()
    }
}

public struct PendingBatch: Codable, Equatable, Sendable {
    public let id: String
    let items: [ImportItem]
    var received = Set<String>()
    var skipped = Set<String>()
    var unavailable = 0
    var minimumMembers: Int?
}

func transferText(_ english: String, _ ukrainian: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("uk") == true ? ukrainian : english
}

public struct TransferProgress: Sendable {
    public var total = 0, batchSize = 0, batchDone = 0, retrySeconds = 0
    public var checking = false
    public var handedOff = false
    public var processingStages = [ProcessingStage]()
    public var trackingProcessing = false
    public var secondsRemaining: Int?
    public var sendingAhead = false
    // A resumed legacy batch may already count as both received and resolved
    // when the rest of the selection switches to the background protocol.
    var finishedBeforeQueue = 0
    public var uploadDone: Int { handedOff ? total : received - finishedBeforeQueue + resolved }
    public var resolved: Int { added + already + waiting + failed + unavailable }
    public var received = 0, unavailable = 0, added = 0, already = 0, waiting = 0, failed = 0
    /// Part of `failed`: the album had this very edit before and can never use it. Another import would not change that.
    public internal(set) var refused = 0
    var leftOut: Int { failed + unavailable - refused }
    public var leftOutOfBatch = 0, alreadyReceivedOutsideSelection = 0
    /// Approved, but deleted, hidden or kept out by the rules before they could be sent.
    public var gone = 0
    /// Part of `unavailable`: edited in Photos while the import ran.
    public internal(set) var edited = 0
    public var phase = transferText("Checking the album…", "Перевіряємо альбом…")
    public var issue: String?
    public init() {}
}

extension AlbumClient {
    func limits() async throws -> UploadLimits {
        let limits = try decode(UploadLimits.self, await request("uploads/status"))
        guard limits.enabled, limits.indexReady, limits.keepsOriginals,
              limits.maxBatch > 0, limits.maxFileBytes > 0 else {
            if !limits.error.isEmpty { throw TransferError.server(String(limits.error.prefix(500))) }
            throw TransferError.disabled
        }
        return limits
    }

    func create(_ library: String, source: String, sender: String?, minimumMembers: Int?, media: String? = nil,
                keptOut: KeptOut? = nil) async throws -> String {
        struct Created: Decodable { let id: String }
        struct Batch: Encodable {
            let source, library: String
            let sender: String?
            let minimumMembers: Int?
            let media: String?
            let keepOut: [String]?
            let keepOutOthers: Bool?
        }
        let batch = Batch(source: source, library: library, sender: sender, minimumMembers: minimumMembers, media: media,
                          keepOut: keptOut?.members, keepOutOthers: keptOut?.others == true ? true : nil)
        let body = try JSONEncoder().encode(batch)
        let id = try decode(Created.self, await request("import/batches", body: body, expected: 201)).id
        guard id.count == 32, id.allSatisfy(\.isHexDigit) else { throw TransferError.contract }
        return id
    }

    func send(_ file: CurrentFile, shot: Shot, item: ImportItem,
              batch: String, limits: UploadLimits, fileTime: Bool = false) async throws {
        guard file.bytes.count <= limits.maxFileBytes else {
            throw TransferError.rejected("A photo exceeds the album’s size limit.")
        }
        let ext = file.suffix.lowercased()
        let format = ["jpg": "jpeg", "jpe": "jpeg"][ext] ?? ext
        guard limits.formats.contains(where: { $0.lowercased() == format }) else {
            throw TransferError.rejected("The album cannot store this file format.")
        }
        let name = item.id + "." + ext
        var headers = [
            "Content-Type": "application/octet-stream", "X-Upload-Id": item.id,
            "X-File-Name": name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? name,
            "X-Source-Id": item.sourceID, "X-Source-Rev": item.rev
        ]
        if item.petFound == true { headers["X-Pet-Found"] = "1" }
        if fileTime, item.recognize == true,
           let saved = shot.fileTimeHeader(hasExifDate: SmallCopy.hasDate(file.bytes)) {
            headers["X-File-Time"] = saved
        } else if let timestamp = shot.captureTimestamp {
            headers["X-Taken-At"] = timestamp
        }
        if let point = shot.location { headers["X-Location"] = "\(point.latitude),\(point.longitude)" }
        _ = try await request("uploads/batches/\(batch)/files", body: file.bytes, headers: headers, expected: 202)
    }
}

/// A pending batch is checkpointed before sending any bytes. Retrying a
/// lost acknowledgement uses exactly the same batch and upload ID.
public struct Transfer {
    public typealias Reader = @Sendable (Shot) throws -> CurrentFile
    public typealias Update = @Sendable (TransferProgress) -> Void
    let client: AlbumClient
    let store: HistoryFile
    let read: Reader
    let update: Update
    var history: History
    var progress = TransferProgress()
    /// Photos that were approved and may not go any more. Only for the page with the result.
    public var gone: Int { get { progress.gone } set { progress.gone = newValue } }
    public var allowBackground = false
    package var now: @Sendable () -> ContinuousClock.Instant = { .now }
    package var pause: @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) }

    // Only for reads and operations with stable, replayable IDs. In particular,
    // creating a batch lacks an idempotency key and must never be retried here.
    func retrying<T>(_ operation: (Bool) async throws -> T) async throws -> T {
        var delay = 1
        defer { if delay > 1 { update(progress) } }
        while true {
            try Task.checkCancellation()
            do { return try await operation(delay > 1) }
            catch TransferError.connection {
                guard delay <= 8 else { throw TransferError.connection }
                var notice = progress
                notice.retrySeconds = delay
                update(notice)
                try await pause(.seconds(delay))
                delay *= 2
            }
        }
    }

    public init(client: AlbumClient, store: HistoryFile, history: History,
                read: @escaping Reader, update: @escaping Update) {
        self.client = client
        self.store = store
        self.history = history
        self.read = read
        self.update = update
    }

    public mutating func run(_ shots: [Shot], expected: AlbumInfo) async throws -> TransferProgress {
        guard history.address == client.address.url.absoluteString, history.matches(expected) else {
            throw TransferError.changed
        }
        guard !history.processingOnAlbum else { throw TransferError.changed }
        let shots = history.resumable(shots)
        progress.total = shots.count
        update(progress)
        if history.takeoutKey != nil && history.takeoutSelection == nil && !shots.isEmpty {
            // Keep this scope across individual batches, including network failures
            // before a batch exists. A changed rule may still remove an item.
            history.takeoutSelection = Set(shots.map(\.id))
            try store.save(history)
        }
        let current = try await retrying { _ in try await client.info() }
        guard current.sameDestination(as: expected) else { throw TransferError.changed }
        let minimum: Int? = history.policy.minimum == 2 && current.minimumMembers == true
            && expected.minimumMembers == true ? 2 : nil
        if let pending = history.pending, pending.minimumMembers != minimum,
           pending.items.contains(where: { $0.recognize == true }) {
            // A batch already opened under a different rule cannot be upgraded in place.
            throw TransferError.changed
        }
        if shots.contains(where: history.policy.recognizeOnAlbum) &&
            (current.unlabelledImport != true || expected.unlabelledImport != true ||
             (history.policy.minimum == 2 && minimum == nil)) {
            throw TransferError.recognitionUnavailable
        }
        if current.petScanReview != true && shots.contains(where: history.policy.needsPetReview) {
            throw TransferError.petReviewUnavailable
        }
        if var run = history.importRun, run.member != client.member {
            run.member = client.member
            history.importRun = run
            try store.save(history)
        }
        progress.sendingAhead = allowBackground && current.backgroundImport == true
        guard history.delivery == nil || progress.sendingAhead else { throw TransferError.changed }
        let limits = try await retrying { _ in try await client.limits() }
        let settings = history.policy
        var work = [ImportItem]()
        var lookup = [String: Shot]()
        var uploadIDs = Set<String>()
        for shot in shots {
            guard shot.revision != nil else { progress.failed += 1; continue }
            let item = try ImportItem(shot, policy: settings)
            guard uploadIDs.insert(item.id).inserted, item.members.allSatisfy({ id in
                expected.members.contains { $0.id == id }
            }) else { throw TransferError.changed }
            work.append(item)
            lookup[shot.id] = shot
        }
        try Task.checkCancellation()
        if let pending = history.pending, history.delivery != nil {
            _ = try await recoverHandoff(pending)
        }
        if let delivery = history.delivery {
            progress.received = delivery.sent.count
            let previous = work.count
            // Also when a photo was edited since. The album works on what it got, and the edit must not stop the rest.
            work.removeAll { delivery.sent[$0.sourceID] != nil }
            progress.total += delivery.sent.count - (previous - work.count)
        }
        if let pending = history.pending {
            if let safe = try await reconcile(pending, work, limits) {
                let ids = Set(safe.items.map(\.sourceID))
                work.removeAll { ids.contains($0.sourceID) }
                // An older app may already have issued finish and lost the
                // reply. Replay it through the same protocol before switching.
                let useQueue = progress.sendingAhead
                if history.delivery == nil && safe.received.count + safe.skipped.count == safe.items.count {
                    progress.sendingAhead = false
                }
                try await upload(safe, lookup, limits, fileTime: current.fileTime == true)
                if useQueue && !progress.sendingAhead { progress.finishedBeforeQueue = progress.received }
                progress.sendingAhead = useQueue
            }
        }
        // Resume an interrupted batch first. It passed preflight when it was
        // created and may still need finish even if some files are now known.
        progress.phase = Locale.preferredLanguages.first?.hasPrefix("uk") == true
            ? "Перевіряємо попередні імпорти з цієї медіатеки…" : "Checking previous imports from this library…"
        update(progress)
        let matches = try await retrying { _ in try await client.knownDetails(history.library, source: history.source, work) }
        let known = matches.all
        // An older edit or a permanent refusal is not a receipt for these bytes.
        for id in matches.current {
            if let shot = lookup[id] { history.record(shot, as: .confirmed) }
        }
        progress.already += matches.current.count + matches.older.count
        progress.failed += matches.refused.count
        progress.refused += matches.refused.count
        work.removeAll { known.contains($0.sourceID) }
        if !known.isEmpty { try store.save(history) }
        update(progress)
        while !work.isEmpty {
            try Task.checkCancellation()
            let items = Array(work.prefix(limits.maxBatch))
            let id = try await client.create(history.library, source: history.source,
                                             sender: history.sender(for: expected), minimumMembers: minimum,
                                             media: current.video?.supported == true && expected.video?.supported == true ? "photo" : nil)
            let pending = PendingBatch(id: id, items: items, minimumMembers: minimum)
            history.pending = pending
            try store.save(history)
            try await upload(pending, lookup, limits, fileTime: current.fileTime == true)
            work.removeFirst(items.count)
        }
        if let delivery = history.delivery, !delivery.sent.isEmpty {
            return try await follow(includeProcessing: current.processingProgress == true)
        }
        if history.delivery != nil {
            history.delivery = nil
            try store.save(history)
        }
        if history.takeoutSelection != nil {
            history.takeoutSelection = nil
            try store.save(history)
        }
        return progress
    }

    // Compare the entire decision (including revision and members), in the old
    // batch order. Never infer eligibility from a saved item or album receipt.
    private mutating func reconcile(_ batch: PendingBatch, _ work: [ImportItem],
                                    _ limits: UploadLimits) async throws -> PendingBatch? {
        let ids = Set(batch.items.map(\.id))
        guard !ids.isEmpty, ids.count == batch.items.count, ids.count <= limits.maxBatch,
              Set(batch.items.map(\.sourceID)).count == ids.count,
              batch.id.count == 32, batch.id.allSatisfy(\.isHexDigit),
              batch.received.isSubset(of: ids), batch.skipped.isSubset(of: ids),
              batch.received.isDisjoint(with: batch.skipped),
              (0...batch.skipped.count).contains(batch.unavailable) else { throw TransferError.changed }
        let current = Dictionary(uniqueKeysWithValues: work.map { ($0.id, $0) })
        let kept = batch.items.filter { current[$0.id] == $0 }
        guard kept.count < batch.items.count else { return batch }

        // A cancelled request may have arrived after the last local checkpoint.
        let remote = try await retrying { _ in try await receivedIDs(batch.id) }
        try Task.checkCancellation()
        guard remote.isSubset(of: ids), batch.received.isSubset(of: remote),
              batch.skipped.isDisjoint(with: remote) else { throw TransferError.contract }
        let eligible = Set(kept.map(\.id))
        progress.leftOutOfBatch = ids.count - eligible.count
        progress.alreadyReceivedOutsideSelection = remote.subtracting(eligible).count
        update(progress)

        // Finishing marks a whole batch published. If any obsolete item reached
        // the album, leave that batch unfinished and preflight active choices anew.
        var next: PendingBatch?
        if !kept.isEmpty && remote.isSubset(of: eligible) {
            let skipped = batch.skipped.intersection(eligible)
            let unavailable = kept.filter { item in
                guard skipped.contains(item.id) else { return false }
                let receipt = history.receipts[item.sourceID]
                return receipt?.revision != item.revision || receipt?.result != .failed
            }.count
            next = PendingBatch(id: batch.id, items: kept, received: remote,
                                skipped: skipped, unavailable: unavailable, minimumMembers: batch.minimumMembers)
        }
        history.pending = next
        try store.save(history)
        return next
    }

    mutating func upload(_ batch: PendingBatch, _ lookup: [String: Shot], _ limits: UploadLimits, fileTime: Bool = false) async throws {
        var current = batch
        progress.phase = transferText("Sending photos…", "Надсилаємо фото…")
        progress.batchSize = batch.items.count
        progress.batchDone = batch.received.count + batch.skipped.count
        progress.received += batch.received.count
        progress.unavailable += batch.unavailable
        progress.failed += batch.skipped.count - batch.unavailable
        update(progress)
        for item in batch.items where !current.received.contains(item.id) && !current.skipped.contains(item.id) {
            try Task.checkCancellation()
            guard let shot = lookup[item.sourceID] else { throw TransferError.changed }
            do {
                let file = try autoreleasepool { try read(shot) }
                try Task.checkCancellation()
                try await retrying { retry in
                    // A lost response does not imply a lost upload.
                    if retry {
                        let remote = try await receivedIDs(batch.id)
                        guard remote.isSubset(of: Set(batch.items.map(\.id))),
                              current.received.isSubset(of: remote),
                              current.skipped.isDisjoint(with: remote) else { throw TransferError.contract }
                        if remote.contains(item.id) { return }
                    }
                    try await client.send(file, shot: shot, item: item, batch: batch.id, limits: limits, fileTime: fileTime)
                }
                current.received.insert(item.id)
                progress.received += 1
            } catch let problem as ImportProblem where problem.waitsForNextImport {
                progress.unavailable += 1
                if case .itemChanged = problem { progress.edited += 1 }
                current.unavailable += 1
                current.skipped.insert(item.id)
            } catch ImportProblem.noImage {
                progress.failed += 1
                current.skipped.insert(item.id)
                history.record(shot, as: .failed)
            } catch TransferError.rejected(let reason) {
                progress.failed += 1
                progress.issue = reason
                current.skipped.insert(item.id)
                history.record(shot, as: .failed)
            }
            progress.batchDone = current.received.count + current.skipped.count
            history.pending = current
            // Retry is idempotent inside this batch. Avoid rewriting years of
            // receipts for every file while bounding replays after a crash.
            if current.received.count == 1 || current.received.count.isMultiple(of: 16) ||
                current.skipped.contains(item.id) { try store.save(history) }
            update(progress)
        }
        try Task.checkCancellation()
        if !current.received.isEmpty {
            try store.save(history)
            if progress.sendingAhead {
                try await handOff(current)
            } else {
                try await complete(current, lookup)
            }
        }
        progress.batchDone = 0
        progress.batchSize = 0
        history.pending = nil
        try store.save(history)
    }
}
