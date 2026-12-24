import CryptoKit
import Foundation
import Security

/// Whose certificate a connection takes.
package enum Trust: Equatable, Sendable {
    /// What the Mac trusts already.
    case system
    /// Any, only to look at it. Nothing but the open question for the album's details goes over it.
    case look
    /// Only this one: SHA-256 of the whole certificate. No name, no date, no trust list.
    case only(String)
}

/// The answer, its status and the fingerprint of the certificate that was there.
package typealias Wire = @Sendable (URLRequest) async throws -> (Data, Int, String?)

private final class Pin: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    let trust: Trust
    private let lock = NSLock()
    private var found: (mark: String, refused: Bool)?
    init(_ trust: Trust) { self.trust = trust }
    var seen: String? { lock.withLock { found?.mark } }
    var refused: Bool { lock.withLock { found?.refused == true } }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest) async -> URLRequest? { nil }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    didReceive challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        guard trust != .system, challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust
        else { return (.performDefaultHandling, nil) }
        guard let shown = challenge.protectionSpace.serverTrust,
              let leaf = (SecTrustCopyCertificateChain(shown) as? [SecCertificate])?.first else { return (.cancelAuthenticationChallenge, nil) }
        let mark = ConnectCode.hex(SHA256.hash(data: SecCertificateCopyData(leaf) as Data))
        let right = trust == .look || trust == .only(mark)
        lock.withLock { found = (mark, !right) }
        return right ? (.useCredential, URLCredential(trust: shown)) : (.cancelAuthenticationChallenge, nil)
    }
}

package func albumWire(_ trust: Trust) -> Wire {
    let config = URLSessionConfiguration.ephemeral
    config.httpShouldSetCookies = false
    config.urlCredentialStorage = nil
    config.urlCache = nil
    config.timeoutIntervalForRequest = 60
    let session = URLSession(configuration: config)
    // One for the whole session: a connection that is used again asks nobody a second time.
    let pin = Pin(trust)
    return { request in
        do {
            let (data, response) = try await session.data(for: request, delegate: pin)
            guard let http = response as? HTTPURLResponse, http.url == request.url else { throw TransferError.contract }
            return (data, http.statusCode, pin.seen)
        } catch let error as URLError {
            if pin.refused { throw ConnectProblem.otherAlbum }
            if error.code == .cancelled { throw CancellationError() }
            if (-1206 ... -1200).contains(error.errorCode) { throw trust == .system ? TransferError.certificate : TransferError.connection }
            throw TransferError.connection
        }
    }
}

/// How a computer with a key reaches the album (section 1 of the contract). There is no way over plain HTTP to another computer.
struct SafeWay: Equatable {
    let base: URL
    let encryptedPort: Bool

    init?(_ info: AlbumInfo, at address: AlbumAddress) {
        guard info.people == 1, var parts = URLComponents(url: address.url, resolvingAgainstBaseURL: false), let host = parts.host else { return nil }
        if let secure = info.secure {
            // macOS takes a certificate of the album's own only at an IPv4 address, never at a name.
            let octets = host.split(separator: ".", omittingEmptySubsequences: false).compactMap { UInt8($0) }
            guard octets.count == 4, octets.map(String.init).joined(separator: ".") == host, (1...65535).contains(secure.port) else { return nil }
            parts.scheme = "https"
            parts.port = secure.port
        } else if parts.scheme != "https" && host != "127.0.0.1" {
            return nil
        }
        guard let url = parts.url else { return nil }
        base = url
        encryptedPort = info.secure != nil
    }
}

extension AlbumClient {
    /// The album for one import. A computer without a connection to it sends as always. A connected one sends only over its safe way,
    /// and stops with a reason when there is none: it never goes back to plain HTTP by itself.
    public func opened(_ info: AlbumInfo, keys: AlbumKeys) async throws -> (client: AlbumClient, info: AlbumInfo) {
        try await opened(info, keys: keys, wire: albumWire)
    }

    package func opened(_ info: AlbumInfo, keys: AlbumKeys, wire: (Trust) -> Wire) async throws -> (client: AlbumClient, info: AlbumInfo) {
        guard let albumId = info.albumId, var kept = try keys.read(albumId), kept.decides else {
            // The open answer names an album that this computer does not know, at the address of one that it does. That may be somebody
            // in between who wants the photos in plain HTTP. For a real new album there is a new code, or `sendWithoutName`.
            guard try keys.connected(at: address).isEmpty else { throw ConnectProblem.otherAlbum }
            return (self, info)
        }
        guard let connection = kept.connection, kept.ended != true else { throw ConnectProblem.ended }
        // The open answer can be forged. It only says where to try.
        guard let way = SafeWay(info, at: address) else { throw ConnectProblem.silent }
        guard way.encryptedPort == !connection.fingerprint.isEmpty else {
            throw way.encryptedPort ? ConnectProblem.otherAlbum : ConnectProblem.silent
        }
        let safe = connected(connection, albumId: albumId, way: way, keys: keys, wire: wire)
        let real: AlbumInfo
        do { real = try await safe.info() } catch TransferError.connection { throw ConnectProblem.silent }
        guard real.albumId == albumId else { throw ConnectProblem.otherAlbum }
        if !kept.addresses.contains(address.place) {        // the home gave the album another address, and it has proved who it is
            kept.addresses = kept.addresses.suffix(7) + [address.place]
            try keys.write(kept, for: albumId)
        }
        return (safe, real)
    }

    /// For an import that was begun before: the album of its history, over the way of this computer.
    public static func saved(_ history: History, keys: AlbumKeys) async throws -> AlbumClient {
        try await saved(history, keys: keys, transport: nil, wire: albumWire)
    }

    package static func saved(_ history: History, keys: AlbumKeys, transport: Exchange?, wire: (Trust) -> Wire) async throws -> AlbumClient {
        let client = try AlbumClient(history.address, transport: transport)
        let known = try history.albumId.map { try keys.read($0)?.decides == true } ?? false
        guard try known || !keys.connected(at: client.address).isEmpty else { return client }
        let info = try await client.info()
        guard info.albumId == history.albumId else { throw ConnectProblem.otherAlbum }
        return try await client.opened(info, keys: keys, wire: wire).client
    }

    /// The person's own decision: from now on this computer sends to the album at this address without a key again.
    public func sendWithoutName(_ info: AlbumInfo, keys: AlbumKeys) throws {
        if let albumId = info.albumId { try keys.write(nil, for: albumId) }
        try keys.forget(address, except: info.albumId)
    }

    /// Connect this computer with a code. `computer`: its name, which only administrators see.
    public func connect(code: String, computer: String, info: AlbumInfo, keys: AlbumKeys) async throws -> (client: AlbumClient, info: AlbumInfo) {
        try await connect(code: code, computer: computer, info: info, keys: keys, wire: albumWire)
    }

    package func connect(code typed: String, computer: String, info: AlbumInfo, keys: AlbumKeys,
                         wire: (Trust) -> Wire) async throws -> (client: AlbumClient, info: AlbumInfo) {
        guard let code = ConnectCode.digits(typed) else { throw ConnectProblem.code }
        guard info.people == 1, let albumId = info.albumId else { throw ConnectProblem.notOffered }
        guard let way = SafeWay(info, at: address) else { throw ConnectProblem.silent }
        // Look at the certificate. Whether it is the album's own shows only in the proof.
        let (real, mark) = try await look(way, wire: wire)
        guard real.albumId == albumId, let generation = real.generation else { throw ConnectProblem.otherAlbum }

        let secret = try ConnectCode.secret(code: code, albumId: albumId, fingerprint: mark)
        var kept = try keys.held(albumId)
        // The answer to this very code may have been lost. Then the album knows the key of that time and no other.
        var trial = AlbumKey.Trial(key: ConnectCode.makeKey(), proof: Hidden(""))
        if let before = kept.trial, ConnectCode.appProof(secret, keyHash: ConnectCode.keyHash(before.key.text)) == before.proof.text { trial = before }
        let hash = ConnectCode.keyHash(trial.key.text)
        trial = .init(key: trial.key, proof: Hidden(ConnectCode.appProof(secret, keyHash: hash)))
        kept.trial = trial
        try keys.write(kept, for: albumId)

        struct Question: Encodable { let albumId: String; let generation: Int; let keyHash, proof, app, name: String }
        struct Answer: Decodable { let connection, member, proof: String }
        var request = URLRequest(url: way.base.appendingPathComponent("api/import/connect"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(Question(albumId: albumId, generation: generation, keyHash: hash, proof: trial.proof.text,
                                                             app: "mac", name: ConnectCode.name(computer)))
        let (data, status, _) = try await wire(way.encryptedPort ? .only(mark) : .system)(request)
        if [408, 502, 503, 504].contains(status) { throw TransferError.connection }     // the same code again uses the same key
        if status == 429 { throw ConnectProblem.tooMany }
        // Whatever else the album says, this key is of no use any more.
        kept.trial = nil
        try keys.write(kept.decides ? kept : nil, for: albumId)
        guard status == 200 || status == 201 else {
            struct Refusal: Decodable { let code, error: String? }
            let refusal = try? JSONDecoder().decode(Refusal.self, from: data)
            if status == 409 { throw TransferError.changed }
            if status == 403, refusal?.code == "code" { throw ConnectProblem.code }
            if status == 403, let text = refusal?.error { throw TransferError.server(String(text.prefix(500))) }
            throw TransferError.contract
        }
        // The right status with a wrong proof comes from a computer in between.
        guard let answer = try? JSONDecoder().decode(Answer.self, from: data), ConnectCode.isHex(answer.connection, 32), !answer.member.isEmpty,
              ConnectCode.isAlbum(answer.proof, secret, keyHash: hash, connection: answer.connection, member: answer.member)
        else { throw ConnectProblem.otherAlbum }
        let connection = AlbumKey.Connection(key: trial.key, fingerprint: mark, id: answer.connection, member: answer.member)
        try keys.write(AlbumKey(connection: connection, addresses: kept.addresses.filter { $0 != address.place }.suffix(7) + [address.place]), for: albumId)
        try keys.forget(address, except: albumId)
        return (connected(connection, albumId: albumId, way: way, keys: keys, wire: wire), real)
    }

    private func look(_ way: SafeWay, wire: (Trust) -> Wire) async throws -> (AlbumInfo, String) {
        let send = wire(way.encryptedPort ? .look : .system)
        var mark = ""
        let request = URLRequest(url: way.base.appendingPathComponent("api/import/info"))
        let (data, status, seen): (Data, Int, String?)
        do { (data, status, seen) = try await send(request) } catch TransferError.connection { throw ConnectProblem.silent }
        if way.encryptedPort {
            guard let seen, ConnectCode.isHex(seen, 64) else { throw ConnectProblem.silent }
            mark = seen
        }
        let answer = AlbumClient(address: address) { _ in (data, status) }
        return (try await answer.info(), mark)
    }

    /// The same calls as always, over the safe way and with the key. `address` stays the one that the history knows.
    private func connected(_ connection: AlbumKey.Connection, albumId: String, way: SafeWay, keys: AlbumKeys, wire: (Trust) -> Wire) -> AlbumClient {
        let send = wire(way.encryptedPort ? .only(connection.fingerprint) : .system)
        var client = AlbumClient(address: address) { request in
            guard let url = request.url, var parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
                  let base = URLComponents(url: way.base, resolvingAgainstBaseURL: false),
                  parts.path.hasPrefix("/api/import/") || parts.path.hasPrefix("/api/uploads/") else { throw TransferError.contract }
            parts.scheme = base.scheme
            parts.host = base.host
            parts.port = base.port
            var safe = request
            safe.url = parts.url
            // The question for the album's details is open to everybody, so it needs no key.
            if parts.path != "/api/import/info" { safe.setValue("Bearer " + connection.key.text, forHTTPHeaderField: "Authorization") }
            let (data, status, _) = try await send(safe)
            if status == 401 || status == 403 {
                struct Refusal: Decodable { let code: String }
                switch (status, (try? JSONDecoder().decode(Refusal.self, from: data))?.code) {
                case (401, "key"):
                    // Another code may have given this computer a new key in the meantime.
                    if let kept = try keys.read(albumId), kept.connection == connection {
                        try keys.write(AlbumKey(ended: true, addresses: kept.addresses), for: albumId)
                    }
                    throw ConnectProblem.ended
                case (403, "waiting"): throw ConnectProblem.waiting
                case (403, "encrypted"): throw ConnectProblem.silent
                default: break
                }
            }
            return (data, status)
        }
        client.member = connection.member
        client.albumId = albumId
        return client
    }
}
