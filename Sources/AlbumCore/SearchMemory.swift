import Foundation

/// What the history file keeps about the search for the family in photos without names.
public struct SearchMemory: Codable, Equatable, Sendable {
    /// The person's own choice. nil: on for a later import, off for the first one, where the names come first.
    public var on: Bool?
    /// "In the whole library", until that search is finished.
    public var whole = false
    /// The day of the oldest photo of the chosen days that a search did not get to. Only the next search goes back to it, not the import.
    public var since: Date?
    /// Ticked under "Perhaps your family" and not sent yet, so that nobody has to look through those photos again.
    public var ticked: Set<String>?
    /// Small copies of photos that are only in iCloud may be loaded for the search. Only the person ticks this.
    public var cloud: Bool?
    public init() {}

    /// After this many imports a photo that is not on this Mac no longer holds the day back.
    public static let imports = 3

    /// An import starts. `open`: photos of the search without an answer. `days`: the photos of the chosen days; after a search in the whole
    /// library only they decide about the day, because `whole` remembers the rest. `missed`: photos that were not on this Mac, with the
    /// number of imports before this one that missed them too.
    public mutating func began(whole: Bool, open: [Shot], days: Set<String>, missed: [String: Int]) {
        let waiting = open.filter { missed[$0.id].map { $0 + 1 < Self.imports } ?? true }
        since = waiting.filter { days.contains($0.id) }.compactMap(\.date).min()
        self.whole = whole && !waiting.isEmpty
    }
}

extension LookList {
    /// These photos were not on this Mac when an import started.
    public func missed(_ shots: [Shot]) throws {
        guard !shots.isEmpty else { return }
        var answers = try load()
        try append(shots.map { Line(id: $0.id, revision: Self.version($0), answer: .away, tries: answers.misses($0) + 1, scope: "") }, to: &answers)
    }
}
