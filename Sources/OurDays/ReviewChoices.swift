import Foundation
import AlbumCore

/// A review can only narrow the current selection. The caller supplies
/// eligible items again after each scan, including any new exclusions.
struct ReviewChoices {
    struct Scope: Codable, Hashable {
        let library: String
        let album: String?
        let generation: Int?
    }
    struct Item: Codable, Hashable {
        enum Kind: String, Codable { case photo, video }
        let kind: Kind
        let id: String
        let revision: Date?
        // The date is display metadata. An edit must never restore a tick.
        static func == (lhs: Self, rhs: Self) -> Bool { lhs.kind == rhs.kind && lhs.id == rhs.id }
        func hash(into hasher: inout Hasher) {
            hasher.combine(kind)
            hasher.combine(id)
        }
        static func photo(_ shot: Shot) -> Self { .init(kind: .photo, id: shot.id, revision: shot.revision ?? shot.date) }
        static func video(_ clip: Clip) -> Self { .init(kind: .video, id: clip.sourceID, revision: clip.revision) }
    }
    private let file: URL
    private let scope: Scope
    private var omitted: [Scope: Set<Item>]
    private(set) var reset = false

    // Decode the original generation-specific keys separately, then union
    // them. Decoding them as identical dictionary keys could lose omissions.
    init(file: URL, scope input: Scope, address: String? = nil) throws {
        self.file = file
        scope = Scope(library: input.library, album: input.album, generation: nil)
        omitted = [:]
        let manager = FileManager.default
        let data: Data
        do { data = try Data(contentsOf: file) }
        catch CocoaError.fileReadNoSuchFile { return }
        do {
            let saved = try JSONDecoder().decode([Scope: Set<Item>].self, from: data)
            for (key, items) in saved {
                let stable = Scope(library: key.library, album: key.album, generation: nil)
                omitted[stable, default: []].formUnion(items)
            }
        } catch is DecodingError {
            try manager.moveItem(at: file, to: file.appendingPathExtension("damaged-" + UUID().uuidString))
            reset = true
            return
        }
        // Bind local choices once to the first connected album. Do not
        // carry them into a different album that later uses this address.
        if let address, input.album?.isEmpty == false {
            var changed = false
            for name in Set<String?>([nil, "", address]) {
                let local = Scope(library: input.library, album: name, generation: nil)
                if local != scope, let items = omitted.removeValue(forKey: local) {
                    omitted[scope, default: []].formUnion(items)
                    changed = true
                }
            }
            if changed { try save(omitted) }
        }
    }
    var exclusions: Set<Item> { omitted[scope] ?? [] }
    func includes(_ item: Item) -> Bool { omitted[scope]?.contains(item) != true }
    mutating func set(_ item: Item, included: Bool) throws {
        var next = omitted
        if included { next[scope]?.remove(item) }
        else { next[scope, default: []].insert(item) }
        try save(next)
        omitted = next
    }
    private func save(_ next: [Scope: Set<Item>]) throws {
        let data = try JSONEncoder().encode(next)
        let temporary = file.deletingLastPathComponent().appendingPathComponent(UUID().uuidString)
        let manager = FileManager.default
        defer { try? manager.removeItem(at: temporary) }
        guard manager.createFile(atPath: temporary.path, contents: data, attributes: [.posixPermissions: 0o600]) else {
            throw CocoaError(.fileWriteUnknown)
        }
        if manager.fileExists(atPath: file.path) { _ = try manager.replaceItemAt(file, withItemAt: temporary) }
        else { try manager.moveItem(at: temporary, to: file) }
    }
}

extension Wizard {
    func loadReview() throws {
        guard let store, !demo else { reviewChoices = nil; return }
        let scope = ReviewChoices.Scope(library: history.library, album: history.albumId ?? history.address,
                                        generation: history.generation)
        reviewChoices = try ReviewChoices(file: store.looks.file.appendingPathExtension("review"), scope: scope,
                                          address: history.address)
    }

    func included(_ item: ReviewChoices.Item) -> Bool { reviewChoices?.includes(item) ?? true }

    func reviewTick(_ item: ReviewChoices.Item) -> Bool {
        guard included(item) else { return false }
        if item.kind == .photo, let search, search.isOn, search.unsure.contains(item.id) {
            return search.chosen.contains(item.id)
        }
        return true
    }

    var gridPhotos: [ReviewChoices.Item] {
        let photos = reviewCandidates.map(ReviewChoices.Item.photo)
        guard let search, search.isOn, !search.sure.isEmpty || !search.unsure.isEmpty else { return photos }
        var seen = Set(photos.map(\.id))
        let found = (search.sure.sorted() + search.unsure).filter { seen.insert($0).inserted }
        return photos + found.map { .init(kind: .photo, id: $0, revision: nil) }
    }

    func toggleReview(_ item: ReviewChoices.Item) {
        guard stage == .preview, !exporting, !comparing, !history.unfinished else { return }
        do {
            let selected = reviewTick(item)
            try reviewChoices?.set(item, included: !selected)
            guard item.kind == .photo, search?.isOn == true else { return }
            if search?.unsure.contains(item.id) == true {
                search?.choose(item.id)
                rememberTicks()
            } else if search?.sure.contains(item.id) == true {
                if selected { search?.omittedSure.insert(item.id) }
                else { search?.omittedSure.remove(item.id) }
            }
        } catch {
            message = previewText("Could not save your choice. Check free space and try again.",
                                  "Не вдалося зберегти вибір. Перевірте вільне місце й повторіть спробу.")
        }
    }

    var showsReview: Bool { reviewChoices != nil && !history.unfinished && !demo }

    var reviewedClips: [Clip] {
        let ready = videos?.ready ?? []
        guard let excluded = reviewChoices?.exclusions, !excluded.isEmpty else { return ready }
        return ready.filter { !excluded.contains(.video($0)) }
    }

    var reviewedPhotos: [Shot] {
        let ready = plan.ready
        guard let excluded = reviewChoices?.exclusions, !excluded.isEmpty else { return ready }
        return ready.filter { !excluded.contains(.photo($0)) }
    }

    // Keep unticked items visible. Confirmed repeats and disputes never become
    // selectable again through a review tick.
    var reviewCandidates: [Shot] {
        guard !videoOnly else { return [] }
        let items = returning ? history.unsent(plan.ready) : plan.ready
        if album == nil || repeatCheck.checked.isEmpty { return items }
        return items.filter { !repeatCheck.matches.contains($0.id) && !repeatCheck.disputed.contains($0.id) }
    }
}
