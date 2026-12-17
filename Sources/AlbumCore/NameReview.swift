import Foundation
import CryptoKit

extension AlbumInfo {
    public var canCheckNames: Bool {
        update == 1 && albumId != nil && generation != nil && catalogRevision != nil
            && (pageSize ?? 0) > 0 && updateModes?.contains("names") == true
    }
}

/// A dedicated ephemeral session. No batch, transfer or image API is available here.
public actor NameReview {
    public struct Row: Decodable, Sendable {
        public let index: Int
        public let status: String
        public let ref: String?
        public let members: [String]?
        public let link: Bool?
    }
    public struct Page: Decodable, Sendable {
        public let results: [Row]
        let token: String
    }
    public struct Receipt: Decodable, Sendable {
        public let operation: String
        public let photos, names, links: Int
        public let undone: Bool?
    }
    private struct Entry: Encodable {
        let id, rev: String
        let members: [String]
        let sha: String?
    }
    private struct Reply: Decodable { let ok: Bool }
    private let client: AlbumClient
    private let album: AlbumInfo
    private let albumId: String
    private let generation: Int
    private var signedIn = false
    private var pending: Data?
    private var page: Page?

    public init(address: String, album: AlbumInfo, transport: AlbumClient.Exchange? = nil) throws {
        guard try AlbumAddress(address).url.scheme == "https", album.canCheckNames,
              let id = album.albumId, let generation = album.generation else { throw TransferError.disabled }
        self.album = album
        albumId = id
        self.generation = generation
        client = try AlbumClient(address, privateLogin: true, transport: transport)
    }

    private func post<T: Decodable>(_ path: String, _ body: Data) async throws -> T {
        guard body.count <= 2 * 1024 * 1024 else { throw TransferError.contract }
        let url = client.address.url
        let origin = url.port == 443 ? "https://" + (url.host ?? "") : url.absoluteString
        return try client.decode(T.self, await client.request("admin/" + path, body: body, headers: ["Origin":origin]))
    }

    private func current() async throws -> AlbumInfo {
        let info = try await client.info()
        guard info.canCheckNames, album.createMembers == info.createMembers, album.sameDestination(as: info) else { throw TransferError.changed }
        return info
    }

    public func login(name: String, password: String) async throws {
        _ = try await current()
        let reply: Reply = try await post("login", JSONEncoder().encode(["name":name,"password":password]))
        guard reply.ok else { throw TransferError.contract }
        signedIn = true
    }

    public func close() async {
        page = nil
        pending = nil
        signedIn = false
        let _: Reply? = try? await post("logout", Data("{}".utf8))
    }

    public func preview(_ shots: [Shot], history: History,
                        local: (@Sendable (Shot) throws -> Data?)? = nil,
                        verify: @Sendable () throws -> Void) async throws -> Page {
        struct Query: Encodable {
            let albumId, library: String
            let source: String
            let generation, catalogRevision: Int
            let photos: [Entry]
        }
        page = nil
        guard signedIn, pending == nil, !shots.isEmpty, history.matches(album),
              history.address == client.address.url.absoluteString,
              Set(shots.map(\.id)).count == shots.count,
              shots.count <= min(album.pageSize ?? 0, 2000),
              local == nil || album.updateModes?.contains("exact") == true else { throw TransferError.changed }
        try verify()
        let rows = try shots.map { shot -> Entry in
            try Task.checkCancellation()
            let item = try ImportItem(shot, policy: history.policy)
            let sha = try local?(shot).map { SHA256.hash(data: $0).map { String(format: "%02x", $0) }.joined() }
            return Entry(id:item.sourceID, rev:item.rev, members:item.members, sha:sha)
        }
        let fresh = try await current()
        guard signedIn, let revision = fresh.catalogRevision, shots.count <= (fresh.pageSize ?? 0),
              local == nil || fresh.updateModes?.contains("exact") == true else { throw TransferError.changed }
        if local != nil { try verify() }
        let query = Query(albumId:albumId, library:history.library, source:history.source, generation:generation,
                          catalogRevision:revision, photos:rows)
        let result: Page = try await post("import/update/preview", JSONEncoder().encode(query))
        var seen = Set<String>()
        guard result.results.count == rows.count, !result.token.isEmpty else { throw TransferError.contract }
        for (i, row) in result.results.enumerated() {
            guard row.index == i else { throw TransferError.contract }
            if row.status == "add" {
                guard let ref = row.ref, !ref.isEmpty, seen.insert(ref).inserted,
                      let names = row.members, Set(names).isSubset(of: rows[i].members),
                      let link = row.link, link || !names.isEmpty,
                      !link || rows[i].sha != nil else { throw TransferError.contract }
            } else if row.ref != nil || !["unchanged","unverified","review"].contains(row.status) {
                throw TransferError.contract
            }
        }
        page = result
        return result
    }

    public func approve(_ refs: Set<String>, verify: @Sendable () throws -> Void) async throws -> Receipt {
        struct Approval: Encodable {
            let albumId, token, operation: String
            let generation: Int
            let refs: [String]
        }
        guard signedIn, pending == nil, let page, !refs.isEmpty,
              refs.isSubset(of: page.results.compactMap(\.ref)) else { throw TransferError.changed }
        pending = try JSONEncoder().encode(Approval(albumId:albumId, token:page.token, operation:UUID().uuidString,
                                                   generation:generation, refs:refs.sorted()))
        return try await retry(verify:verify)
    }

    public func retry(verify: @Sendable () throws -> Void) async throws -> Receipt {
        guard signedIn, let pending else { throw TransferError.changed }
        try verify()
        let receipt: Receipt = try await post("import/update/apply",pending)
        self.pending = nil
        page = nil
        return receipt
    }

    private struct Action: Encodable {
        let albumId: String
        let generation: Int
        let operation: String?
    }
    public func history() async throws -> [Receipt] {
        struct Log: Decodable { let operations: [Receipt] }
        guard signedIn else { throw TransferError.disabled }
        let data = try JSONEncoder().encode(Action(albumId:albumId,generation:generation,operation:nil))
        let log: Log = try await post("import/update/history",data)
        return log.operations
    }
    public func undo(_ operation: String) async throws {
        struct Undo: Decodable { let undone: Bool }
        guard signedIn else { throw TransferError.disabled }
        let data = try JSONEncoder().encode(Action(albumId:albumId,generation:generation,operation:operation))
        let reply: Undo = try await post("import/update/undo",data)
        guard reply.undone else { throw TransferError.contract }
        pending = nil
        page = nil
    }
}

/// A local, preview-only exclusion. A match never grants permission to change a name or link.
/// The original plan remains intact for a fresh exclusion check immediately before sending.
public struct TakeoutRepeat: Sendable {
    public private(set) var checked = Set<String>()
    public private(set) var matches = Set<String>()
    public private(set) var disputed = Set<String>()
    public init() {}

    public mutating func record(_ shots: [Shot], page: NameReview.Page) throws {
        guard shots.count == page.results.count, Set(shots.map(\.id)).count == shots.count,
              page.results.enumerated().allSatisfy({ $0.offset == $0.element.index }) else {
            throw TransferError.contract
        }
        for (shot, row) in zip(shots, page.results) {
            checked.insert(shot.id)
            matches.remove(shot.id)
            disputed.remove(shot.id)
            switch row.status {
            case "unchanged", "add": matches.insert(shot.id)
            case "unverified": break
            default: disputed.insert(shot.id)
            }
        }
    }

    public func remaining(_ shots: [Shot]) -> [Shot] {
        guard !checked.isEmpty else { return shots }
        return shots.filter { checked.contains($0.id) && !matches.contains($0.id) && !disputed.contains($0.id) }
    }
}


public struct NewMember: Encodable, Sendable, Equatable {
    public let name, kind, group, sourceKey: String
    public init(card: Person, group: String, library: String) throws {
        name = card.name.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        kind = card.pet ? "pet" : "person"
        guard !card.unnamed, !name.isEmpty, name.unicodeScalars.count <= 40,
              !card.name.unicodeScalars.contains(where: {
                  CharacterSet.controlCharacters.union(CharacterSet(charactersIn:"<>,")).contains($0)
              }), !library.isEmpty, !card.id.isEmpty,
              (card.pet ? ["pets"] : ["family","friends","relatives"]).contains(group)
        else { throw TransferError.contract }
        self.group = group
        sourceKey = SHA256.hash(data: Data((library + "\0" + card.id).utf8))
            .map { String(format: "%02x", $0) }.joined()
    }
}

extension NameReview {
    /// Use the same short-lived HTTPS session as the private name review.
    /// No source library ID, card ID, password or cookie enters the member list.
    public func addMembers(_ proposed: [NewMember]) async throws -> (AlbumInfo, [Member]) {
        struct Request: Encodable { let albumId: String; let generation: Int; let members: [NewMember] }
        struct Response: Decodable { let members: [Member] }
        guard signedIn, album.createMembers == true, !proposed.isEmpty,
              album.members.count + proposed.count <= 40,
              Set(proposed.map(\.sourceKey)).count == proposed.count else { throw TransferError.disabled }
        _ = try await current()
        let scope = Request(albumId:albumId, generation:generation, members:proposed)
        let result: Response = try await post("import/members", JSONEncoder().encode(scope))
        let latest = try await client.info()
        guard latest.albumId == albumId, latest.generation == generation, latest.album == album.album,
              latest.recordsSenders == album.recordsSenders, latest.contract == album.contract,
              latest.createMembers == true, latest.canCheckNames,
              latest.members == album.members + result.members.filter({ !album.members.contains($0) }),
              Set(latest.members.map(\.id)).count == latest.members.count,
              result.members.count == proposed.count, Set(result.members.map(\.id)).count == proposed.count,
              zip(result.members, proposed).allSatisfy({ member, proposal in
                  member.kind == proposal.kind && (album.members.contains(member) ||
                      (member.name == proposal.name && member.group == proposal.group))
              }) else { throw TransferError.changed }
        return (latest, result.members)
    }
}
