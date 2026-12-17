import AlbumCore
import Foundation

// Drive the production transfer loop without a real library or ten-minute sleeps.
private final class BatchClock: @unchecked Sendable {
    private let lock = NSLock()
    private var time = ContinuousClock.now
    private var log = [TransferProgress]()
    var instant: ContinuousClock.Instant { lock.withLock { time } }
    var updates: [TransferProgress] { lock.withLock { log } }
    func record(_ value: TransferProgress) { lock.withLock { log.append(value) } }
    func advance(_ seconds: Int) { lock.withLock { time = time.advanced(by: .seconds(seconds)) } }
}

private actor BatchServer {
    let info, limits: Data
    let id = String(repeating: "1", count: 32)
    private var files = [String]()
    private var finishedBody: Data?
    private var polls = 0, batches = 0, finishes = 0
    private var missedPoll = false
    private var stalled: Bool
    init(_ info: Data, _ limits: Data, stalled: Bool) {
        self.info = info
        self.limits = limits
        self.stalled = stalled
    }
    func recover() {
        precondition(polls == 4 && finishes == 0)
        stalled = false
    }
    func verify() {
        precondition(batches == 1 && files == ["one", "two"] && finishes == 2)
    }
    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        switch request.url!.path {
        case "/api/import/info": return (info, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known": return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches":
            batches += 1
            return (Data("{\"id\":\"\(id)\"}".utf8), 201)
        case "/api/uploads/batches/\(id)/files":
            files.append(request.value(forHTTPHeaderField: "X-Upload-Id")!)
            if files.count == 1 { throw TransferError.connection } // accepted, but no reply
            return (Data(), 202)
        case "/api/uploads/batches/\(id)":
            if files.count == 1 {
                return (Data(#"{"files":[{"id":"one","status":"queued"}]}"#.utf8), 200)
            }
            if !missedPoll {
                missedPoll = true
                return (Data(), 504)
            }
            polls += 1
            precondition(polls <= 6, "Repeated status changes must not extend a stall")
            let first = polls >= 2 ? "ready" : "queued"
            let last = !stalled && polls >= 3 ? "ready" : polls.isMultiple(of: 2) ? "queued" : "processing"
            return (Data("""
                {"files":[{"id":"one","status":"\(first)"},{"id":"two","status":"\(last)"}]}
                """.utf8), 200)
        case "/api/import/batches/\(id)/finish":
            precondition(!stalled && polls >= 3)
            finishes += 1
            if finishes == 1 {
                finishedBody = request.httpBody
                throw TransferError.connection
            }
            precondition(request.httpBody != nil && request.httpBody == finishedBody)
            return (Data(#"{"added":2,"alreadyInAlbum":0,"waiting":0,"failed":0}"#.utf8), 200)
        default: preconditionFailure("Unexpected route")
        }
    }
}

func checkBatchProgress(root: URL, file: CurrentFile, info: Data, limits: Data) async throws {
    let address = "https://album.invalid"
    let shots = ["one", "two"].map { id -> Shot in
        var shot = Shot(id: id + "/L0/001", cards: ["A"])
        shot.revision = Date(timeIntervalSince1970: 100)
        return shot
    }
    for stalled in [false, true] {
        let folder = root.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let store = try HistoryFile(package: folder, root: folder)
        var history = History()
        history.connect(address)
        history.policy.rules["A"] = .include
        history.policy.aliases["A"] = "a"
        try store.save(history)
        let wire = BatchServer(info, limits, stalled: stalled)
        let client = try AlbumClient(address) { try await wire.exchange($0) }
        let album = try await client.info()
        let clock = BatchClock()
        func run(resuming: Bool) async throws -> TransferProgress {
            var task = Transfer(client: client, store: store, history: try store.load(), read: { _ in
                precondition(!resuming, "Resume reread an acknowledged file")
                return file
            }, update: { clock.record($0) })
            task.now = { clock.instant }
            task.pause = { _ in
                clock.advance(clock.updates.last?.retrySeconds == 0 ? (stalled ? 300 : 400) : 1)
            }
            return try await task.run(shots, expected: album)
        }
        let final: TransferProgress
        if stalled {
            do { _ = try await run(resuming: false); preconditionFailure("Missing idle timeout") }
            catch TransferError.server(let text) { precondition(text.contains("10")) }
            let saved = try store.load()
            precondition(saved.pending != nil && saved.receipts.isEmpty)
            await wire.recover()
            final = try await run(resuming: true)
        } else {
            // 800 seconds of checks, with one result after 400 seconds.
            final = try await run(resuming: false)
        }
        await wire.verify()
        let log = clock.updates
        precondition(log.filter { $0.retrySeconds == 1 }.count == 3)
        precondition(log.contains { $0.retrySeconds == 1 && $0.checking })
        precondition(log.contains { $0.checking && $0.batchDone == 1 && $0.batchSize == 2 && $0.resolved == 0 })
        precondition(log.contains { $0.checking && $0.batchDone == 2 })
        precondition(final.total == 2 && final.resolved == 2 && final.added == 2 && final.received == 2)
        let saved = try store.load()
        precondition(saved.pending == nil && saved.receipts.count == 2)
    }
    let store = try HistoryFile(package: root, root: root)
    let album = try JSONDecoder().decode(AlbumInfo.self, from: info)
    var state = History()
    state.connect(address)
    for problem in [TransferError.connection, .certificate, .contract, .server("Refused")] {
        let clock = BatchClock()
        let client = try AlbumClient(address) { _ in throw problem }
        var task = Transfer(client: client, store: store, history: state,
                            read: { _ in preconditionFailure() }, update: { clock.record($0) })
        task.pause = { _ in }
        do { _ = try await task.run(shots, expected: album); preconditionFailure() }
        catch let error as TransferError { precondition(error.localizedDescription == problem.localizedDescription) }
        let delays = clock.updates.map(\.retrySeconds).filter { $0 > 0 }
        if case .connection = problem {
            precondition(delays == [1, 2, 4, 8])
        } else {
            precondition(delays.isEmpty)
        }
    }
    print("Slow checks, real stall, lost file and finish replies, and resume without retransmission passed")
}
