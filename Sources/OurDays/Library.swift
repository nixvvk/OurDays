import AlbumCore
import Foundation
import Photos

struct SourceLibrary: Sendable {
    let package: URL
    var takeout: TakeoutLibrary?

    // PhotoKit identifiers are opaque. Support only libraries whose asset
    // UUIDs can actually be matched to the local identifiers on this Mac.
    func scan(savedCards: Set<String> = []) throws -> Catalog {
        if let takeout { return takeout.catalog }
        return try scan(namedCards: [:], savedCards: savedCards).catalog
    }

    private func scan(namedCards: [String: Set<String>], savedCards: Set<String> = []) throws
        -> (catalog: Catalog, index: PeopleIndex, adjusted: Set<String>) {
        guard PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized
        else { throw ImportProblem.access }
        guard package.pathExtension.lowercased() == "photoslibrary" else { throw ImportProblem.unavailable }
        let db = package.appendingPathComponent("database/Photos.sqlite")
        let index = try PeopleIndex.read(database: db, namedCards: namedCards, savedCards: savedCards)
        let options = PHFetchOptions()
        options.includeHiddenAssets = false
        options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
        let assets = PHAsset.fetchAssets(with: .image, options: options)
        var shots = [Shot]()
        var crops = FaceExamples()
        var unmatched = 0
        var available = Set<String>()
        var adjusted = Set<String>()
        assets.enumerateObjects { asset, _, stop in
            if Task.isCancelled { stop.pointee = true; return }
            guard !asset.isHidden else { return }
            let id = asset.localIdentifier
            let key = id.prefix(while: { $0 != "/" }).uppercased()
            guard index.assets.contains(key) else { unmatched += 1; return }
            let cards = index.membership[key] ?? []
            if namedCards[key] != nil, asset.hasAdjustments { adjusted.insert(id) }
            available.formUnion(cards)
            var shot = Shot(id: id, cards: cards)
            shot.petCards = cards.intersection(index.pets)
            shot.unnamed = index.unnamed.contains(key)
            shot.nameless = !cards.contains { index.names[$0] != nil }
            shot.date = asset.creationDate
            shot.revision = asset.modificationDate
            shot.width = asset.pixelWidth
            shot.height = asset.pixelHeight
            if let point = asset.location?.coordinate {
                shot.location = Coordinates(latitude: point.latitude, longitude: point.longitude)
            }
            shot.favorite = asset.isFavorite
            shot.screenshot = asset.mediaSubtypes.contains(.photoScreenshot)
            if let regions = index.regions[key] { crops.add(shot, regions: regions) }
            shots.append(shot)
        }
        try Task.checkCancellation()
        guard !index.names.isEmpty || !index.groups.isEmpty else { throw ImportProblem.noNames }
        guard !available.isEmpty else { throw ImportProblem.mismatch }
        let people = available.compactMap { id in
            index.names[id].map { Person(id: id, name: $0, pet: index.pets.contains(id)) }
        }.sorted { ($0.name, $0.id) < ($1.name, $1.id) }
        let groups = available.intersection(index.groups).map {
            Person(id: $0, name: "Unnamed group", pet: index.pets.contains($0), unnamed: true)
        }
        var result = try Catalog(people: people, indexedShots: shots, unmatched: unmatched)
        let counts = result.counts
        result.people += groups.sorted {
            (-(counts[$0.id] ?? 0), $0.id) < (-(counts[$1.id] ?? 0), $1.id)
        }
        for id in savedCards.subtracting(available) {
            result.unavailableNames[id] = index.names[id] ?? index.savedNames[id]
        }
        result.crops = crops
        return (result, index, adjusted)
    }

    // Never use a saved identifier as proof that the asset is still visible.
    static func visibleAsset(_ id: String) -> PHAsset? {
        let options = PHFetchOptions()
        options.includeHiddenAssets = false
        guard let asset = PHAsset.fetchAssets(withLocalIdentifiers: [id], options: options).firstObject,
              !asset.isHidden else { return nil }
        return asset
    }

    func image(_ shot: Shot, network: Bool, includingArchived: Bool = false) throws -> CurrentFile {
        guard !shot.hidden else { throw ImportProblem.changed }
        if let takeout { return try takeout.image(shot, includingArchived: includingArchived) }
        guard PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized
        else { throw ImportProblem.access }
        guard let asset = Self.visibleAsset(shot.id), !asset.mediaSubtypes.contains(.photoScreenshot),
              asset.creationDate == shot.date, asset.modificationDate == shot.revision
        else { throw ImportProblem.itemChanged }
        let options = PHImageRequestOptions()
        options.isSynchronous = true
        options.isNetworkAccessAllowed = network
        options.deliveryMode = .highQualityFormat
        options.version = .current
        var inCloud = false
        var type: String?
        var data: Data?
        PHImageManager.default().requestImageDataAndOrientation(for: asset, options: options) { bytes, uti, _, info in
            let error = info?[PHImageErrorKey] as? NSError
            inCloud = (info?[PHImageResultIsInCloudKey] as? Bool) == true ||
                (error?.domain == PHPhotosErrorDomain && error?.code == PHPhotosError.Code.networkAccessRequired.rawValue)
            type = uti
            data = bytes
        }
        if data == nil && inCloud && !network { throw ImportProblem.notLocal }
        guard let data else { throw ImportProblem.noImage }
        // An iCloud download may outlive the user's change in Photos.
        guard let current = Self.visibleAsset(shot.id), current.modificationDate == shot.revision
        else { throw ImportProblem.itemChanged }
        return try CurrentFile(bytes: data, type: type)
    }

    /// The approved photos as they may go now. An export does not change by itself, so there every difference still stops the import.
    func approved(_ selection: [Shot], people: [Person], policy: Policy, history: History) throws -> ApprovedPhotos? {
        guard takeout == nil else {
            try verify(selection: selection, people: people, policy: policy, history: history)
            return nil
        }
        let library = try scan(savedCards: policy.included.union(policy.blocked))
        return try ApprovedPhotos(selection, people: people, policy: policy, now: history.applying(to: library))
    }

    // Contract 2 has no face field. Existing callers leave positionsFor nil.
    // A future importer can request positions from the very same verified scan.
    @discardableResult
    func verify(selection: [Shot], people: [Person], policy: Policy, history: History,
                positionsFor album: AlbumInfo? = nil, linked: LinkedPositionReview? = nil)
        throws -> [String: [String: PeopleIndex.Region]] {
        guard selection.allSatisfy({ policy.permitsSource($0) && (policy.includesDate($0.date) || policy.isFound($0)) }) else { throw ImportProblem.changed }
        var requests = [String: Set<String>]()
        if let album {
            let included = policy.included
            let prior = try linked?.requests(history: history, policy: policy, album: album) ?? []
            for shot in selection + prior {
                let cards = shot.cards.intersection(included).subtracting(shot.petCards)
                guard !cards.isEmpty else { continue }
                let key = shot.id.prefix(while: { $0 != "/" }).uppercased()
                guard requests[key] == nil else { throw ImportProblem.changed }
                requests[key] = cards
            }
        }
        let scan = try takeout == nil ? scan(namedCards: requests) : nil
        let catalog: Catalog
        if let takeout {
            guard album == nil, linked == nil, history.policy == policy else { throw ImportProblem.changed }
            catalog = try policy.typed(takeout.checkedCatalog(history: history))
        } else if let scan {
            catalog = scan.catalog
        } else { throw ImportProblem.changed }
        var fresh = linked == nil ? history.applying(to: catalog) : history.markingReceipts(in: catalog)
        let recognized = Dictionary(uniqueKeysWithValues: selection.map { ($0.id, $0) })
        for i in fresh.shots.indices {
            if let approved = recognized[fresh.shots[i].id], approved.revision == fresh.shots[i].revision {
                fresh.shots[i].animal = approved.animal
            }
        }
        let current = policy.plan(fresh)
        guard !current.paused, people == fresh.people,
              Dictionary(uniqueKeysWithValues: current.ready.map { ($0.id, $0) })
                == Dictionary(uniqueKeysWithValues: selection.map { ($0.id, $0) })
        else { throw ImportProblem.changed }
        guard let album, let scan else { return [:] }
        var positions = linked?.positions(in: fresh, index: scan.index, adjusted: scan.adjusted,
                                          history: history, policy: policy, album: album) ?? [:]
        for shot in current.ready where !scan.adjusted.contains(shot.id) {
            let members = scan.index.memberPositions(for: shot, policy: policy, album: album)
            if !members.isEmpty { positions[shot.id] = members }
        }
        return positions
    }

    func prepare(selection: [Shot], selected: Set<String>? = nil, people: [Person], policy: Policy, history: History, parent: URL,
                 download: Bool, updates: @escaping @Sendable (Report) -> Void) throws -> Report {
        let selection = try approved(selection, people: people, policy: policy, history: history)?.shots ?? selection
        try Task.checkCancellation()
        let folder = try LocalCopies.destination(in: parent)
        var report = Report(folder: folder)
        updates(report)
        let names = Dictionary(uniqueKeysWithValues: people.filter { !$0.unnamed }.map { ($0.id, $0.name) })
        let included = policy.included
        var entries = [Entry]()
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        func save() throws {
            let bytes = try encoder.encode(entries)
            try bytes.write(to: folder.appendingPathComponent("manifest.json"), options: .atomic)
        }
        defer { try? save() }
        for item in selection where selected?.contains(item.id) != false {
            if Task.isCancelled { report.stopped = true; break }
            let rendered: CurrentFile
            do {
                rendered = try autoreleasepool { try image(item, network: download, includingArchived: policy.includesArchived) }
            } catch ImportProblem.changed { throw ImportProblem.changed }
              catch ImportProblem.access { throw ImportProblem.access }
              catch {
                report.failed += 1
                updates(report)
                continue
            }
            if Task.isCancelled { report.stopped = true; break }
            let tags = item.cards.intersection(included).compactMap { names[$0] }.sorted()
            entries.append(try rendered.write(to: folder, number: entries.count + 1, shot: item, people: tags))
            report.written += 1
            if entries.count.isMultiple(of: 50) { try save() }
            updates(report)
        }
        try save()
        return report
    }
}

struct Report: Sendable {
    var folder: URL?
    var written = 0
    var failed = 0
    var stopped = false
    var completed: Int { written + failed }
}
