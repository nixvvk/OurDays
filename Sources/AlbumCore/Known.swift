import Foundation

extension AlbumClient {
    struct KnownRequest: Encodable {
        struct Photo: Encodable { let id, rev: String }
        let source = "apple-photos"
        let library: String
        let photos: [Photo]
    }

    func known(_ library: String, _ candidates: [ImportItem]) async throws -> Set<String> {
        struct Reply: Decodable { let known: [String] }
        var result = Set<String>()
        for start in stride(from: 0, to: candidates.count, by: 2_000) {
            let slice = candidates[start...].prefix(2_000)
            let query = KnownRequest(library: library, photos: slice.map {
                .init(id: $0.sourceID, rev: $0.rev)
            })
            let data = try await request("import/known", body: JSONEncoder().encode(query))
            let ids = try decode(Reply.self, data).known
            guard Set(ids).isSubset(of: Set(slice.map(\.sourceID))) else { throw TransferError.contract }
            result.formUnion(ids)
        }
        return result
    }
}
