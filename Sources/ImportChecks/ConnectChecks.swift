import AlbumCore
import CryptoKit
import Foundation

/// A Keychain for the checks. The real one is tried by scripts/check-connect.py.
final class MemoryKeys: AlbumKeys, @unchecked Sendable {
    private let lock = NSLock()
    private var kept = [String: AlbumKey]()
    var locked = false
    /// Entries of another build of the app: they can be replaced and not read.
    var foreign = Set<String>()
    func read(_ albumId: String) throws -> AlbumKey? {
        try lock.withLock { if locked || foreign.contains(albumId) { throw ConnectProblem.keychain }; return kept[albumId] }
    }
    func write(_ value: AlbumKey?, for albumId: String) throws {
        try lock.withLock {
            if locked { throw ConnectProblem.keychain }
            if value == nil { foreign.remove(albumId) }     // a changed entry still belongs to the build that made it
            kept[albumId] = value
        }
    }
    func addresses() throws -> [String: [String]] {
        try lock.withLock { if locked { throw ConnectProblem.keychain }; return kept.mapValues(\.places) }
    }
    var text: String { lock.withLock { String(decoding: (try? JSONEncoder().encode(kept)) ?? Data(), as: UTF8.self) } }
}

private let ownMark = String(repeating: "4a", count: 32), otherMark = String(repeating: "b6", count: 32)

/// The album of the shared table, as an app sees it over plain HTTP and over its encrypted port.
final class CodeAlbum: @unchecked Sendable {
    struct Call { let path, scheme: String; let port: Int?; let key: String?; let body: [String: Any] }
    var code = "123456789012", albumId = "0123456789abcdef0123456789abcdef"
    var offers = true, port: Int? = 8780, answers = true, mark = ownMark
    /// A computer in between knows no code. It can only guess the answer.
    var knowsCode = true
    var losesAnswers = 0
    var refusal: (Int, String)?
    var usedBy: String?
    var calls = [Call]()
    /// More of an album, for the checks of the days.
    var more: ((String, [String: Any]) throws -> (Any, Int)?)?
    /// For a call whose body is not JSON.
    var raw: ((URLRequest) throws -> (Data, Int)?)?
    var details = [String: Any]()
    var trusted = [Trust]()

    func info() -> (Data, Int) {
        var value: [String: Any] = ["contract": 2, "album": "Example", "generation": 3, "members": [[String: Any]]()]
        if albumId.isEmpty { value["generation"] = nil } else { value["albumId"] = albumId }
        if offers { value["people"] = 1 }
        if offers, let port { value["secure"] = ["port": port] }
        value.merge(details) { $1 }
        return (try! JSONSerialization.data(withJSONObject: value), 200)
    }

    func answer(_ request: URLRequest) throws -> (Data, Int) {
        let url = request.url!, body = (try? JSONSerialization.jsonObject(with: request.httpBody ?? Data())) as? [String: Any] ?? [:]
        calls.append(Call(path: url.path, scheme: url.scheme!, port: url.port, key: request.value(forHTTPHeaderField: "Authorization"), body: body))
        if url.path == "/api/import/info" { return info() }
        guard url.path == "/api/import/connect" else {
            if let refusal { return (Data(#"{"code":"\#(refusal.1)","error":"No"}"#.utf8), refusal.0) }
            if let answer = try raw?(request) { return answer }
            if let (value, status) = try more?(url.path, body) { return (try JSONSerialization.data(withJSONObject: value), status) }
            return (Data("{}".utf8), 200)
        }
        let hash = body["keyHash"] as! String
        let secret = try ConnectCode.secret(code: code, albumId: albumId, fingerprint: port == nil ? "" : ownMark)
        if knowsCode, body["proof"] as? String != ConnectCode.appProof(secret, keyHash: hash) || (usedBy ?? hash) != hash {
            return (Data(#"{"code":"code","error":"No"}"#.utf8), 403)
        }
        let status = usedBy == nil ? 201 : 200
        usedBy = hash
        if losesAnswers > 0 { losesAnswers -= 1; throw TransferError.connection }
        let connection = String(repeating: "a", count: 32)
        let proof = HMAC<SHA256>.authenticationCode(for: Data("album\n\(hash)\n\(connection)\nanna".utf8), using: knowsCode ? secret : SymmetricKey(size: .bits256))
        return (try JSONSerialization.data(withJSONObject: ["connection": connection, "member": "anna", "proof": proof.map { String(format: "%02x", $0) }.joined()]), status)
    }

    func wire(_ trust: Trust) -> Wire {
        trusted.append(trust)
        return { request in
            guard self.answers else { throw TransferError.connection }
            if case let .only(wanted) = trust, wanted != self.mark { throw ConnectProblem.otherAlbum }
            let (data, status) = try self.answer(request)
            return (data, status, trust == .system ? nil : self.mark)
        }
    }

    func open(_ address: String = "http://10.0.0.1:8080") throws -> AlbumClient { try AlbumClient(address) { try self.answer($0) } }
    func history(_ address: String = "http://10.0.0.1:8080") async throws -> History {
        var history = History()
        try history.connect(address, album: try await open(address).info())
        return history
    }
}

private func expect(_ problem: ConnectProblem, _ work: () async throws -> Void) async {
    do { try await work(); preconditionFailure("Expected \(problem)") }
    catch let error as ConnectProblem { precondition(error == problem, "\(error) instead of \(problem)") }
    catch { preconditionFailure("\(error) instead of \(problem)") }
}

private func holds(_ fact: Bool, line: UInt = #line) { precondition(fact, "line \(line)") }

private func checkConnectTable() throws {
    let table = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: "Fixtures/ImportConnect.json"))) as! [String: Any]
    for entry in table["cases"] as! [[String: Any]] {
        let one = entry.compactMapValues { $0 as? String }
        precondition(ConnectCode.keyHash(one["key"]!) == one["keyHash"])
        func secret(_ mark: String) throws -> SymmetricKey { try ConnectCode.secret(code: one["code"]!, albumId: one["albumId"]!, fingerprint: mark) }
        let own = try secret(one["fingerprint"]!)
        precondition(own.withUnsafeBytes { $0.map { String(format: "%02x", $0) }.joined() } == one["secret"], one["id"]!)
        precondition(ConnectCode.appProof(own, keyHash: one["keyHash"]!) == one["appProof"])
        func album(_ key: SymmetricKey, _ proof: String, member: String? = nil) -> Bool {
            ConnectCode.isAlbum(proof, key, keyHash: one["keyHash"]!, connection: one["connection"]!, member: member ?? one["member"]!)
        }
        let proof = one["albumProof"]!
        precondition(album(own, proof) && !album(own, proof, member: "somebody") && !album(own, "") && !album(own, one["appProof"]!))
        if entry["accepted"] as? Bool == false {
            let real = try secret(one["albumFingerprint"]!)
            precondition(!album(real, proof) && ConnectCode.appProof(real, keyHash: one["keyHash"]!) != one["appProof"])
        }
    }
    for name in table["names"] as! [[String: String]] { precondition(ConnectCode.name(name["computer"]!) == name["name"], name["computer"]!) }
    for name in table["refusedNames"] as! [String] {
        let sent = ConnectCode.name(name)
        precondition(sent.unicodeScalars.count <= 60 && ConnectCode.name(sent) == sent && !sent.unicodeScalars.contains { $0.value < 32 })
    }
    precondition(ConnectCode.digits(" 1234 5678-9012\n") == "123456789012" && ConnectCode.digits("000000000007") == "000000000007")
    for wrong in ["", "12345678901", "1234567890123", "12345678901a", "１２３４５６７８９０１２"] { precondition(ConnectCode.digits(wrong) == nil) }
}

func checkConnect() async throws {
    try checkConnectTable()

    // The way of a family: the code, then every call with the key over the encrypted port, and the open port gets one question.
    let album = CodeAlbum(), keys = MemoryKeys()
    let open = try album.open(), info = try await open.info()
    let joined = try await open.connect(code: "1234 5678 9012", computer: "Anna’s\n Mac ", info: info, keys: keys, wire: album.wire)
    precondition(joined.client.member == "anna" && joined.info.albumId == album.albumId && open.member == nil)
    let asked = album.calls.last!
    precondition(asked.path == "/api/import/connect" && asked.scheme == "https" && asked.port == 8780 && asked.key == nil)
    precondition(asked.body["name"] as? String == "Anna’s Mac" && asked.body["app"] as? String == "mac" && asked.body.count == 6)
    precondition(!String(describing: asked.body).contains(album.code) && album.trusted == [.look, .only(ownMark), .only(ownMark)])

    let history = try await album.history()
    album.calls = []
    let later = try await AlbumClient.saved(history, keys: keys, transport: { try album.answer($0) }, wire: album.wire)
    try await sendSomething(later)
    precondition(later.address.url.absoluteString == history.address)
    precondition(album.calls.prefix(2).allSatisfy { $0.path == "/api/import/info" && $0.key == nil } && album.calls[0].scheme == "http")
    let withKey = album.calls.dropFirst(2)
    precondition(withKey.count == 2 && withKey.allSatisfy { $0.scheme == "https" && $0.port == 8780 && $0.key?.hasPrefix("Bearer ") == true })
    let key = String(withKey.first!.key!.dropFirst(7))
    precondition(key.count == 43 && ConnectCode.keyHash(key) == asked.body["keyHash"] as? String && keys.text.contains(key))

    // Nothing that somebody could print, log or save beside the Keychain shows the key.
    let kept = try keys.read(album.albumId)!
    var shown = ""
    dump(kept, to: &shown)
    shown += "\(kept) \(String(reflecting: kept)) \(later) \(String(reflecting: later))" + String(decoding: try JSONEncoder().encode(history), as: UTF8.self)
    precondition(shown.contains("(hidden)") && !shown.contains(key) && !shown.contains(key.prefix(12)))

    // Never back to plain HTTP: whatever is wrong with the safe way, the open port gets the question for the details and nothing else.
    func stays(_ problem: ConnectProblem, _ change: (CodeAlbum) -> Void) async throws {
        let wrong = CodeAlbum()
        change(wrong)
        await expect(problem) {
            _ = try await AlbumClient.saved(history, keys: keys, transport: { try wrong.answer($0) }, wire: wrong.wire)
        }
        precondition(wrong.calls.allSatisfy { $0.path == "/api/import/info" && $0.key == nil })
        try holds(keys.read(album.albumId) == kept)
    }
    try await stays(.silent) { $0.answers = false }
    try await stays(.silent) { $0.offers = false }
    try await stays(.silent) { $0.port = nil }
    try await stays(.silent) { $0.port = 0 }
    try await stays(.otherAlbum) { $0.mark = otherMark }
    try await stays(.otherAlbum) { $0.albumId = "another" }
    keys.locked = true
    await expect(.keychain) { _ = try await AlbumClient.saved(history, keys: keys, transport: { _ in preconditionFailure("sent") }, wire: album.wire) }
    keys.locked = false
    do { _ = try await later.request("admin/review"); preconditionFailure("The key has no other right") } catch TransferError.contract {}

    // After a restore the key waits. When it was taken back, it is forgotten, and nothing goes on without a name by itself.
    album.refusal = (403, "waiting")
    await expect(.waiting) { try await sendSomething(later) }
    try holds(keys.read(album.albumId) == kept)
    album.refusal = (401, "key")
    await expect(.ended) { try await sendSomething(later) }
    precondition(!keys.text.contains(key))
    album.calls = []
    await expect(.ended) { _ = try await AlbumClient.saved(history, keys: keys, transport: { try album.answer($0) }, wire: album.wire) }
    await expect(.ended) { _ = try await open.opened(info, keys: keys, wire: album.wire) }
    precondition(album.calls.allSatisfy { $0.path == "/api/import/info" })
    try open.sendWithoutName(info, keys: keys)
    let nameless = try await AlbumClient.saved(history, keys: keys, transport: { try album.answer($0) }, wire: { _ in preconditionFailure("no key") })
    album.refusal = nil
    album.calls = []
    try await sendSomething(nameless)
    precondition(album.calls.count == 2 && album.calls.allSatisfy { $0.scheme == "http" && $0.key == nil })

    // Without a connection an album with codes and an old one get the same calls as before, and nothing looks at a certificate.
    for offers in [true, false] {
        album.offers = offers
        album.calls = []
        let plain = try await AlbumClient.saved(history, keys: MemoryKeys(), transport: { try album.answer($0) }, wire: { _ in preconditionFailure("no key") })
        precondition(album.calls.isEmpty)
        let same = try await plain.opened(try await plain.info(), keys: MemoryKeys(), wire: { _ in preconditionFailure("no key") })
        precondition(album.calls.count == 1 && same.client.member == nil)
    }

    try await checkCodes()
    try await checkOtherWays()
    try await checkStandIn()
    print("Codes, proofs, the safe way, a computer in between and sending without a code passed")
}

private func checkCodes() async throws {
    // The answer got lost: the same code goes on with the same key. Another code gets a key of its own.
    let album = CodeAlbum(), keys = MemoryKeys()
    let open = try album.open(), info = try await open.info()
    album.losesAnswers = 1
    do { _ = try await open.connect(code: album.code, computer: "", info: info, keys: keys, wire: album.wire); preconditionFailure("lost") } catch TransferError.connection {}
    try holds(keys.read(album.albumId) != nil && !keys.text.contains(album.code))
    let again = try await open.connect(code: album.code, computer: "", info: info, keys: keys, wire: album.wire)
    let hashes = album.calls.compactMap { $0.body["keyHash"] as? String }
    precondition(hashes.count == 2 && hashes[0] == hashes[1] && again.client.member == "anna" && !keys.text.contains("trial"))
    let first = try keys.read(album.albumId)
    album.code = "555555555555"
    await expect(.code) { _ = try await open.connect(code: "555555555554", computer: "", info: info, keys: keys, wire: album.wire) }
    try holds(keys.read(album.albumId) == first)       // a wrong code must not end a connection that works
    album.usedBy = nil
    _ = try await open.connect(code: album.code, computer: "", info: info, keys: keys, wire: album.wire)
    precondition(Set(album.calls.compactMap { $0.body["keyHash"] as? String }).count == 3)
    try holds(keys.read(album.albumId) != first)

    // A wrong code, a computer in between and an album that takes no code leave nothing behind.
    func refused(_ problem: ConnectProblem, code: String = "123456789012", _ change: (CodeAlbum) -> Void) async throws {
        let wrong = CodeAlbum(), empty = MemoryKeys()
        change(wrong)
        let client = try wrong.open(), details = try await client.info()
        await expect(problem) { _ = try await client.connect(code: code, computer: "Mac", info: details, keys: empty, wire: wrong.wire) }
        try holds(empty.read(wrong.albumId) == nil)
    }
    try await refused(.code, code: "123456789013") { _ in }
    try await refused(.code, code: "12345") { _ in }
    try await refused(.code) { $0.mark = otherMark }                                // passes the question on to the album
    try await refused(.otherAlbum) { $0.mark = otherMark; $0.knowsCode = false }    // answers itself
    try await refused(.notOffered) { $0.offers = false }
    try await refused(.silent) { $0.answers = false }
    try await refused(.silent) { $0.port = nil }                                    // a code never goes over plain HTTP
}

private func checkOtherWays() async throws {
    // HTTPS that the Mac trusts, and the album's own computer, need no encrypted port. A name with one is no way for a Mac.
    for (address, port, works) in [("https://album.invalid", nil, true), ("http://127.0.0.1:8080", nil, true), ("https://album.invalid", 8780, false)] as [(String, Int?, Bool)] {
        let home = CodeAlbum(), empty = MemoryKeys()
        home.port = port
        let client = try home.open(address), details = try await client.info()
        if works {
            let done = try await client.connect(code: home.code, computer: "", info: details, keys: empty, wire: home.wire)
            home.calls = []
            try await sendSomething(done.client)
            precondition(home.trusted.allSatisfy { $0 == .system } && home.calls.allSatisfy { $0.key != nil && address.hasPrefix($0.scheme + ":") })
            // Later the album shows an encrypted port: that is not the album this key was made for.
            home.port = 8780
            await expect(address.hasPrefix("https") ? .silent : .otherAlbum) {
                _ = try await client.opened(try await client.info(), keys: empty, wire: home.wire)
            }
        } else {
            await expect(.silent) { _ = try await client.connect(code: home.code, computer: "", info: details, keys: empty, wire: home.wire) }
        }
    }
}

/// Somebody in the home network answers at the album's address with another name, to get the photos in plain HTTP.
private func checkStandIn() async throws {
    let album = CodeAlbum(), keys = MemoryKeys()
    let open = try album.open()
    _ = try await open.connect(code: album.code, computer: "", info: try await open.info(), keys: keys, wire: album.wire)
    let kept = try keys.read(album.albumId)
    func standIn(_ id: String?, offers: Bool = false) -> CodeAlbum {
        let other = CodeAlbum()
        other.albumId = id ?? ""
        other.offers = offers
        other.mark = otherMark
        return other
    }
    for other in [standIn("another"), standIn("another", offers: true), standIn(nil)] {
        for address in ["http://10.0.0.1:8080", "http://10.0.0.1:8080/"] {
            let client = try other.open(address), said = try await client.info()
            await expect(.otherAlbum) { _ = try await client.opened(said, keys: keys, wire: other.wire) }
        }
        // A history of another library that knows no album, or this other one, is no way around it.
        let history = try await other.history()
        await expect(.otherAlbum) {
            let client = try await AlbumClient.saved(history, keys: keys, transport: { try other.answer($0) }, wire: other.wire)
            try await sendSomething(client)
        }
        precondition(other.calls.allSatisfy { $0.path == "/api/import/info" && $0.key == nil })
        try holds(keys.read(album.albumId) == kept)
    }
    // Another album elsewhere has nothing to do with it.
    let elsewhere = standIn("another"), there = try elsewhere.open("http://10.0.0.2:8080")
    let plain = try await there.opened(try await there.info(), keys: keys, wire: { _ in preconditionFailure("no key") })
    precondition(plain.client.member == nil)

    // The album moved to another address: it proves who it is, and from then on both addresses count.
    let moved = try album.open("http://10.0.0.2:8080")
    _ = try await moved.opened(try await moved.info(), keys: keys, wire: album.wire)
    await expect(.otherAlbum) { _ = try await there.opened(try await there.info(), keys: keys, wire: elsewhere.wire) }

    // A real new album at the old address: the person decides to send without a name, and the first album keeps its key.
    try there.sendWithoutName(try await there.info(), keys: keys)
    _ = try await there.opened(try await there.info(), keys: keys, wire: { _ in preconditionFailure("no key") })
    let still = try await open.opened(try await open.info(), keys: keys, wire: album.wire)
    precondition(still.client.member == "anna")

    // Or it gives a code. A wrong one changes nothing.
    let new = CodeAlbum()
    new.albumId = "another"
    let client = try new.open(), said = try await client.info()
    await expect(.code) { _ = try await client.connect(code: "000000000000", computer: "", info: said, keys: keys, wire: new.wire) }
    await expect(.otherAlbum) { _ = try await client.opened(said, keys: keys, wire: new.wire) }
    _ = try await client.connect(code: new.code, computer: "", info: said, keys: keys, wire: new.wire)
    let joined = try await client.opened(said, keys: keys, wire: new.wire)
    precondition(joined.client.member == "anna")

    // The person refused the question of the Keychain, or another app wrote the entry. Nothing is sent, and a new code always helps.
    keys.foreign = ["another"]
    await expect(.keychain) { _ = try await client.opened(said, keys: keys, wire: new.wire) }
    new.code = "222222222222"
    await expect(.code) { _ = try await client.connect(code: "222222222223", computer: "", info: said, keys: keys, wire: new.wire) }
    await expect(.ended) { _ = try await client.opened(said, keys: keys, wire: new.wire) }
    new.usedBy = nil
    keys.foreign = ["another"]
    _ = try await client.connect(code: new.code, computer: "", info: said, keys: keys, wire: new.wire)
    let again = try await client.opened(said, keys: keys, wire: new.wire)
    precondition(again.client.member == "anna" && keys.foreign.isEmpty)
}

/// Two calls of an import: one that the engine sends and one that the video import builds itself.
private func sendSomething(_ client: AlbumClient) async throws {
    _ = try await client.request("uploads/status")
    _ = try await client.request("import/known", body: Data("{}".utf8))
}
