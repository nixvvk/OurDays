import Foundation

// What the history file of a library keeps about a computer with a code, so that Start can greet the person before anything is read.
// The key is not here: it is only in the Keychain.

/// The person of the album for whom this computer sends.
public struct SendsFor: Codable, Equatable, Sendable {
    public let id, name: String
}

extension History {
    /// `member`: from the album, after it has proved who it is. nil: this computer sends without a code.
    public mutating func send(for member: String?, in album: AlbumInfo) {
        sendsFor = member.map { id in SendsFor(id: id, name: album.members.first { $0.id == id }?.name ?? id) }
    }

    /// The person has seen everybody who has a name now and went on to the preview. Only the cards are kept, without names.
    public mutating func remember(peopleIn library: Catalog) {
        seenPeople = (seenPeople ?? []).union(Self.named(library))
    }

    /// Nobody has looked at the people of this library yet.
    public var peopleUnseen: Bool { seenPeople == nil }

    /// Everybody with a name whom the person has not seen in this app. A pet alone sends nothing without a choice.
    public func newPeople(in library: Catalog) -> Set<String> { Self.named(library).subtracting(seenPeople ?? []) }

    private static func named(_ library: Catalog) -> Set<String> { Set(library.people.lazy.filter { !$0.unnamed && !$0.pet }.map(\.id)) }

    /// Something was imported from here before. The day of the last import can be unknown all the same: one photo that did not get through keeps it back.
    public var sentPhotos: Bool { receipts.values.contains { $0.result != .failed } }

    /// Photos that this computer has not handed over in their present version. The album still looks at each one again.
    public func unsent(_ shots: [Shot]) -> [Shot] {
        shots.filter { shot in
            guard let receipt = receipts[shot.id], receipt.result != .failed, let revision = shot.revision else { return true }
            return revision > receipt.revision
        }
    }
}

extension HistoryFile {
    /// The history of a library that was used before. Reads only: a first start leaves nothing behind.
    public static func kept(for package: URL, root: URL? = nil) -> History? {
        guard let base = root ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first,
              FileManager.default.fileExists(atPath: base.appendingPathComponent("OurDays").path),
              let store = try? HistoryFile(package: package, root: root), FileManager.default.fileExists(atPath: store.file.path)
        else { return nil }
        return try? store.load()
    }
}
