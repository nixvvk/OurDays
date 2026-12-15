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
        case "/api/import/batches": return (try JSONEncoder().encode(["id": fresh]), 201)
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
