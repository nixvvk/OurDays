import Foundation

/// What Send may send. Photos keeps changing while a preview is open: new photos arrive, faces are found, somebody edits a photo.
/// So the library is read again, and of the photos that the person approved those go that are still there and still allowed.
/// Nothing is added that the person has not seen.
public struct ApprovedPhotos: Sendable {
    /// As they are in the library now, so that an edit, a new face or a new date counts.
    public let shots: [Shot]
    /// Deleted or hidden since then, or kept out by the rules now.
    public let gone: Int

    /// Throws `ImportProblem.peopleChanged` when a person of the rules is another one now. Then the rules may mean somebody else,
    /// and nobody but the person at the computer can say whom.
    public init(_ selection: [Shot], people: [Person], policy: Policy, now library: Catalog) throws {
        let before = Dictionary(people.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        guard policy.cardIssues(in: library, previous: before).isEmpty else { throw ImportProblem.peopleChanged }
        let approved = Dictionary(selection.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        var library = library
        for i in library.shots.indices {
            // What the search for pets saw holds for this very edit only.
            if let old = approved[library.shots[i].id], old.revision == library.shots[i].revision { library.shots[i].animal = old.animal }
        }
        let plan = policy.plan(library)
        guard !plan.paused else { throw ImportProblem.peopleChanged }
        shots = plan.ready.filter { approved[$0.id] != nil }
        gone = approved.count - shots.count
    }
}

extension ImportProblem {
    /// This one file cannot go now. Nothing is wrong with the others.
    var waitsForNextImport: Bool {
        switch self {
        case .notLocal, .itemChanged: return true
        default: return false
        }
    }
}
