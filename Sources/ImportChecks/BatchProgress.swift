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
        case "/api/import/info" where polls >= 4 && !stalled:
            // The server was upgraded while this Mac was paused on a full batch.
            return (Data(("{\"backgroundImport\":true," + String(decoding: info.dropFirst(), as: UTF8.self)).utf8), 200)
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
            task.allowBackground = true // old server must keep the original finish protocol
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
        if stalled {
            precondition(final.sendingAhead && final.uploadDone == shots.count)
            precondition(log.allSatisfy { !$0.sendingAhead || $0.uploadDone <= $0.total })
        }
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
    try await checkLostHandoff(root: root, file: file, shots: shots, info: info, limits: limits)
    print("Slow checks, real stall, lost file and finish replies, and resume without retransmission passed")
}

private actor LostHandoff {
    var run: String?
    var sent = 0
    var queued = 0
    var polls = 0
    let batch = String(repeating: "e", count: 32)

    func exchange(_ request: URLRequest, info: Data, limits: Data) throws -> (Data, Int) {
        let path = request.url!.path
        let payload = request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        switch path {
        case "/api/import/info": return (info, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known": return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches":
            precondition(sent == 0)
            return (Data("{\"id\":\"\(batch)\"}".utf8), 201)
        case "/api/uploads/batches/\(batch)/files":
            sent += 1
            precondition(sent <= 2)
            return (Data(), 202)
        case "/api/import/batches/\(batch)/queue":
            queued += 1
            precondition(queued == 1)
            run = payload?["run"] as? String
            precondition(run?.count == 32)
            throw CancellationError() // server accepted, client did not save its response
        case "/api/import/runs/status":
            precondition(run != nil && payload?["run"] as? String == run)
            if let id = payload?["batch"] as? String {
                precondition(id == batch)
                return (Data(#"{"accepted":2}"#.utf8), 200)
            }
            polls += 1
            if polls == 1 {
                precondition(payload?["seal"] as? Int == 2)
                return (Data(#"{"state":"processing","total":2,"checked":1,"added":0,"waiting":0,"alreadyInAlbum":0,"failed":0,"blocked":0,"secondsRemaining":60}"#.utf8), 200)
            }
            precondition(payload?["includeProcessing"] as? Bool == true && payload?["seal"] == nil)
            if polls == 2 {
                return (Data(#"{"state":"complete","total":2,"checked":2,"added":1,"waiting":1,"alreadyInAlbum":0,"failed":0,"blocked":0,"processing":{"state":"processing","stages":[{"module":"faces","done":0,"total":1,"active":true,"failed":false}],"secondsRemaining":42}}"#.utf8), 200)
            }
            precondition(polls == 3)
            return (Data(#"{"state":"complete","total":2,"checked":2,"added":1,"waiting":1,"alreadyInAlbum":0,"failed":0,"blocked":0,"processing":{"state":"complete","stages":[{"module":"faces","done":1,"total":1,"active":false,"failed":false}]}}"#.utf8), 200)
        case "/api/uploads/batches/\(batch)":
            return (Data(#"{"files":[{"id":"one","status":"published"},{"id":"two","status":"document"}]}"#.utf8), 200)
        default: preconditionFailure("An async transfer must not issue an interactive finish")
        }
    }
}

private func checkLostHandoff(root: URL, file: CurrentFile, shots: [Shot], info: Data, limits: Data) async throws {
    let path = root.appendingPathComponent("async")
    try FileManager.default.createDirectory(at: path, withIntermediateDirectories: true)
    let target = try HistoryFile(package: path, root: path)
    let enabled = Data(("{\"backgroundImport\":true,\"processingProgress\":true," + String(decoding: info.dropFirst(), as: UTF8.self)).utf8)
    let peer = LostHandoff()
    let client = try AlbumClient("https://album.invalid") { try await peer.exchange($0, info: enabled, limits: limits) }
    let album = try await client.info()
    var history = History()
    history.connect(client.address.url.absoluteString)
    history.policy.rules["A"] = .include
    history.policy.aliases["A"] = "a"
    try target.save(history)
    var task = Transfer(client: client, store: target, history: history, read: { _ in file }, update: { _ in })
    task.allowBackground = true
    do { _ = try await task.run(shots, expected: album); preconditionFailure() } catch is CancellationError {}
    let saved = try target.load()
    precondition(!saved.processingOnAlbum && saved.pending != nil && HistoryFile.recent(root: path) == nil)
    let clock = BatchClock()
    var retry = Transfer(client: client, store: target, history: saved, read: { _ in preconditionFailure() },
                         update: { clock.record($0) })
    retry.allowBackground = true
    retry.pause = { _ in }
    let result = try await retry.run(shots, expected: album)
    precondition(clock.updates.contains { $0.handedOff && $0.batchDone == 1 && $0.secondsRemaining == 60 })
    precondition(clock.updates.contains { $0.processingStages.first?.done == 0 && $0.secondsRemaining == 42 })
    precondition(result.trackingProcessing && result.processingStages.first?.done == 1)
    precondition(result.received == 2 && result.waiting == 1 && result.added == 1)
    let completed = try target.load()
    precondition(!completed.unfinished && completed.receipts[shots[1].id]?.result == .waiting)
    print("Lost handoff reply recovered from the original batch and private holds retained")
}
