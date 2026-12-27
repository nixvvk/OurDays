import Foundation

extension AlbumClient {
    public func suggest(_ people: [NewMember], to album: AlbumInfo) async throws {
        guard address.url.scheme == "http", album.suggestMembers == true,
              let albumId = album.albumId, let generation = album.generation,
              (1...40).contains(people.count), people.count + album.members.count <= 40,
              people.allSatisfy({ $0.group != "friends" }) else { throw TransferError.contract }
        let entries = people.map { ["name": $0.name, "kind": $0.kind, "group": $0.group] }
        let body = try JSONSerialization.data(withJSONObject: [
            "albumId": albumId, "generation": generation, "entries": entries
        ])
        struct Receipt: Decodable { let ok: Bool }
        let reply = try await request("import/suggestions", body: body)
        guard try JSONDecoder().decode(Receipt.self, from: reply).ok else { throw TransferError.contract }
    }
}
