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
        static func photo(_ shot: Shot) -> Self { .init(kind: .photo, id: shot.id, revision: shot.revision ?? shot.date) }
        static func video(_ clip: Clip) -> Self { .init(kind: .video, id: clip.sourceID, revision: clip.revision) }
    }
    private let file: URL
    private let scope: Scope
    private var omitted: [Scope: Set<Item>]
    init(file: URL, scope: Scope) throws {
        self.file = file
        self.scope = scope
        if FileManager.default.fileExists(atPath: file.path) {
            omitted = try JSONDecoder().decode([Scope: Set<Item>].self, from: Data(contentsOf: file))
        } else {
            omitted = [:]
        }
    }
    func includes(_ item: Item) -> Bool { omitted[scope]?.contains(item) != true }
    mutating func set(_ item: Item, included: Bool) throws {
        var next = omitted
        if included { next[scope]?.remove(item) }
        else { next[scope, default: []].insert(item) }
        let data = try JSONEncoder().encode(next)
        let temporary = file.deletingLastPathComponent().appendingPathComponent(UUID().uuidString)
        let manager = FileManager.default
        defer { try? manager.removeItem(at: temporary) }
        guard manager.createFile(atPath: temporary.path, contents: data, attributes: [.posixPermissions: 0o600]) else {
            throw CocoaError(.fileWriteUnknown)
        }
        if manager.fileExists(atPath: file.path) { _ = try manager.replaceItemAt(file, withItemAt: temporary) }
        else { try manager.moveItem(at: temporary, to: file) }
        omitted = next
    }
}

extension Wizard {
    func loadReview() throws {
        reviewChoices = nil
        guard let store, !demo else { return }
        let scope = ReviewChoices.Scope(library: history.library, album: history.albumId ?? history.address,
                                        generation: history.generation)
        reviewChoices = try ReviewChoices(file: store.looks.file.appendingPathExtension("review"), scope: scope)
    }

    func included(_ item: ReviewChoices.Item) -> Bool { reviewChoices?.includes(item) ?? true }

    func toggleReview(_ item: ReviewChoices.Item) {
        guard stage == .preview, !exporting, !comparing, !history.unfinished else { return }
        do {
            let selected = included(item)
            try reviewChoices?.set(item, included: !selected)
        } catch {
            message = previewText("Could not save your choice. Check free space and try again.",
                                  "Не вдалося зберегти вибір. Перевірте вільне місце й повторіть спробу.")
        }
    }

    var showsReview: Bool { reviewChoices != nil && !history.unfinished && !demo }

    var reviewedClips: [Clip] { (videos?.ready ?? []).filter { included(.video($0)) } }
    var reviewedPhotos: [Shot] { plan.ready.filter { included(.photo($0)) } }

    // Keep unticked items visible. Confirmed repeats and disputes never become
    // selectable again through a review tick.
    var reviewCandidates: [Shot] {
        guard !videoOnly else { return [] }
        let items = returning ? history.unsent(plan.ready) : plan.ready
        if album == nil || repeatCheck.checked.isEmpty { return items }
        return items.filter { !repeatCheck.matches.contains($0.id) && !repeatCheck.disputed.contains($0.id) }
    }
}
