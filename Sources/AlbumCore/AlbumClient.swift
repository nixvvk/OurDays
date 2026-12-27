import Foundation

public enum TransferError: LocalizedError, Sendable {
    case petReviewUnavailable, recognitionUnavailable, emptyFolder
    case address, connection, certificate, contract, server(String), rejected(String), disabled, changed
    public var errorDescription: String? {
        switch self {
        case .address: return "Enter the album’s HTTPS address. HTTP requires a private IPv4 address or loopback."
        case .connection: return "Cannot reach this album. Check Wi-Fi and System Settings → Privacy & Security → Local Network, then refresh."
        case .certificate: return "The Mac could not verify the album certificate. Check the address and certificate trust."
        case .contract: return "The album returned an unexpected response. Check that it supports import version 2."
        case let .server(text), let .rejected(text): return text
        case .disabled: return "This album is not accepting uploads yet. Check the admin page and try again."
        case .emptyFolder:
            return Locale.preferredLanguages.first?.hasPrefix("uk") == true
                ? "У папці немає доступних фото. Виберіть папку з локальними фотографіями."
                : "No readable photos in this folder. Choose a folder with photos stored on this Mac."
        case .recognitionUnavailable:
            return Locale.preferredLanguages.first?.hasPrefix("uk") == true
                ? "Спочатку оновіть сервер альбому для імпорту без імен. Фото не надіслано."
                : "Update the album server to import photos without names. No photos sent."
        case .petReviewUnavailable:
            return Locale.preferredLanguages.first?.hasPrefix("uk") == true
                ? "Оновіть альбом або вимкніть додатковий пошук собак і котів у правилах. Вибрані тварини з іменами залишаться."
                : "Update the album or turn off the extra dog and cat search in Rules. Your selected named pets will stay."
        case .changed: return "The album, member list or pending selection changed. Reconnect and review your choices."
        }
    }
}

public struct Member: Codable, Identifiable, Hashable, Sendable {
    public let id, name, kind: String
    public let aliases: [String]
    public var group: String?
    public var displayGroup: String { group ?? (kind == "pet" ? "pets" : "family") }
}

public struct AlbumInfo: Codable, Equatable, Sendable {
    public let video: VideoLimits?
    public let videoUnavailable: String?
    public let knownDetails: Bool?
    public let contract: Int
    public let album: String
    public let members: [Member]

    public let recordsSenders: Bool?
    public let createMembers: Bool?
    public let suggestMembers: Bool?
    public let petScanReview: Bool?
    public let unlabelledImport, faceReader, minimumMembers, fileTime: Bool?
    public let backgroundImport: Bool?
    public let processingProgress: Bool?
    public let update, catalogRevision, pageSize: Int?
    public let updateModes: [String]?
    public let albumId: String?
    public let generation: Int?
    /// The album takes codes, and how a connected computer reaches it (ConnectedAlbum.swift).
    let people: Int?
    let secure: EncryptedPort?
    struct EncryptedPort: Codable, Equatable, Sendable { let port: Int }
    public var takesCodes: Bool { people == 1 }
    public var senderOptions: [Member] {
        recordsSenders == true ? members.filter { $0.kind == "person" } : []
    }

    public let photos: Int?
    public let newest: String?

    // Counts can change during an import without changing who receives it.
    public func sameDestination(as other: Self) -> Bool {
        contract == other.contract && album == other.album && members == other.members
            && albumId == other.albumId && generation == other.generation && recordsSenders == other.recordsSenders
    }

    public func choices(for card: Person) -> [Member] {
        members.filter { $0.kind == (card.pet ? "pet" : "person") }
    }

    public func match(_ card: Person, previous: String?) -> String? {
        let options = choices(for: card)
        if let previous { return options.first { $0.id == previous }?.id }
        guard !card.unnamed else { return nil }
        let name = card.name.trimmingCharacters(in: .whitespacesAndNewlines)
        let matches = options.filter { member in
            ([member.name] + member.aliases).contains {
                $0.trimmingCharacters(in: .whitespacesAndNewlines).caseInsensitiveCompare(name) == .orderedSame
            }
        }
        return matches.count == 1 ? matches.first?.id : nil
    }
}

public struct AlbumAddress: Sendable {
    public let url: URL

    public init(_ input: String) throws {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.contains("\\"), !text.contains("%"),
              var parts = URLComponents(string: text), let scheme = parts.scheme?.lowercased(),
              let host = parts.host?.lowercased(), !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              ["", "/"].contains(parts.path), (1...65535).contains(parts.port ?? 443),
              scheme == "https" || (scheme == "http" && Self.privateIPv4(host))
        else { throw TransferError.address }
        parts.path = ""
        parts.scheme = scheme
        parts.host = host
        guard let url = parts.url, url.host?.lowercased() == host else { throw TransferError.address }
        self.url = url
    }

    private static func privateIPv4(_ host: String) -> Bool {
        let octets = host.split(separator: ".", omittingEmptySubsequences: false).compactMap { UInt8($0) }
        guard octets.count == 4, octets.map(String.init).joined(separator: ".") == host else { return false }
        return octets[0] == 10 || octets[0] == 127 ||
            (octets[0] == 192 && octets[1] == 168) ||
            (octets[0] == 172 && (16...31).contains(octets[1]))
    }
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

public struct AlbumClient: Sendable {
    public typealias Exchange = @Sendable (URLRequest) async throws -> (Data, Int)
    public let address: AlbumAddress
    let exchange: Exchange
    /// The person this computer sends for, when it is connected with a code.
    public internal(set) var member: String?
    var albumId: String?

    init(address: AlbumAddress, exchange: @escaping Exchange) {
        self.address = address
        self.exchange = exchange
    }

    public init(_ input: String, transport: Exchange? = nil) throws {
        try self.init(input, privateLogin: false, transport: transport)
    }

    /// An invented album for a check. A real one is only reached through ConnectedAlbum.swift.
    package init(checking address: String, member: String, albumId: String, transport: @escaping Exchange) throws {
        try self.init(address, transport: transport)
        (self.member, self.albumId) = (member, albumId)
    }

    init(_ input: String, privateLogin: Bool, transport: Exchange?) throws {
        address = try AlbumAddress(input)
        if let transport { exchange = transport; return }
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = privateLogin
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.timeoutIntervalForRequest = 60
        let session = URLSession(configuration: config)
        exchange = { request in
            do {
                let (data, response) = try await session.data(for: request, delegate: NoRedirect())
                guard let http = response as? HTTPURLResponse, http.url == request.url
                else { throw TransferError.contract }
                return (data, http.statusCode)
            } catch let error as URLError {
                if error.code == .cancelled { throw CancellationError() }
                if (-1206 ... -1200).contains(error.errorCode) { throw TransferError.certificate }
                throw TransferError.connection
            }
        }
    }

    package func request(_ path: String, body: Data? = nil, headers: [String: String] = [:],
                 expected: Int = 200) async throws -> Data {
        try Task.checkCancellation()
        var request = URLRequest(url: address.url.appendingPathComponent("api/" + path))
        if let body {
            request.httpMethod = "POST"
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        for (key, value) in headers { request.setValue(value, forHTTPHeaderField: key) }
        let (data, code) = try await exchange(request)
        // A proxy can lose the response even when the album received a file.
        // Transfer reconciles that file before retrying. Never replay a login,
        // member change or creation of a new batch on a gateway error.
        if [408, 502, 503, 504].contains(code),
           path.hasPrefix("uploads/batches/") || path == "import/runs/status" ||
            (path.hasPrefix("import/batches/") && (path.hasSuffix("/finish") || path.hasSuffix("/queue"))) {
            throw TransferError.connection
        }
        guard code == expected else {
            struct Problem: Decodable { let error: String }
            if [400, 403, 404].contains(code), let text = try? JSONDecoder().decode(Problem.self, from: data).error {
                if code == 400 && path.hasSuffix("/files") { throw TransferError.rejected(String(text.prefix(500))) }
                throw TransferError.server(String(text.prefix(500)))
            }
            throw TransferError.contract
        }
        return data
    }

    func decode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        guard let result = try? JSONDecoder().decode(type, from: data) else { throw TransferError.contract }
        return result
    }

    public func info() async throws -> AlbumInfo {
        let value = try decode(AlbumInfo.self, await request("import/info"))
        guard value.albumId?.isEmpty != true,
              value.generation.map({ value.albumId != nil && $0 >= 0 }) ?? true,
              value.contract == 2, !value.album.isEmpty,
              Set(value.members.map(\.id)).count == value.members.count,
              value.members.allSatisfy({ !$0.id.isEmpty && !$0.name.isEmpty && ["person", "pet"].contains($0.kind) })
        else { throw TransferError.contract }
        return value
    }
}
