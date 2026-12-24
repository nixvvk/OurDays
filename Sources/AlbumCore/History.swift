import CryptoKit
import Foundation

public struct History: Codable, Sendable {
    public enum Result: String, Codable, Sendable { case confirmed, waiting, failed }
    public struct Receipt: Codable, Sendable {
        public let revision: Date
        public let result: Result
    }

    public private(set) var library = UUID().uuidString
    fileprivate(set) var takeoutKey: Data?
    fileprivate var photoFolder: Bool?
    public var isPhotoFolder: Bool { photoFolder == true }
    public var source: String { isPhotoFolder ? "photo-folder" : takeoutKey == nil ? "apple-photos" : "google-takeout" }
    public private(set) var takeoutZone: String?
    public mutating func selectTakeoutZone(_ zone: TimeZone) throws {
        guard takeoutKey != nil, !unfinished || takeoutZone == zone.identifier else {
            throw TakeoutIssue.zone
        }
        takeoutZone = zone.identifier
    }
    public var videoResults: [String: Receipt]?
    // Up to which day this library is in this album, and the import that runs now. See LastImport.swift.
    public internal(set) var imported: ImportDays?
    public internal(set) var importRun: ImportRun?
    /// The library of an older computer that goes on here, until an import was reported. See LibraryDays.swift.
    public internal(set) var continued: AlbumLibrary?
    // A computer with a code. See ConnectedPerson.swift.
    public internal(set) var sendsFor: SendsFor?
    var seenPeople: Set<String>?
    /// Photos without names. See SearchMemory.swift.
    public var search: SearchMemory?
    var libraryAsked: Bool?
    /// Whether the last import could download from iCloud. Only a connected person's next import asks for this.
    public var downloads: Bool?
    public var pending: PendingBatch?
    var delivery: Delivery?
    var videoQueue: Delivery?
    public var processingOnAlbum: Bool { delivery?.sealed == true || delivery?.videoSources != nil }
    public func sameTransfer(as other: History) -> Bool {
        pending == other.pending && delivery == other.delivery && takeoutSelection == other.takeoutSelection
    }
    // Only the keyed source IDs the sender agreed to transfer. Never store the
    // comparison response, disputed IDs or skipped matches in the checkpoint.
    public internal(set) var takeoutSelection: Set<String>?
    public var unfinished: Bool { pending != nil || delivery != nil || takeoutSelection != nil }
    public func resumable(_ shots: [Shot]) -> [Shot] {
        guard let takeoutSelection else { return shots }
        return shots.filter { takeoutSelection.contains($0.id) }
    }
    private var senders: [String: String]?

    private func senderKey(_ album: AlbumInfo) -> String {
        if let id = album.albumId, !id.isEmpty { return "album:" + id }
        return "address:" + address
    }

    public func sender(for album: AlbumInfo) -> String? {
        guard let id = senders?[senderKey(album)] else { return nil }
        return album.senderOptions.first { $0.id == id }?.id
    }

    public mutating func chooseSender(_ id: String, for album: AlbumInfo) {
        guard album.recordsSenders == true else { return }
        let key = senderKey(album)
        if senders == nil { senders = [:] }
        senders?[key] = album.senderOptions.first { $0.id == id }?.id
    }
    public var policy = Policy()
    // Older histories contain IDs only. These display hints are local and
    // limited to included cards. Never retain excluded names or face crops.
    public private(set) var includedCards: [String: Person]?

    public mutating func rememberIncluded(in catalog: Catalog) {
        let included = policy.included
        includedCards = Dictionary(uniqueKeysWithValues:
            catalog.people.filter { included.contains($0.id) }.map { ($0.id, $0) })
    }

    public private(set) var address = ""
    public private(set) var receipts = [String: Receipt]()
    public init() {}

    private struct Memory: Codable, Sendable {
        let generation: Int?
        let aliases: [String:String]
        let receipts: [String:Receipt]
        let videos: [String:Receipt]?
        let selection: Policy?
        let labels: [String:Person]?
        let imported: ImportDays?
    }
    private var otherAlbums: [String:Memory]?
    public private(set) var albumId: String?
    public private(set) var generation: Int?

    public func matches(_ album: AlbumInfo) -> Bool {
        albumId == album.albumId && generation == album.generation
    }

    private mutating func clearPermission() {
        policy.rules = policy.rules.filter { $0.value == .exclude }
        policy.includePets = false
        policy.scanForPets = nil
        policy.aliases.removeAll()
        includedCards = nil
    }

    /// Keep library rules and exclusions local. Reuse an unfinished batch
    /// only in the same album generation, even when the address changed.
    public mutating func connect(_ newAddress: String, album: AlbumInfo) throws {
        let same = matches(album) && (albumId != nil || newAddress == address)
        guard !unfinished || same else { throw TransferError.changed }
        if !same {
            videoQueue = nil
            importRun = nil
            continued = nil
            sendsFor = nil
            libraryAsked = nil
            search = nil
            policy.found = nil
            if let id = albumId, id != album.albumId {
                if otherAlbums == nil { otherAlbums = [:] }
                otherAlbums?[id] = Memory(generation: generation, aliases: policy.aliases, receipts: receipts, videos: videoResults,
                                          selection: policy, labels: includedCards, imported: imported)
            }
            if albumId != nil || (!address.isEmpty && address != newAddress) { clearPermission() }
            let memory = album.albumId.flatMap { otherAlbums?.removeValue(forKey: $0) }
            if let memory, memory.generation == album.generation {
                if let saved = memory.selection {
                    let vetoes = policy.blocked
                    policy = saved
                    policy.found = nil
                    for card in vetoes { policy.rules[card] = .exclude }
                    includedCards = memory.labels?.filter { policy.included.contains($0.key) }
                }
                policy.aliases = memory.aliases.filter { policy.rules[$0.key]?.selected == true }
                receipts = memory.receipts
                videoResults = memory.videos
                imported = memory.imported
            } else {
                imported = nil
                policy.aliases.removeAll()
                receipts.removeAll()
                videoResults = nil
            }
        }
        address = newAddress
        albumId = album.albumId
        generation = album.generation
    }

    public mutating func connect(_ newAddress: String) {
        if newAddress != address {
            if !address.isEmpty { clearPermission() }
            address = newAddress
            albumId = nil
            generation = nil
            policy.aliases.removeAll()
            receipts.removeAll()
            videoResults = nil
            videoQueue = nil
            imported = nil
            importRun = nil
            continued = nil
            sendsFor = nil
            libraryAsked = nil
            search = nil
            policy.found = nil
            pending = nil
            delivery = nil
            takeoutSelection = nil
        }
    }

    public mutating func record(_ item: Shot, as result: Result) {
        guard let revision = item.revision else { return }
        receipts[item.id] = Receipt(revision: revision, result: result)
    }

    /// Import candidates always reach the fresh server check after local exclusions.
    public func applying(to library: Catalog) -> Catalog {
        var current = library
        for i in current.shots.indices where current.shots[i].known { current.shots[i].known = false }
        return current
    }

    /// Only for a review with independently verified, current visible links.
    public func markingReceipts(in library: Catalog) -> Catalog {
        var changed = library
        for i in changed.shots.indices {
            let item = changed.shots[i]
            guard let receipt = receipts[item.id], receipt.result != .failed, let revision = item.revision else { continue }
            changed.shots[i].known = revision <= receipt.revision
        }
        return changed
    }
}

public struct HistoryFile: Sendable {
    let file: URL
    private let takeout: Bool
    public init(package: URL, root: URL? = nil, takeout: Bool = false, photoFolder: Bool = false) throws {
        self.takeout = takeout || photoFolder
        let path = package.resolvingSymlinksInPath()
        let fm = FileManager.default
        let attrs = try fm.attributesOfItem(atPath: path.path)
        let volume = try path.resourceValues(forKeys: [.volumeUUIDStringKey]).volumeUUIDString
        guard let number = attrs[.systemFileNumber] as? NSNumber, let created = attrs[.creationDate] as? Date
        else { throw ImportProblem.unavailable }
        let key = "\(volume ?? path.path)|\(number)|\(created.timeIntervalSince1970)"
        let digest = SHA256.hash(data: Data(key.utf8)).map { String(format: "%02x", $0) }.joined()
        let base = try root ?? fm.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                       appropriateFor: nil, create: true)
        let folder = base.appendingPathComponent("OurDays", isDirectory: true)
        try fm.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: folder.path)
        file = folder.appendingPathComponent((photoFolder ? "folder-" : takeout ? "takeout-" : "") + digest + ".json")
    }

    // A pointer to a private checkpoint, never the address or continuation key.
    // The start screen can check an import without reopening the photo library.
    func markRecent() throws {
        let marker = file.deletingLastPathComponent().appendingPathComponent(".last-delivery")
        try Data(file.lastPathComponent.utf8).write(to: marker, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: marker.path)
    }

    private init(checkpoint: URL, takeout: Bool) {
        file = checkpoint
        self.takeout = takeout
    }

    public static func recent(root: URL? = nil) -> HistoryFile? {
        let fm = FileManager.default
        guard let base = root ?? fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first else { return nil }
        let folder = base.appendingPathComponent("OurDays", isDirectory: true)
        guard let name = try? String(contentsOf: folder.appendingPathComponent(".last-delivery"), encoding: .utf8),
              name.range(of: #"^(takeout-|folder-)?[a-f0-9]{64}\.json$"#, options: .regularExpression) != nil else { return nil }
        let path = folder.appendingPathComponent(name)
        guard (try? path.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink) == false else { return nil }
        let store = HistoryFile(checkpoint: path, takeout: name.hasPrefix("takeout-") || name.hasPrefix("folder-"))
        return (try? store.load().processingOnAlbum) == true ? store : nil
    }

    public func load() throws -> History {
        do {
            let result = try JSONDecoder().decode(History.self, from: Data(contentsOf: file))
            guard result.isPhotoFolder == file.lastPathComponent.hasPrefix("folder-"), takeout == (result.takeoutKey != nil) else { throw ImportProblem.changed }
            return result
        } catch CocoaError.fileReadNoSuchFile {
            var result = History()
            result.policy.media = .both
            if file.lastPathComponent.hasPrefix("folder-") { result.photoFolder = true }
            if takeout { result.takeoutKey = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) } }
            return result
        }
    }

    /// Persist the exact transfer scope before the wizard can be interrupted.
    /// A stale preview must never overwrite another window's checkpoint.
    public func beginTakeout(_ shots: [Shot], expected: History, album: AlbumInfo) throws -> History {
        var current = try load()
        guard takeout, !shots.isEmpty, current.library == expected.library,
              current.takeoutKey == expected.takeoutKey, current.address == expected.address,
              current.matches(album), expected.matches(album),
              current.sender(for: album) == expected.sender(for: album),
              current.takeoutZone == expected.takeoutZone, current.policy == expected.policy,
              current.sameTransfer(as: expected)
        else { throw TransferError.changed }
        if let scope = current.takeoutSelection {
            guard shots.allSatisfy({ scope.contains($0.id) }) else { throw TransferError.changed }
        } else {
            current.takeoutSelection = Set(shots.map(\.id))
            try save(current)
        }
        return current
    }

    // A second window or a completed transfer may have replaced this checkpoint.
    public func setAside(_ expected: History) throws -> History {
        var current = try load()
        guard expected.unfinished, current.library == expected.library,
              current.albumId == expected.albumId, current.generation == expected.generation,
              current.address == expected.address, current.sameTransfer(as: expected) else {
            throw TransferError.changed
        }
        current.pending = nil
        current.delivery = nil
        current.takeoutSelection = nil
        current.importRun = nil
        try save(current)
        return current
    }

    public func save(_ history: History) throws {
        guard history.isPhotoFolder == file.lastPathComponent.hasPrefix("folder-"), takeout == (history.takeoutKey != nil) else { throw ImportProblem.changed }
        try JSONEncoder().encode(history).write(to: file, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    }
}
