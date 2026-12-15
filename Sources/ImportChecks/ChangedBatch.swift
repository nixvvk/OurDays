import AlbumCore
import Foundation

// Record exactly what was sent and finished after an interrupted transfer.
private actor ResumeAlbum {
    let info, limits: Data
    let original: String
    let fresh = String(repeating: "b", count: 32)
    var receipts: [String: Set<String>]
    var sent = [String]()
    var finished = [String]()
    var batchBodies = [[String:String]]()

    init(_ batch: String, _ serverIDs: Set<String>, _ info: Data, _ limits: Data) {
        original = batch
        receipts = [batch: serverIDs]
        self.info = info
        self.limits = limits
    }

    func reply(_ request: URLRequest) throws -> (Data, Int) {
        let path = request.url!.path
        switch path {
        case "/api/import/info": return (info, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known": return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches":
            batchBodies.append(try JSONDecoder().decode([String:String].self, from: request.httpBody!))
            return (try JSONEncoder().encode(["id": fresh]), 201)
        default: break
        }
        let batch = path.contains(original) ? original : fresh
        let prefix = batch == original ? "old:" : "new:"
        switch path {
        case "/api/uploads/batches/\(batch)":
            let files = receipts[batch, default: []].map { ["id": $0, "status": "ready"] }
            return (try JSONEncoder().encode(["files": files]), 200)
        case "/api/uploads/batches/\(batch)/files":
            let id = request.value(forHTTPHeaderField: "X-Upload-Id")!
            sent.append(prefix + id)
            receipts[batch, default: []].insert(id)
            return (Data(), 202)
        case "/api/import/batches/\(batch)/finish":
            struct Body: Decodable {
                struct File: Decodable { let id: String }
                let photos: [File]
            }
            let ids = try JSONDecoder().decode(Body.self, from: request.httpBody!).photos.map(\.id).sorted()
            precondition(Set(ids) == receipts[batch])
            finished.append(prefix + ids.joined(separator: ","))
            return (try JSONEncoder().encode(["added": ids.count, "alreadyInAlbum": 0, "waiting": 0, "failed": 0]), 200)
        default: fatalError("unexpected route")
        }
    }
}

func checkChangedBatch(_ saved: History, store: HistoryFile, shots: [Shot], file: CurrentFile,
                       expected: AlbumInfo, info: Data, limits: Data) async throws {
    var previous = shots[2]
    previous.id = "earlier"
    var initial = saved
    initial.record(previous, as: .confirmed)
    let old = initial.pending!.id

    func resume(_ state: History, _ current: [Shot], onServer: Set<String> = ["test-0"],
                sends: [String], finishes: [String]) async throws {
        try store.save(state)
        let remote = ResumeAlbum(old, onServer, info, limits)
        let client = try AlbumClient(state.address) { try await remote.reply($0) }
        var task = Transfer(client: client, store: store, history: state, read: { shot in
            precondition(current.contains(shot))
            return file
        }, update: { _ in })
        let progress = try await task.run(current, expected: expected)
        let sent = await remote.sent
        let finished = await remote.finished
        let result = try store.load()
        precondition(sent == sends && finished == finishes)
        precondition(result.pending == nil && result.receipts["earlier"]?.result == .confirmed)
        precondition(progress.added == current.count)
        precondition(progress.leftOutOfBatch == 2 - current.filter { shots.prefix(2).contains($0) }.count)
        let outside = onServer.subtracting(current.map { String($0.id.prefix(while: { $0 != "/" })) })
        precondition(progress.alreadyReceivedOutsideSelection == outside.count)
    }

    // Deleted before sending. The first upload needs only its finish.
    try await resume(initial, [shots[0]], sends: [], finishes: ["old:test-0"])
    var edited = shots[1]
    edited.revision = Date(timeIntervalSince1970: 200)
    try await resume(initial, [edited, shots[0]], sends: ["new:test-1"], finishes: ["old:test-0", "new:test-1"])
    let recorded = try store.load()
    precondition(recorded.receipts[edited.id]?.revision == edited.revision)
    var removed = initial
    removed.policy.rules["A"] = nil
    try await resume(removed, [], sends: [], finishes: [])
    var blocked = initial
    blocked.policy.rules["B"] = .exclude
    var excluded = shots[0]
    excluded.cards.insert("B")
    precondition(blocked.policy.evaluate(excluded) == .blocked)
    try await resume(blocked, [shots[1]], sends: ["new:test-1"], finishes: ["new:test-1"])
    // Even when the last acknowledgement was lost, do not finish an old batch with an excluded photo.
    try await resume(blocked, [shots[0]], onServer: ["test-0", "test-1"],
                     sends: ["new:test-0"], finishes: ["new:test-0"])
    try await resume(initial, [], sends: [], finishes: [])
    try await resume(initial, [shots[1], shots[0]], sends: ["old:test-1"], finishes: ["old:test-0,test-1"])
    try store.save(initial)
    let invalid = ResumeAlbum(old, ["test-0", "outside"], info, limits)
    let client = try AlbumClient(initial.address) { try await invalid.reply($0) }
    var task = Transfer(client: client, store: store, history: initial, read: { _ in fatalError() }, update: { _ in })
    do { _ = try await task.run([shots[1]], expected: expected); fatalError("accepted unknown receipt") }
    catch TransferError.contract {}
    let unchanged = try store.load()
    precondition(unchanged.pending == initial.pending)
    try store.save(initial)
    let abandoned = try store.setAside(initial)
    let persisted = try store.load()
    precondition(abandoned.pending == nil && persisted.pending == nil)
    precondition(persisted.receipts[previous.id]?.result == .confirmed && persisted.policy == initial.policy)
    precondition(persisted.address == initial.address && persisted.library == initial.library)
    do { _ = try store.setAside(initial); fatalError("accepted stale checkpoint") }
    catch TransferError.changed {}
    try store.save(saved)
    print("Edited, removed, excluded, missing and set-aside imports passed")
}

func checkSenders(_ history: History, store: HistoryFile, shots: [Shot], file: CurrentFile,
                  info: Data, limits: Data) async throws {
    func album(_ key: String, records: Bool?) throws -> AlbumInfo {
        var object = try JSONSerialization.jsonObject(with: info) as! [String: Any]
        object["albumId"] = key
        object["recordsSenders"] = records
        return try JSONDecoder().decode(AlbumInfo.self, from: JSONSerialization.data(withJSONObject: object))
    }
    var state = history
    let first = try album("first", records: true)
    let other = try album("other", records: true)
    precondition(first.senderOptions.map(\.id) == ["a","b"])
    precondition(state.sender(for: first) == nil)
    state.chooseSender("p", for: first)
    precondition(state.sender(for: first) == nil)
    state.chooseSender("b", for: first)
    state.chooseSender("a", for: other)
    try store.save(state)
    state = try store.load()
    precondition(state.sender(for: first) == "b" && state.sender(for: other) == "a")
    func send(_ album: AlbumInfo, expecting id: String?) async throws {
        var state = state
        try state.connect(state.address, album: album)
        state.policy.aliases = history.policy.aliases
        let wire = ResumeAlbum("previous", [], try JSONEncoder().encode(album), limits)
        let client = try AlbumClient(state.address) { try await wire.reply($0) }
        var task = Transfer(client: client, store: store, history: state, read: { _ in file }, update: { _ in })
        _ = try await task.run(Array(shots.prefix(1)), expected: album)
        let payloads = await wire.batchBodies
        var expected = ["library":state.library,"source":"apple-photos"]
        expected["sender"] = id
        precondition(payloads == [expected])
    }
    try await send(first, expecting: "b")
    try await send(album("first", records: nil), expecting: nil)
    try await send(album("first", records: false), expecting: nil)
    state.chooseSender("", for: first)
    try await send(first, expecting: nil)
    precondition(state.sender(for: other) == "a")
    try store.save(history)
    print("Sender opt-out, album isolation and older servers passed")
}

func checkAlbumIdentity(_ old: Shot, history: History, store: HistoryFile, info: Data) throws {
    func album(_ key: String, _ revision: Int) throws -> AlbumInfo {
        var object = try JSONSerialization.jsonObject(with: info) as! [String: Any]
        object["albumId"] = key
        object["generation"] = revision
        return try JSONDecoder().decode(AlbumInfo.self, from: JSONSerialization.data(withJSONObject: object))
    }
    let one = try album("first", 1), two = try album("other", 1), recovered = try album("first", 2)
    let home = history.address, moved = "https://moved.invalid"
    var saved = history
    try saved.connect(home, album: one)
    saved.policy.aliases["A"] = "b"
    saved.policy.rules["A"] = .withOthers
    saved.policy.includePets = true
    saved.record(old, as: .confirmed)
    try store.save(saved)
    saved = try store.load()
    try saved.connect(home, album: one)
    precondition(saved.receipts[old.id] != nil)
    try saved.connect(moved, album: one)
    precondition(saved.policy.aliases["A"] == "b" && saved.receipts[old.id] != nil)
    try saved.connect(moved, album: two)
    precondition(saved.receipts.isEmpty && saved.policy.aliases.isEmpty)
    precondition(saved.policy.included.isEmpty && !saved.policy.includePets)
    precondition(saved.policy.blocked == history.policy.blocked)
    try store.save(saved)
    saved = try store.load()
    try saved.connect(home, album: one)
    precondition(saved.policy.aliases["A"] == "b" && saved.receipts[old.id] != nil)
    precondition(saved.policy.rules["A"] == .withOthers && saved.policy.includePets)
    let raw = #"{"id":"pending","items":[],"received":[],"skipped":[],"unavailable":0}"#
    saved.pending = try JSONDecoder().decode(PendingBatch.self, from: Data(raw.utf8))
    for other in [two, recovered] {
        do { try saved.connect(home, album: other); fatalError("resumed on a different generation") }
        catch TransferError.changed {}
    }
    try saved.connect(moved, album: one)
    precondition(saved.pending?.id == "pending" && saved.address == moved)
    saved.pending = nil
    try saved.connect(home, album: recovered)
    precondition(saved.receipts.isEmpty && saved.policy.aliases.isEmpty)
    precondition(!one.sameDestination(as: two) && !one.sameDestination(as: recovered))
    precondition(saved.library == history.library && saved.policy.included.isEmpty && !saved.policy.includePets)
    try store.save(history)
    print("Album identity, replacement, recovery and change of address passed")
}
