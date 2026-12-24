import AlbumCore
import Foundation

private struct Table: Decodable {
    struct Case: Decodable {
        let id: String
        let kept: [AlbumLibrary]
        let own: Bool
        let source: String
        let media: MediaChoice
        let include: [String]
        let minimum: Int
        let offers: [String]
        let answer, start: String?
        let everything: Bool
        let leftOut: [String]
    }
    struct Part: Decodable { let cases: [Case] }
    let computers: Part
}

/// An album that a computer is connected to, with one photo that it has already. It keeps what the app reports.
private final class DaysAlbum: @unchecked Sendable {
    let album = CodeAlbum(), keys = MemoryKeys()
    var kept = [[String: Any]](), reports = [[String: Any]](), answer = 200

    init() {
        album.details = ["knownDetails": true, "backgroundImport": true,
                         "members": ["anna", "leo"].map { ["id": $0, "name": $0, "kind": "person", "group": "family", "aliases": [String]()] as [String: Any] },
                         "video": ["version": 1, "formats": ["mov"], "chunkBytes": 64, "maxBatch": 1, "freeBytes": 1024, "maxBytes": 1024] as [String: Any]]
        album.more = { [unowned self] path, body in
            switch path {
            case "/api/uploads/status":
                return (["enabled": true, "indexReady": true, "keepsOriginals": true, "maxBatch": 9, "maxFileBytes": 41943040, "formats": ["JPEG"], "error": ""] as [String: Any], 200)
            case "/api/import/known": return (["known": (body["photos"] as! [[String: Any]]).map { $0["id"]! }, "older": [], "refused": []] as [String: Any], 200)
            case "/api/import/history":
                if body.isEmpty { return (["member": "anna", "libraries": kept] as [String: Any], 200) }
                if answer == 0 { throw TransferError.connection }
                reports.append(body)
                return ([String: Any](), answer)
            default: preconditionFailure(path)
            }
        }
    }

    func connected() async throws -> (AlbumClient, AlbumInfo) {
        let open = try album.open()
        return try await open.connect(code: album.code, computer: "", info: try await open.info(), keys: keys, wire: album.wire)
    }
}

func checkLibraryDays() async throws {
    let raw = try Data(contentsOf: URL(fileURLWithPath: "Fixtures/LastImport.json"))
    let table = try JSONDecoder().decode(Table.self, from: raw).computers.cases
    let plain = ((try JSONSerialization.jsonObject(with: raw) as! [String: Any])["computers"] as! [String: Any])["cases"] as! [[String: Any]]
    let base = FileManager.default.temporaryDirectory.appendingPathComponent("library-days-" + UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: base) }
    let today = LocalDay.date("2026-12-23")!.addingTimeInterval(3600)
    var taken = Shot(id: "photo/L0/001", cards: ["a"])
    taken.date = today
    taken.revision = today

    /// One import of a photo that the album has already, as the app does it.
    func run(_ store: HistoryFile, _ client: AlbumClient, _ info: AlbumInfo, media: MediaChoice, start: String?, leftOut: [String] = []) async throws {
        var history = try store.load()
        history = try store.begin(ImportRun(read: "2026-12-23", start: start, media: media, videosDone: media == .photos), expected: history)
        var transfer = Transfer(client: client, store: store, history: history, read: { _ in preconditionFailure("known") }, update: { _ in })
        var result = try await transfer.run([taken], expected: info)
        if leftOut.contains("photos") { result.unavailable += 1 }
        if media != .photos {
            try store.photosDone(result)
            result = try await VideoTransfer(client: client, store: store, expected: info, update: { _ in })
                .run([], history: try store.load(), progress: result, validate: { _ in }, export: { _, _ in })
            if leftOut.contains("videos") { result.failed += 1 }
        }
        try store.finish(result)
    }
    func open(_ name: String, _ client: AlbumClient, _ info: AlbumInfo, include: [String] = ["anna", "leo"], minimum: Int = 1, takeout: Bool = false,
              media: MediaChoice = .both) throws -> HistoryFile {
        let package = base.appendingPathComponent(name)
        try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
        let store = try HistoryFile(package: package, root: package, takeout: takeout)
        var history = try store.load()
        try history.connect(client.address.url.absoluteString, album: info)
        history.policy.media = media
        history.policy.minimum = minimum
        for (card, member) in zip(["a", "b"], include) {
            history.policy.rules[card] = .include
            history.policy.aliases[card] = member
        }
        try store.save(history)
        return store
    }

    for (item, all) in zip(table, plain) {
        let home = DaysAlbum()
        home.album.details["minimumMembers"] = true
        home.kept = (all["kept"] as! [[String: Any]]).map { $0.merging(["last": NSNull()]) { $1 } }
        let (client, info) = try await home.connected()
        let takeout = item.source == "google-takeout"
        let store = try open(item.id, client, info, include: item.include, minimum: item.minimum, takeout: takeout, media: item.media)
        if item.minimum == 2 || item.include.count > 1 { taken.cards = ["a", "b"] } else { taken.cards = ["a"] }
        var history = try store.load()
        if item.own { history.record(taken, as: .confirmed) }
        let libraries = try await client.libraries()
        precondition(libraries == item.kept, item.id)
        precondition(history.offers(libraries).map(\.library) == item.offers, "\(item.id): \(history.offers(libraries).map(\.library))")
        if let old = libraries.first(where: { $0.library == item.answer }) {
            history.goOn(from: old)
            precondition(old.leavesOut(history.policy) == item.everything, item.id)
            precondition(history.offers(libraries).isEmpty, item.id)
        } else { precondition(!item.everything, item.id) }
        if !item.own { precondition(history.nextStart(for: item.media, now: today).map { LocalDay.text($0) } == item.start, item.id) }
        try store.save(history)
        try await run(store, client, info, media: item.media, start: item.start, leftOut: item.leftOut)
        try await client.deliverReports(store)
        precondition(home.reports.count == 1, item.id)
        var said = home.reports[0]
        let scope = ["albumId", "generation", "source", "library"].map { said.removeValue(forKey: $0) }
        precondition(scope[0] as? String == home.album.albumId && scope[1] as? Int == 3 && scope[2] as? String == item.source)
        precondition(scope[3] as? String == history.library && (said as NSDictionary).isEqual(to: all["report"] as! [String: Any]), "\(item.id): \(said)")
        try await client.deliverReports(store)
        let after = try store.load()
        precondition(home.reports.count == 1 && after.continued == nil && after.importRun == nil, item.id)
    }

    // The album does not answer: the report waits, also across a later import, and both come in their order. A name of somebody else gets nothing.
    let home = DaysAlbum()
    var (client, info) = try await home.connected()
    taken.cards = ["a", "b"]
    let store = try open("waits", client, info)
    home.answer = 0
    for start in [nil, "2026-12-20"] as [String?] {
        try await run(store, client, info, media: .photos, start: start)
        do { try await client.deliverReports(store); preconditionFailure("no answer") } catch TransferError.connection {}
    }
    home.answer = 503
    do { try await client.deliverReports(store); preconditionFailure("busy") } catch TransferError.connection {}
    home.reports = []
    home.answer = 202
    let folder = store.reportsForChecks
    precondition(FileManager.default.fileExists(atPath: folder.path) && !home.keys.text.isEmpty)
    let written = try String(contentsOf: folder, encoding: .utf8)
    precondition(!written.contains("Bearer") && !home.album.calls.compactMap(\.key).contains { written.contains($0.dropFirst(7)) })
    try await client.deliverReports(store)
    precondition(home.reports.map { $0["start"] as? String } == [nil, "2026-12-20"] && !FileManager.default.fileExists(atPath: folder.path))
    // What the album refuses for good is dropped. It only means an earlier start.
    for refused in [400, 404, 409] {
        home.answer = refused
        try await run(store, client, info, media: .photos, start: nil)
        try await client.deliverReports(store)
        precondition(!FileManager.default.fileExists(atPath: folder.path))
    }

    // Without a code nothing is written down and nothing is asked.
    home.reports = []
    let nameless = try home.album.open()
    info = try await nameless.info()
    client = nameless
    let other = try open("nameless", client, info)
    try await run(other, client, info, media: .photos, start: nil)
    try await client.deliverReports(other)
    let nothing = try await client.libraries()
    precondition(nothing.isEmpty && home.reports.isEmpty && !FileManager.default.fileExists(atPath: other.reportsForChecks.path))
    print("A new computer goes on where the old one stopped, and every finished import is reported once")
}
