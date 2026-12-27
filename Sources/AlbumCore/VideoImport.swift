import CryptoKit
import Foundation

public enum MediaChoice: String, Codable, Sendable { case photos, videos, both }

public struct VideoLimits: Codable, Equatable, Sendable {
    public let version, maxBytes, maxBatch, chunkBytes, freeBytes: Int
    public let formats: [String]
    /// The album knows the field `fileTime`. An older one refuses it.
    public var fileTime: Bool? = nil
    /// The album knows `keepOut` and may add videos by itself. An older one refuses the field.
    public var keepOut: Bool? = nil
    public var supported: Bool {
        version == 1 && maxBytes > 0 && maxBatch > 0 && chunkBytes > 0 && freeBytes >= 0 && formats.contains("mov")
    }
}

/// Whom the album must rule out before it adds a video by itself. `others`: somebody it may not know.
struct KeptOut: Equatable, Sendable {
    let members: [String]
    let others: Bool
}

extension Policy {
    /// Nil when nobody was asked, as in a folder without names. The album then asks an administrator. A name that is only
    /// written like that of a member can be somebody else, so it counts as both.
    func keptOut(_ people: [Person], album: AlbumInfo) -> KeptOut? {
        guard !included.isEmpty || !blocked.isEmpty else { return nil }
        let members = Set(album.members.filter { $0.kind == "person" }.map(\.id)), cards = Dictionary(grouping: people, by: \.id)
        var out = Set<String>(), others = false
        for id in blocked {
            let card = cards[id]?.first
            if card?.pet == true { continue }
            if let member = aliases[id] {
                if members.contains(member) { out.insert(member) } else { others = true }
            } else {
                if let member = card.flatMap({ album.match($0, previous: nil) }), members.contains(member) { out.insert(member) }
                others = true
            }
        }
        return KeptOut(members: out.sorted(), others: others)
    }
}

public struct Clip: SourceRevision, Sendable, Equatable {
    public let sourceID: String
    public let revision: Date
    public let taken: Date?
    /// `taken` is only the time in the header of the file, often the time of an export or of a clock that was never set. It
    /// serves the chosen period and is not sent as a sure date: the album reads it itself and says that it may be wrong.
    public let unsure: Bool
    /// Nil when the app cannot read the length. The album finds it.
    public let seconds: Double?
    /// The last change of the file, only when no sure date is known. It is a guess.
    public let fileTime: Date?
    public let bytes: Int?
    public let cloud: Bool?
    public let location: String?
    public let format: String
    public internal(set) var app: String?       // where it came from, when something says so; never sent

    /// Over ten minutes, or perhaps: such a video is sent only when somebody chose the long ones.
    var long: Bool { seconds.map { $0 > 600 } ?? true }

    public init(id: String, revision: Date, taken: Date?, seconds: Double?, bytes: Int?, cloud: Bool?, location: String?, format: String = "mov",
                app: String? = nil, fileTime: Date? = nil, unsure: Bool = false) {
        self.fileTime = fileTime
        self.unsure = unsure
        self.format = format
        self.app = app
        self.sourceID = id
        self.revision = revision
        self.taken = taken
        self.seconds = seconds
        self.bytes = bytes
        self.cloud = cloud
        self.location = location
    }

    /// The same video, after Photos was asked how large it is and whether it is on this Mac.
    public func measured(bytes: Int?, cloud: Bool?) -> Clip {
        Clip(id: sourceID, revision: revision, taken: taken, seconds: seconds, bytes: bytes, cloud: cloud, location: location,
             format: format, app: app, fileTime: fileTime, unsure: unsure)
    }
}

public struct VideoPreview: Sendable {
    public let known, refused, long: Int
    /// What all other rules let through. The apps that stay out are taken off here, so a tick needs no new question to the album.
    private let offered: [Clip]
    private let network: Bool
    public var leftOutApps: Set<String>
    private var selected: [Clip] { leftOutApps.isEmpty ? offered : offered.filter { !leftOutApps.contains($0.app ?? VideoApp.unknown) } }
    public var ready: [Clip] { selected.filter { network || $0.cloud != true } }
    public var cloud: [Clip] { selected.filter { $0.cloud == true } }
    public var unavailable: Int { network ? 0 : cloud.count }
    public var unknownAvailability: Int { selected.filter { $0.cloud == nil }.count }
    public var apps: [VideoApp.Line] { VideoApp.lines(offered, leftOut: leftOutApps) }
    public var leftOutByApp: Int { offered.count - selected.count }
    /// Left out, because the app cannot read the length and nobody chose the long ones.
    public let noLength: [Clip]
    /// Without any date, and left out because a period is chosen.
    public let undated: Int
    /// Clips from Apple Photos in a format that the album does not take: how many of each, by the ending of the name.
    public let otherFormats: [String:Int]
    public let limits: VideoLimits
    public var estimatedBytes: Int { ready.reduce(0) { $0 + ($1.bytes ?? 0) } }

    /// `measure` is slow in Apple Photos, so it only gets the videos that would go to the album.
    public static func check(_ clips: [Clip], history: History, album: AlbumInfo, client: AlbumClient, network: Bool,
                             measure: @Sendable ([Clip]) async throws -> [Clip] = { $0 }) async throws -> Self {
        guard let limits = album.video, limits.supported, history.matches(album),
              history.address == client.address.url.absoluteString else { throw TransferError.changed }
        let dated = clips.filter { history.policy.includesDate($0.taken) }
        let items = dated.filter { limits.formats.contains($0.format) }
        let others = Dictionary(grouping: dated.filter { !limits.formats.contains($0.format) }, by: { $0.format.isEmpty ? "?" : $0.format }).mapValues(\.count)
        guard Set(items.map(\.sourceID)).count == items.count else { throw TransferError.changed }
        let matches = try await client.knownDetails(history.library, source: history.source, items)
        let excluded = matches.all
        let fresh = items.filter { !excluded.contains($0.sourceID) }
        let selected = try await measure(fresh.filter { !$0.long || history.policy.longVideos == true })
        return Self(known: matches.current.count + matches.older.count, refused: matches.refused.count,
                    long: fresh.filter { $0.seconds != nil && $0.long }.count, offered: selected, network: network,
                    leftOutApps: history.policy.leftOutApps ?? [],
                    noLength: fresh.filter { $0.seconds == nil && history.policy.longVideos != true },
                    undated: clips.filter { $0.taken == nil }.count - dated.filter { $0.taken == nil }.count,
                    otherFormats: others, limits: limits)
    }
}

private struct VideoCheckpoint: Codable {
    let sourceID: String
    let revision: Date
    let client: UUID
    let size: Int
    let sha256: String
    var batch: String?
    var sent = false
}

private struct VideoReply: Decodable {
    let video, state, code, error: String?
    let offset: Int?
}

public struct VideoTransfer {
    public typealias Export = @Sendable (Clip, URL) async throws -> Void
    let client: AlbumClient
    let store: HistoryFile
    let expected: AlbumInfo
    let update: Transfer.Update
    let people: [Person]
    package var pause: @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) }

    /// `people` of the library, for the names of those who are kept out.
    public init(client: AlbumClient, store: HistoryFile, expected: AlbumInfo, people: [Person] = [],
                update: @escaping Transfer.Update) {
        self.client = client
        self.store = store
        self.expected = expected
        self.people = people
        self.update = update
    }

    private func retry<T>(_ operation: () async throws -> T) async throws -> T {
        var delay = 5
        while true {
            try Task.checkCancellation()
            do { return try await operation() }
            catch TransferError.connection {
                try await pause(.seconds(delay))
                delay = min(60, delay * 2)
            }
        }
    }

    private func post(_ path: String, _ body: Data, range: String? = nil) async throws -> VideoReply {
        var request = URLRequest(url: client.address.url.appendingPathComponent("api/import/batches/" + path))
        request.httpMethod = "POST"
        request.httpBody = body
        request.setValue(range == nil ? "application/json" : "application/octet-stream", forHTTPHeaderField: "Content-Type")
        request.setValue(range, forHTTPHeaderField: "Content-Range")
        let (data, status) = try await client.exchange(request)
        if [408,502,503,504].contains(status) { throw TransferError.connection }
        let reply = try client.decode(VideoReply.self, data)
        if status == 409, range != nil, reply.code == "offset" { return reply }
        if (status == 404 && reply.code == "gone") || (status == 400 && reply.code == "changed") {
            throw Restart.expired
        }
        if status == 400 && reply.code == "off" {
            let album = try await client.info()
            throw TransferError.server(album.videoUnavailable ?? transferText("Video import is unavailable.", "Імпорт відео недоступний."))
        }
        if status == 400 && reply.code == "size" { throw Restart.oversized }
        guard range == nil ? [200,201].contains(status) : status == 202 else {
            if let error = reply.error { throw TransferError.server(String(error.prefix(500))) }
            throw TransferError.contract
        }
        return reply
    }

    private enum Restart: Error { case expired, oversized }

    private func upload(_ file: URL, _ item: VideoCheckpoint, _ clip: Clip, _ limits: VideoLimits,
                        _ progress: TransferProgress) async throws {
        guard let batch = item.batch else { throw TransferError.changed }
        let path = "\(batch)/videos"
        var fields: [String:Any] = ["client": item.client.uuidString, "name": "clip.\(clip.format)", "size": item.size,
                                    "sha256": item.sha256, "id": clip.sourceID, "rev": clip.rev]
        let clock = ISO8601DateFormatter()
        clock.timeZone = .current
        fields["seconds"] = clip.seconds
        let sure = clip.unsure ? nil : clip.taken
        fields["taken"] = sure.map(clock.string)
        if sure == nil, limits.fileTime == true { fields["fileTime"] = clip.fileTime.map(clock.string) }
        fields["location"] = clip.location
        let body = try JSONSerialization.data(withJSONObject: fields)
        let start = try await retry { try await post(path, body) }
        guard let id = start.video, id.count == 32, id.allSatisfy(\.isHexDigit),
              var offset = start.offset, (0...item.size).contains(offset) else { throw TransferError.contract }
        if start.state == "received" { return }
        guard start.state == "receiving", offset < item.size else { throw TransferError.contract }
        let input = try FileHandle(forReadingFrom: file)
        defer { try? input.close() }
        var corrections = 0
        while offset < item.size {
            try Task.checkCancellation()
            try input.seek(toOffset: UInt64(offset))
            let length = min(limits.chunkBytes, 8 * 1024 * 1024, item.size - offset)
            guard let data = try input.read(upToCount: length), data.count == length else { throw TransferError.changed }
            let range = "bytes \(offset)-\(offset + length - 1)/\(item.size)"
            let answer = try await retry { try await post("\(path)/\(id)/bytes", data, range: range) }
            guard let next = answer.offset, (0...item.size).contains(next) else { throw TransferError.contract }
            if answer.code == "offset" {
                corrections += 1
                guard corrections <= 8 else { throw TransferError.contract }
                if next == item.size {
                    let confirmed = try await retry { try await post(path, body) }
                    guard confirmed.state == "received", confirmed.video == id else { throw TransferError.contract }
                }
            } else {
                guard next == offset + length, answer.state == (next == item.size ? "received" : "receiving")
                else { throw TransferError.contract }
                corrections = 0
            }
            offset = next
            var value = progress
            value.phase = transferText("Sending video", "Надсилання відео") + " · \(Int(Double(offset) * 100 / Double(item.size)))%"
            update(value)
        }
    }

    private func queue(_ item: VideoCheckpoint, saved: inout History) async throws {
        struct Receipt: Decodable { let accepted: Int }
        guard let batch = item.batch else { throw TransferError.changed }
        if saved.videoQueue == nil {
            saved.videoQueue = Delivery()
            saved.videoQueue?.videoSources = [:]
            try store.save(saved)
        }
        guard let run = saved.videoQueue?.run else { throw TransferError.changed }
        let body = try JSONSerialization.data(withJSONObject: [
            "run": run,
            "photos": [["id": item.client.uuidString, "members": [String](), "pet": false, "recognize": true] as [String:Any]]
        ])
        let receipt = try await retry {
            try client.decode(Receipt.self, await client.request("import/batches/\(batch)/queue", body: body, expected: 202))
        }
        guard receipt.accepted == 1 else { throw TransferError.contract }
        saved.videoQueue?.videoSources?[item.client.uuidString] = item.sourceID
        saved.videoQueue?.sent[item.sourceID] = item.revision
        saved.videoQueue?.batches.append(batch)
        try store.save(saved)
    }

    private func finish(_ item: VideoCheckpoint) async throws -> History.Result {
        struct State: Decodable {
            struct File: Decodable { let id, status: String }
            let files: [File]
        }
        struct Summary: Decodable { let added, waiting, alreadyInAlbum, failed: Int }
        guard let batch = item.batch else { throw TransferError.changed }
        while true {
            let state = try await retry {
                try client.decode(State.self, await client.request("uploads/batches/" + batch))
            }
            guard state.files.count == 1, let file = state.files.first, file.id == item.client.uuidString
            else { throw TransferError.contract }
            if ["received","queued","processing"].contains(file.status) {
                try await pause(.seconds(2))
                continue
            }
            if file.status == "error" { return .failed }
            guard ["ready","duplicate","similar","document","removed","published","dismissed"].contains(file.status)
            else { throw TransferError.contract }
            let body = try JSONSerialization.data(withJSONObject: [
                "photos": [["id": file.id, "members": [String](), "pet": false, "recognize": true] as [String:Any]]
            ])
            let result = try await retry {
                try client.decode(Summary.self, await client.request("import/batches/\(batch)/finish", body: body))
            }
            let counts = [result.added,result.waiting,result.alreadyInAlbum,result.failed]
            guard counts.allSatisfy({ (0...1).contains($0) }), counts.reduce(0,+) == 1 else { throw TransferError.contract }
            return result.waiting == 1 ? .waiting : result.failed == 1 ? .failed : .confirmed
        }
    }


    private func digest(_ url: URL) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var hash = SHA256()
        while let data = try handle.read(upToCount: 1024 * 1024), !data.isEmpty {
            try Task.checkCancellation()
            hash.update(data: data)
        }
        return hash.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// The album forgets a transfer after 7 days without a byte. An export for it is then of no use, for example of a video
    /// that was edited or is no longer chosen, and it can be several gigabytes.
    private func removeOldExports() {
        let fm = FileManager.default
        let folder = store.file.deletingLastPathComponent()
        let old = Date(timeIntervalSinceNow: -7 * 86400)
        for item in (try? fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []
        where item.lastPathComponent.range(of: "^video-[0-9a-f]{64}$", options: .regularExpression) != nil {
            let files = (try? fm.contentsOfDirectory(at: item, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
            let used = files.compactMap { try? $0.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate }
            if used.count == files.count, used.allSatisfy({ $0 < old }) { try? fm.removeItem(at: item) }
        }
    }

    private func deliver(_ clip: Clip, _ saved: inout History, _ limits: VideoLimits,
                         _ progress: TransferProgress, _ export: Export) async throws -> History.Result? {
        let keptOut = limits.keepOut == true ? saved.policy.keptOut(people, album: expected) : nil
        var key = [saved.library, saved.address, saved.albumId ?? "", String(saved.generation ?? -1),
                   clip.sourceID, clip.rev, String(saved.policy.minimum), saved.sender(for: expected) ?? ""]
        // The list belongs to the batch. After a change of it the video starts again.
        if let keptOut { key += ["keepOut", String(keptOut.others)] + keptOut.members }
        let suffix = SHA256.hash(data: try JSONEncoder().encode(key)).map { String(format: "%02x", $0) }.joined()
        let folder = store.file.deletingLastPathComponent().appendingPathComponent("video-" + suffix)
        let fm = FileManager.default
        try fm.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let record = folder.appendingPathComponent("checkpoint.json")
        let file = folder.appendingPathComponent("clip." + clip.format)
        func save(_ item: VideoCheckpoint) throws {
            try JSONEncoder().encode(item).write(to: record, options: .atomic)
        }
        var item: VideoCheckpoint
        func clearExport() throws {
            for path in [record, file] where fm.fileExists(atPath: path.path) { try fm.removeItem(at: path) }
        }
        let cached = try? JSONDecoder().decode(VideoCheckpoint.self, from: Data(contentsOf: record))
        if let cached, cached.sourceID == clip.sourceID, cached.revision == clip.revision,
           cached.batch.map({ $0.count == 32 && $0.allSatisfy(\.isHexDigit) }) ?? true,
           fm.fileExists(atPath: file.path), try digest(file) == cached.sha256 {
            item = cached
        } else {
            try Task.checkCancellation()
            try clearExport()
            do {
                try await export(clip, file)
                let size = try file.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
                guard size > 0 else { throw TransferError.changed }
                guard size <= limits.maxBytes else { throw Restart.oversized }
                item = VideoCheckpoint(sourceID: clip.sourceID, revision: clip.revision, client: UUID(),
                                       size: size, sha256: try digest(file))
                try save(item)
            } catch {
                try? fm.removeItem(at: file)
                throw error
            }
        }
        for attempt in 0...1 {
            do {
                if item.batch == nil {
                    guard item.size <= limits.freeBytes else {
                        throw TransferError.server(transferText("Not enough space on the album. Free space and resume.",
                                                                "В альбомі бракує місця. Звільніть місце й продовжте."))
                    }
                    item.batch = try await client.create(saved.library, source: saved.source,
                        sender: saved.sender(for: expected), minimumMembers: saved.policy.minimum == 2 ? 2 : nil, media: "video", keptOut: keptOut)
                    try save(item)
                }
                if !item.sent {
                    try await upload(file, item, clip, limits, progress)
                    item.sent = true
                    try save(item)
                }
                if progress.sendingAhead {
                    try await queue(item, saved: &saved)
                    try clearExport()
                    return nil
                }
                let result = try await finish(item)
                try clearExport()
                return result
            } catch Restart.oversized {
                try clearExport()
                throw Restart.oversized
            } catch Restart.expired where attempt == 0 {
                item = VideoCheckpoint(sourceID: clip.sourceID, revision: clip.revision, client: UUID(),
                                       size: item.size, sha256: item.sha256)
                try save(item)
            }
        }
        throw TransferError.changed
    }

    public func run(_ clips: [Clip], history: History, progress initial: TransferProgress,
                    validate: @Sendable (Clip) throws -> Void, export: Export) async throws -> TransferProgress {
        let current = try await retry { try await client.info() }
        var saved = try store.load()
        guard current.sameDestination(as: expected), saved.matches(current), saved.library == history.library,
              saved.address == client.address.url.absoluteString, saved.policy == history.policy,
              saved.sender(for: current) == history.sender(for: expected), !saved.unfinished,
              expected.video?.supported == true, let limits = current.video, limits.supported,
              saved.policy.minimum == 1 || (saved.policy.minimum == 2 && current.minimumMembers == true && expected.minimumMembers == true)
        else { throw TransferError.changed }
        let matches = try await retry { try await client.knownDetails(saved.library, source: saved.source, clips) }
        let known = matches.all
        if var run = saved.importRun, run.member != client.member {
            run.member = client.member
            saved.importRun = run
            try store.save(saved)
        }
        var progress = initial
        progress.sendingAhead = current.backgroundImport == true && expected.backgroundImport == true
        guard saved.videoQueue == nil || progress.sendingAhead else { throw TransferError.changed }
        progress.finishedBeforeQueue = initial.received
        progress.total += clips.count
        progress.batchSize = 0
        progress.checking = false
        removeOldExports()
        for (index, clip) in clips.enumerated() {
            try Task.checkCancellation()
            // The album already has this video, also when it was edited in Photos since. The edit must not stop the rest.
            if saved.videoQueue?.sent[clip.sourceID] != nil { continue }
            if matches.refused.contains(clip.sourceID) { progress.failed += 1; progress.refused += 1; continue }
            if known.contains(clip.sourceID) { progress.already += 1; continue }
            guard saved.policy.includesDate(clip.taken), saved.policy.longVideos == true || !clip.long,
                  limits.formats.contains(clip.format), saved.policy.media == .both || saved.policy.media == .videos,
                  saved.policy.leftOutApps?.contains(clip.app ?? VideoApp.unknown) != true
            else { throw TransferError.changed }
            do { try validate(clip) }
            catch ImportProblem.itemChanged { progress.unavailable += 1; progress.edited += 1; continue }
            progress.phase = transferText("Preparing video", "Підготовка відео") + " \(index + 1)/\(clips.count)"
            update(progress)
            let result: History.Result
            do {
                guard let outcome = try await deliver(clip, &saved, limits, progress, export) else {
                    progress.received += 1
                    update(progress)
                    continue
                }
                result = outcome
            }
            catch ImportProblem.notLocal { progress.unavailable += 1; continue }
            catch ImportProblem.itemChanged { progress.unavailable += 1; progress.edited += 1; continue }
            catch Restart.oversized {
                progress.issue = transferText("Skipped a video over the album size limit.", "Пропущено відео завеликого розміру.")
                progress.failed += 1
                continue
            }
            if saved.videoResults == nil { saved.videoResults = [:] }
            saved.videoResults?[clip.sourceID] = .init(revision: clip.revision, result: result)
            try store.save(saved)
            progress.received += 1
            switch result {
            case .confirmed: progress.added += 1
            case .waiting: progress.waiting += 1
            case .failed: progress.failed += 1
            }
            update(progress)
        }
        if saved.importRun != nil {
            saved.importRun?.videosDone = true
            try store.save(saved)
        }
        if var queue = saved.videoQueue, !queue.sent.isEmpty {
            // Kept with the delivery: the app may be closed before the album answers, and nobody could count them again.
            queue.earlierReceived = progress.finishedBeforeQueue
            queue.added = progress.added
            queue.waiting = progress.waiting
            queue.already = progress.already
            queue.unavailable = progress.unavailable
            queue.failed = progress.failed
            queue.refused = progress.refused
            saved.delivery = queue
            saved.videoQueue = nil
            try store.save(saved)
            var watcher = Transfer(client: client, store: store, history: saved,
                                   read: { _ in throw TransferError.changed }, update: update)
            watcher.progress = progress
            return try await watcher.follow(includeProcessing: current.processingProgress == true)
        }
        return progress
    }
}
