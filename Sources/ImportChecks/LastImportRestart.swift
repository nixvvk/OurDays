import AlbumCore
import Foundation

/// An invented album that takes photos one batch at a time and videos into its queue.
private actor RestartAlbum {
    let maxBatch: Int
    var batches = [[String]]()
    var queued = [String: String]()
    /// The app is closed when it asks for the state of the import the first time.
    var closes = true

    /// Photos of which the album had this very edit and can never use it.
    let refused: [String]

    init(maxBatch: Int, refused: [String] = []) {
        self.maxBatch = maxBatch
        self.refused = refused
    }

    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        let path = request.url!.path
        func body() -> [String: Any] { (try? JSONSerialization.jsonObject(with: request.httpBody ?? Data())) as? [String: Any] ?? [:] }
        func reply(_ value: [String: Any], _ code: Int = 200) throws -> (Data, Int) { (try JSONSerialization.data(withJSONObject: value), code) }
        switch path {
        case "/api/import/info":
            return try reply(["contract": 2, "album": "Example", "albumId": "one", "generation": 1, "backgroundImport": true, "knownDetails": true,
                              "members": [["id": "a", "name": "Mia", "kind": "person", "group": "family", "aliases": []] as [String: Any]],
                              "video": ["version": 1, "formats": ["mov", "mp4"], "chunkBytes": 64, "maxBatch": 1, "freeBytes": 1024, "maxBytes": 1024]])
        case "/api/uploads/status":
            return try reply(["enabled": true, "indexReady": true, "keepsOriginals": true, "maxBatch": maxBatch, "maxFileBytes": 41943040,
                              "formats": ["JPEG", "PNG"], "error": ""])
        case "/api/import/known": return try reply(["known": [], "older": [], "refused": refused.map { ["id": $0, "reason": "format"] }])
        case "/api/import/batches":
            batches.append([])
            return try reply(["id": String(format: "%032x", batches.count)], 201)
        case "/api/import/runs/status":
            if closes { closes = false; throw CancellationError() }
            return try reply(["state": "complete", "total": queued.count, "checked": queued.count, "added": queued.count, "alreadyInAlbum": 0,
                              "waiting": 0, "failed": 0, "blocked": 0])
        default:
            let parts = path.split(separator: "/").map(String.init), batch = parts[3], index = Int(batch, radix: 16)! - 1
            switch parts.last! {
            case "files":
                // The app may send a file again when it was closed before it wrote down the answer.
                let id = request.value(forHTTPHeaderField: "X-Upload-Id")!
                if !batches[index].contains(id) { batches[index].append(id) }
                return (Data(), 202)
            case "finish": return try reply(["added": batches[index].count, "waiting": 0, "alreadyInAlbum": 0, "failed": 0, "events": []])
            case "videos": return try reply(["video": batch, "state": "received", "offset": 10], 201)
            case "queue":
                queued[batch] = (body()["photos"] as! [[String: Any]])[0]["id"] as? String
                return try reply(["accepted": 1], 202)
            default:
                if let video = queued[batch] { return try reply(["files": [["id": video, "status": "published"]]]) }
                return try reply(["files": batches[index].map { ["id": $0, "status": "ready"] }])
            }
        }
    }
}

/// "Photos and videos", and the app is closed in the middle. Only what the import really came to may move its day.
func checkLastImportRestart(file: CurrentFile) async throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("last-import-restart-" + UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: root) }
    let taken = Date(timeIntervalSince1970: 1_700_000_000)
    let shots = (0..<3).map { index -> Shot in
        var shot = Shot(id: "photo-\(index)/L0/001", cards: ["A"])
        shot.date = taken
        shot.revision = taken
        return shot
    }

    func open(_ name: String, maxBatch: Int, refused: [String] = []) async throws -> (HistoryFile, AlbumClient, AlbumInfo) {
        let package = root.appendingPathComponent(name)
        try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
        let store = try HistoryFile(package: package, root: package), server = RestartAlbum(maxBatch: maxBatch, refused: refused)
        let client = try AlbumClient("https://album.invalid") { try await server.exchange($0) }
        let album = try await client.info()
        var history = try store.load()
        try history.connect(client.address.url.absoluteString, album: album)
        history.policy.media = .both
        history.policy.rules["A"] = .include
        history.policy.aliases["A"] = "a"
        try store.save(history)
        _ = try store.begin(ImportRun(read: "2026-12-15", media: .both, videosDone: false), expected: history)
        return (store, client, album)
    }
    func photos(_ store: HistoryFile, _ client: AlbumClient, _ album: AlbumInfo, missing: Int?, closeAt: Int?, edited: Int? = nil) async throws -> TransferProgress {
        var transfer = Transfer(client: client, store: store, history: try store.load(), read: { shot in
            if shot.id == closeAt.map({ "photo-\($0)/L0/001" }) { throw CancellationError() }
            if shot.id == missing.map({ "photo-\($0)/L0/001" }) { throw ImportProblem.notLocal }
            if shot.id == edited.map({ "photo-\($0)/L0/001" }) { throw ImportProblem.itemChanged }
            return file
        }, update: { _ in })
        transfer.pause = { _ in }
        return try await transfer.run(shots, expected: album)
    }

    // Closed while the photos are sent. The app goes on without videos, so their day stays. An unavailable photo from before
    // the restart still counts, in the batch that was interrupted and in one that was finished already.
    for (name, missing, maxBatch) in [("photos", nil, 3), ("same-batch", 0, 3), ("earlier-batch", 0, 1)] as [(String, Int?, Int)] {
        let (store, client, album) = try await open(name, maxBatch: maxBatch)
        do {
            _ = try await photos(store, client, album, missing: missing, closeAt: 2)
            preconditionFailure("The app was closed")
        } catch is CancellationError {}
        let closed = try store.load()
        precondition(closed.unfinished && closed.importRun?.videosDone == false, name)
        let again = try store.begin(ImportRun(read: "2026-12-20", media: .photos), expected: closed)
        precondition(again.importRun == closed.importRun, "An import that goes on keeps what it began with")
        let result = try await photos(store, client, album, missing: missing, closeAt: nil)
        precondition(result.unavailable == (missing == nil ? 0 : 1), name)
        try store.finish(result)
        let days = try store.load().importedDays()
        precondition(days.photos == (missing == nil ? "2026-12-15" : nil) && days.videos == nil, name)
    }

    // Somebody edits one photo in Photos while the import runs. The others still go, and the day stays, so the next import takes the edit.
    do {
        let (store, client, album) = try await open("edited", maxBatch: 1)
        let result = try await photos(store, client, album, missing: nil, closeAt: nil, edited: 1)
        precondition(result.added == 2 && result.unavailable == 1 && result.edited == 1 && result.failed == 0)
        try store.finish(result)
        let after = try store.load()
        precondition(after.importedDays().photos == nil)
    }

    // Stopped after some photos were handed over, and then one of those is edited. Resume must not end there.
    do {
        let (store, client, album) = try await open("edited-later", maxBatch: 1)
        func go(_ shots: [Shot], closeAt: String? = nil) async throws -> TransferProgress? {
            var transfer = Transfer(client: client, store: store, history: try store.load(), read: { shot in
                if shot.id == closeAt { throw CancellationError() }
                return file
            }, update: { _ in })
            transfer.pause = { _ in }
            transfer.allowBackground = true
            do { return try await transfer.run(shots, expected: album) } catch is CancellationError { return nil }
        }
        let first = try await go(shots, closeAt: shots[2].id)
        precondition(first == nil, "The app was closed")
        let half = try store.load()
        precondition(half.unfinished && !half.processingOnAlbum)
        var now = shots
        now[0].revision = taken.addingTimeInterval(60)
        let second = try await go(now)
        precondition(second == nil, "Closed again, but only while it waits for the album")
        let last = try await go(now)
        precondition(last?.added == 3 && last?.total == 3 && last?.failed == 0)
    }

    // The album had one of the photos before and can never use it. Sending it again changes nothing, so it must not hold the day for ever.
    do {
        let (store, client, album) = try await open("refused", maxBatch: 3, refused: [shots[0].id])
        let result = try await photos(store, client, album, missing: nil, closeAt: nil)
        precondition(result.failed == 1 && result.added == 2)
        try store.finish(result)
        let days = try store.load().importedDays()
        precondition(days.photos == "2026-12-15")
    }

    // Every video was handed over, and the app is closed before the album answers. A video that was only in iCloud must not be forgotten.
    for missing in [false, true] {
        let (store, client, album) = try await open("videos-\(missing)", maxBatch: 3)
        let sent = try await photos(store, client, album, missing: nil, closeAt: nil)
        try store.photosDone(sent)
        let clips = ["one", "cloud"].map {
            Clip(id: $0, revision: taken, taken: taken, seconds: 10, bytes: 10, cloud: nil, location: nil, format: "mp4")
        }
        let videos = VideoTransfer(client: client, store: store, expected: album, update: { _ in })
        do {
            _ = try await videos.run(clips, history: store.load(), progress: sent, validate: { _ in }, export: { clip, url in
                if missing && clip.sourceID == "cloud" { throw ImportProblem.notLocal }
                try Data(repeating: 1, count: 10).write(to: url)
            })
            preconditionFailure("The app was closed")
        } catch is CancellationError {}
        let closed = try store.load()
        precondition(closed.processingOnAlbum && closed.importRun?.videosDone == true)
        var watcher = Transfer(client: client, store: store, history: closed, read: { _ in throw TransferError.changed }, update: { _ in })
        watcher.pause = { _ in }
        let result = try await watcher.follow()
        precondition(result.unavailable == (missing ? 1 : 0) && result.added == shots.count + clips.count - result.unavailable)
        try store.finish(result)
        let days = try store.load().importedDays()
        precondition(days.photos == "2026-12-15" && days.videos == (missing ? nil : "2026-12-15"))
    }
    print("Closed in the middle: only photos and videos that the import came to move their day")
}
