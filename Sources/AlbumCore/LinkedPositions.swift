import Foundation

/// In-memory scope of one review. The caller must supply only current, unique
/// links to visible photos, keyed by the full PhotoKit ID. An import receipt
/// alone can also mean a dismissal or removal. It never establishes a link.
public struct LinkedPositionReview: Sendable {
    private let library: String
    private let address: String
    private let album: AlbumInfo
    private let policy: Policy
    private let approved: [String: Shot]

    public init(reviewed: [Shot], visibleLinks: [String: Date], history: History,
                policy: Policy, album: AlbumInfo) throws {
        guard !history.address.isEmpty, history.policy == policy else { throw ImportProblem.changed }
        var shots = [String: Shot]()
        var assets = Set<String>()
        for shot in reviewed {
            let key = shot.id.prefix(while: { $0 != "/" }).uppercased()
            guard !key.isEmpty, assets.insert(key).inserted,
                  let revision = shot.revision, visibleLinks[shot.id] == revision,
                  Self.eligible(shot, history, policy) else { throw ImportProblem.changed }
            shots[shot.id] = shot
        }
        self.library = history.library
        self.address = history.address
        self.album = album
        self.policy = policy
        self.approved = shots
    }

    private static func eligible(_ shot: Shot, _ history: History, _ policy: Policy) -> Bool {
        guard policy.conflicts.isEmpty, policy.evaluate(shot) == .known, let receipt = history.receipts[shot.id],
              receipt.result == .confirmed, receipt.revision == shot.revision else { return false }
        return true
    }

    private func matches(_ current: History, _ rules: Policy, _ info: AlbumInfo) -> Bool {
        library == current.library && address == current.address && album.sameDestination(as: info) &&
            policy == rules && rules == current.policy
    }

    public func requests(history: History, policy: Policy, album: AlbumInfo) throws -> [Shot] {
        guard matches(history, policy, album),
              approved.values.allSatisfy({ Self.eligible($0, history, policy) })
        else { throw ImportProblem.changed }
        return Array(approved.values)
    }

    /// Use the same fresh, visible scan as the new imports. Missing, changed
    /// and adjusted assets are omitted. No photo is made eligible for upload.
    public func positions(in catalog: Catalog, index: PeopleIndex, adjusted: Set<String>,
                          history: History, policy: Policy, album: AlbumInfo)
        -> [String: [String: PeopleIndex.Region]] {
        guard matches(history, policy, album) else { return [:] }
        var result = [String: [String: PeopleIndex.Region]]()
        for shot in catalog.shots where approved[shot.id] == shot && !adjusted.contains(shot.id) {
            guard Self.eligible(shot, history, policy) else { continue }
            var local = shot
            local.known = false
            let members = index.memberPositions(for: local, policy: policy, album: album)
            if !members.isEmpty { result[shot.id] = members }
        }
        return result
    }
}
