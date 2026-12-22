import Foundation

extension AlbumClient {
    struct KnownRequest: Encodable {
        struct Photo: Encodable { let id, rev: String }
        let source: String
        let library: String
        let photos: [Photo]
    }

    private struct KnownReply: Decodable {
        struct Refusal: Decodable { let id, reason: String }
        let known: [String]
        let older: [String]?
        let refused: [Refusal]?
    }

    func known<T: SourceRevision>(_ library: String, source: String, _ candidates: [T]) async throws -> Set<String> {
        try await knownDetails(library, source: source, candidates).all
    }

    struct Matches {
        var current = Set<String>()
        var older = Set<String>()
        var refused = Set<String>()
        var all: Set<String> { current.union(older).union(refused) }
    }

    func knownDetails<T: SourceRevision>(_ library: String, source: String, _ candidates: [T]) async throws -> Matches {
        var result = Matches()
        for start in stride(from: 0, to: candidates.count, by: 2_000) {
            let slice = candidates[start...].prefix(2_000)
            let query = KnownRequest(source: source, library: library, photos: slice.map {
                .init(id: $0.sourceID, rev: $0.rev)
            })
            let data = try await request("import/known", body: JSONEncoder().encode(query))
            let response = try decode(KnownReply.self, data)
            let ids = response.known + (response.older ?? []) + (response.refused ?? []).map(\.id)
            guard Set(ids).count == ids.count, Set(ids).isSubset(of: Set(slice.map(\.sourceID))) else { throw TransferError.contract }
            result.current.formUnion(response.known)
            result.older.formUnion(response.older ?? [])
            result.refused.formUnion((response.refused ?? []).map(\.id))
        }
        return result
    }
}

/// A complete V2 response concerns source revisions, not visible album contents.
public struct LibraryComparison: Sendable {
    private let destination: String
    private let matches: Int

    public func count(at address: String) -> Int? {
        destination == address ? matches : nil
    }

    public static func check(_ shots: [Shot], history: History,
                             client: AlbumClient) async throws -> LibraryComparison {
        guard !shots.isEmpty, history.address == client.address.url.absoluteString else {
            throw TransferError.changed
        }
        let items = try shots.map { try SelectedRevision($0, policy: history.policy) }
        guard Set(items.map(\.sourceID)).count == items.count else { throw TransferError.changed }
        // Never expose a zero or partial result if a later page fails.
        let known = try await client.known(history.library, source: history.source, items)
        return Self(destination: history.address, matches: known.count)
    }
}
