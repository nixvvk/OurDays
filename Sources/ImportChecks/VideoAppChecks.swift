import AlbumCore
import Foundation
import SQLite3

private struct Names: Decodable {
    struct Example: Decodable { let name: String; let app: String? }
    let names: [Example]
}

/// The names that WhatsApp gives, the lines of the preview, and that a tick changes what is sent without a new question.
func checkVideoApps(_ root: URL) async throws {
    let table = try JSONDecoder().decode(Names.self, from: Data(contentsOf: root.appendingPathComponent("Fixtures/VideoApps.json")))
    precondition(table.names.count > 10)
    for item in table.names { precondition(VideoApp.named(item.name) == item.app, item.name) }

    let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: temp) }
    let store = try HistoryFile(package: temp, root: temp)
    var saved = try store.load()
    let server = VideoAlbum()
    let client = try AlbumClient("https://album.invalid") { try await server.exchange($0) }
    let album = try await client.info()
    try saved.connect(client.address.url.absoluteString, album: album)
    let day = Date(timeIntervalSince1970: 1600000000)
    func clip(_ id: String, _ app: String?, cloud: Bool? = false, seconds: Double = 5) -> Clip {
        Clip(id: id, revision: day, taken: day, seconds: seconds, bytes: 10, cloud: cloud, location: nil, format: "mp4", app: app)
    }
    let items = [clip("known", "WhatsApp"), clip("long", "WhatsApp", seconds: 601), clip("chat", "WhatsApp"),
                 clip("cloud", "WhatsApp", cloud: true), clip("own", nil), clip("other", nil, cloud: nil)]
    var preview = try await VideoPreview.check(items, history: saved, album: album, client: client, network: true)
    func lines(_ value: VideoPreview) -> [String] { value.apps.map { "\($0.app) \($0.count)" } }
    precondition(lines(preview) == ["WhatsApp 2", " 2"] && preview.ready.count == 4 && preview.leftOutByApp == 0)
    preview.leftOutApps = ["WhatsApp"]
    precondition(preview.ready.map(\.sourceID) == ["own", "other"] && preview.leftOutByApp == 2 && preview.cloud.isEmpty)
    precondition(lines(preview) == ["WhatsApp 2", " 2"] && preview.known == 1 && preview.long == 1)

    // The choice comes back with the next import, and nothing slips past it at the moment of sending.
    saved.policy.media = .videos
    saved.policy.leftOutApps = ["WhatsApp"]
    try store.save(saved)
    saved = try store.load()
    let next = try await VideoPreview.check(items, history: saved, album: album, client: client, network: true)
    precondition(next.ready.map(\.sourceID) == ["own", "other"])
    let transfer = VideoTransfer(client: client, store: store, expected: album, update: { _ in })
    do {
        _ = try await transfer.run([clip("chat", "WhatsApp")], history: saved, progress: TransferProgress(), validate: { _ in },
                                   export: { _, _ in preconditionFailure("A video that stays out was prepared") })
        preconditionFailure("A video that stays out was sent")
    } catch TransferError.changed {}

    // No list without a known app. But when all stay out for "not known", the line is there to take that back.
    let plain = [clip("own", nil)]
    saved.policy.leftOutApps = nil
    let quiet = try await VideoPreview.check(plain, history: saved, album: album, client: client, network: true)
    precondition(quiet.apps.isEmpty && quiet.ready.count == 1 && !quiet.hasPeopleMarks)
    saved.policy.leftOutApps = [VideoApp.unknown]
    let none = try await VideoPreview.check(plain, history: saved, album: album, client: client, network: true)
    precondition(none.ready.isEmpty && lines(none) == [" 1"])

    // "Only videos in which Photos found somebody": off by default, counts what stays out, persisted, enforced on send.
    saved.policy.leftOutApps = nil
    saved.policy.peopleVideosOnly = nil
    let mixed = [
        Clip(id: "p1", revision: day, taken: day, seconds: 5, bytes: 10, cloud: false, location: nil, format: "mp4", app: "WhatsApp", hasPerson: false),
        Clip(id: "p2", revision: day, taken: day, seconds: 5, bytes: 10, cloud: false, location: nil, format: "mp4", app: "Telegram", hasPerson: true),
        Clip(id: "p3", revision: day, taken: day, seconds: 5, bytes: 10, cloud: false, location: nil, format: "mp4", app: nil, hasPerson: false)
    ]
    var peoplePreview = try await VideoPreview.check(mixed, history: saved, album: album, client: client, network: true, appsFromPhotos: true)
    precondition(peoplePreview.appsFromPhotos && peoplePreview.hasPeopleMarks && !peoplePreview.peopleVideosOnly)
    precondition(peoplePreview.withPeopleCount == 1 && peoplePreview.withoutPeopleCount == 2 && peoplePreview.leftOutWithoutPeople == 0)
    precondition(lines(peoplePreview) == ["Telegram 1", "WhatsApp 1", " 1"])
    peoplePreview.leftOutApps = ["WhatsApp"]
    precondition(peoplePreview.withPeopleCount == 1 && peoplePreview.withoutPeopleCount == 1 && peoplePreview.leftOutByApp == 1)
    peoplePreview.peopleVideosOnly = true
    precondition(peoplePreview.ready.map(\.sourceID) == ["p2"] && peoplePreview.leftOutWithoutPeople == 1)
    saved.policy.peopleVideosOnly = true
    try store.save(saved)
    saved = try store.load()
    precondition(saved.policy.peopleVideosOnly == true)
    let keptPeople = try await VideoPreview.check(mixed, history: saved, album: album, client: client, network: true, appsFromPhotos: true)
    precondition(keptPeople.ready.map(\.sourceID) == ["p2"] && keptPeople.leftOutWithoutPeople == 2)
    do {
        _ = try await transfer.run([mixed[0]], history: saved, progress: TransferProgress(), validate: { _ in },
                                   export: { _, _ in preconditionFailure("A video without a found person was prepared") })
        preconditionFailure("A video without a found person was sent")
    } catch TransferError.changed {}
    // Turning the switch off lets the same video be sent on a later import, and sends no app or face fields.
    saved.policy.peopleVideosOnly = nil
    try store.save(saved)
    actor BodyBox {
        var items = [String]()
        func append(_ text: String) { items.append(text) }
    }
    let sentBodies = BodyBox()
    let batchID = String(repeating: "a", count: 32)
    let videoID = String(repeating: "b", count: 32)
    let spy = try AlbumClient("https://album.invalid") { req in
        func json(_ obj: [String: Any], _ code: Int = 200) throws -> (Data, Int) {
            (try JSONSerialization.data(withJSONObject: obj), code)
        }
        let path = req.url!.path
        switch path {
        case "/api/import/info":
            return try json(["contract": 2, "album": "Example", "members": [], "knownDetails": true,
                             "video": ["version": 1, "formats": ["mov", "mp4"], "chunkBytes": 1024, "maxBatch": 1, "freeBytes": 1024, "maxBytes": 1024]])
        case "/api/import/known":
            return try json(["known": [], "older": [], "refused": []])
        case "/api/import/batches":
            return try json(["id": batchID], 201)
        case "/api/import/batches/\(batchID)/videos":
            if let body = req.httpBody, let text = String(data: body, encoding: .utf8) { await sentBodies.append(text) }
            let obj = try JSONSerialization.jsonObject(with: req.httpBody!) as! [String: Any]
            return try json(["video": videoID, "state": "received", "offset": obj["size"] as! Int], 201)
        case "/api/uploads/batches/\(batchID)":
            let clientID = (try JSONSerialization.jsonObject(with: Data((await sentBodies.items.last ?? "{}").utf8)) as? [String: Any])?["client"] as? String ?? ""
            return try json(["files": [["id": clientID, "status": "ready"]]])
        case "/api/import/batches/\(batchID)/finish":
            return try json(["added": 1, "waiting": 0, "alreadyInAlbum": 0, "failed": 0])
        default:
            preconditionFailure("Unexpected path \(path)")
        }
    }
    let roomAlbum = try await spy.info()
    let spyTransfer = VideoTransfer(client: spy, store: store, expected: roomAlbum, update: { _ in })
    _ = try await spyTransfer.run([mixed[1]], history: saved, progress: TransferProgress(), validate: { _ in },
                                  export: { _, dest in try Data("video-data".utf8).write(to: dest) })
    let bodies = await sentBodies.items
    precondition(bodies.count == 1 && !bodies[0].contains("Telegram") && !bodies[0].contains("hasPerson") && !bodies[0].contains("app"))

    // Invented Photos.sqlite databases: modern columns, bundle-ID fallback, pet exclusion, missing columns, legacy layout.
    try checkPhotosVideoIndex(in: temp)
    print("Videos by app and Photos people: names, Photos DB, missing columns, toggle, saved choice and send guard passed")
}

private func makeSQLite(_ url: URL, _ sql: String) throws {
    var db: OpaquePointer?
    guard sqlite3_open_v2(url.path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nil) == SQLITE_OK, let db else {
        preconditionFailure("Could not create invented SQLite database")
    }
    defer { sqlite3_close(db) }
    var err: UnsafeMutablePointer<CChar>?
    if sqlite3_exec(db, sql, nil, nil, &err) != SQLITE_OK {
        let msg = err.map { String(cString: $0) } ?? "unknown sqlite error"
        sqlite3_free(err)
        preconditionFailure("Invented SQLite setup failed: \(msg)")
    }
}

private func checkPhotosVideoIndex(in temp: URL) throws {
    // 1. Modern Photos schema: display name, bundle ID only, renamed WhatsApp, Telegram, human face (named & unnamed), pet face only.
    let modern = temp.appendingPathComponent("modern.sqlite")
    try makeSQLite(modern, """
        CREATE TABLE ZASSET(Z_PK INTEGER PRIMARY KEY, ZUUID TEXT);
        CREATE TABLE ZADDITIONALASSETATTRIBUTES(Z_PK INTEGER PRIMARY KEY, ZASSET INTEGER, ZIMPORTEDBYDISPLAYNAME TEXT, ZIMPORTEDBYBUNDLEIDENTIFIER TEXT);
        CREATE TABLE ZDETECTEDFACE(Z_PK INTEGER PRIMARY KEY, ZASSETFORFACE INTEGER, ZPERSONFORFACE INTEGER, ZDETECTIONTYPE INTEGER);
        INSERT INTO ZASSET VALUES
            (1, 'AAA-111'),
            (2, 'BBB-222'),
            (3, 'CCC-333'),
            (4, 'DDD-444'),
            (5, 'EEE-555'),
            (6, 'FFF-666');
        INSERT INTO ZADDITIONALASSETATTRIBUTES VALUES
            (1, 1, 'WhatsApp', 'net.whatsapp.WhatsApp'),
            (2, 2, 'Telegram', 'ph.telegra.Telegraph'),
            (3, 3, '', 'net.whatsapp.WhatsAppSMB'),
            (4, 4, NULL, 'ru.keepcoder.Telegram'),
            (5, 5, 'Camera', 'com.apple.camera'),
            (6, 6, '', NULL);
        INSERT INTO ZDETECTEDFACE VALUES
            (1, 2, 10, 1),
            (2, 4, NULL, 1),
            (3, 5, 20, 3),
            (4, 6, 21, 4);
    """)
    let info = try PhotosVideoInfo.read(database: modern, ids: ["aaa-111/L0/001", "BBB-222/L0/001", "CCC-333", "DDD-444", "EEE-555", "FFF-666"])
    precondition(info.hasAppColumns && info.hasPeopleTable)
    precondition(info.app(for: "aaa-111/L0/001") == "WhatsApp")
    precondition(info.app(for: "BBB-222/L0/001") == "Telegram")
    precondition(info.app(for: "CCC-333") == "WhatsApp")
    precondition(info.app(for: "DDD-444") == "Telegram")
    precondition(info.app(for: "EEE-555") == "Camera")
    precondition(info.app(for: "FFF-666") == nil)
    precondition(info.hasPerson(in: "BBB-222/L0/001") && info.hasPerson(in: "DDD-444"))
    precondition(!info.hasPerson(in: "aaa-111/L0/001") && !info.hasPerson(in: "EEE-555") && !info.hasPerson(in: "FFF-666"))

    // 2. Missing source-app columns and missing ZDETECTEDFACE (future/older macOS): degrades cleanly, never throws.
    let stripped = temp.appendingPathComponent("stripped.sqlite")
    try makeSQLite(stripped, """
        CREATE TABLE ZASSET(Z_PK INTEGER PRIMARY KEY, ZUUID TEXT);
        CREATE TABLE ZADDITIONALASSETATTRIBUTES(Z_PK INTEGER PRIMARY KEY, ZASSET INTEGER, ZORIGINALFILENAME TEXT);
        INSERT INTO ZASSET VALUES (1, 'AAA-111');
        INSERT INTO ZADDITIONALASSETATTRIBUTES VALUES (1, 1, 'VID-20260101-WA0001.mp4');
    """)
    let fallback = try PhotosVideoInfo.read(database: stripped, ids: ["AAA-111/L0/001"])
    precondition(!fallback.hasAppColumns && !fallback.hasPeopleTable && fallback.apps.isEmpty && fallback.withPeople.isEmpty)

    // 3. Missing ZADDITIONALASSETATTRIBUTES table entirely.
    let noAttr = temp.appendingPathComponent("no-attr.sqlite")
    try makeSQLite(noAttr, """
        CREATE TABLE ZASSET(Z_PK INTEGER PRIMARY KEY, ZUUID TEXT);
        INSERT INTO ZASSET VALUES (1, 'AAA-111');
    """)
    let noAttrInfo = try PhotosVideoInfo.read(database: noAttr, ids: ["AAA-111"])
    precondition(!noAttrInfo.hasAppColumns && noAttrInfo.apps.isEmpty)

    // 4. Legacy layout: ZASSET.ZADDITIONALATTRIBUTES join, bundle ID column only, and ZDETECTEDFACE(ZASSET, ZPERSON).
    let legacy = temp.appendingPathComponent("legacy.sqlite")
    try makeSQLite(legacy, """
        CREATE TABLE ZASSET(Z_PK INTEGER PRIMARY KEY, ZUUID TEXT, ZADDITIONALATTRIBUTES INTEGER);
        CREATE TABLE ZADDITIONALASSETATTRIBUTES(Z_PK INTEGER PRIMARY KEY, ZIMPORTEDBYBUNDLEIDENTIFIER TEXT);
        CREATE TABLE ZDETECTEDFACE(Z_PK INTEGER PRIMARY KEY, ZASSET INTEGER, ZPERSON INTEGER);
        INSERT INTO ZASSET VALUES (1, 'LEG-1', 99), (2, 'LEG-2', 100);
        INSERT INTO ZADDITIONALASSETATTRIBUTES VALUES (99, 'org.whispersystems.signal'), (100, 'com.example.ClipMaker');
        INSERT INTO ZDETECTEDFACE VALUES (1, 1, 5);
    """)
    let legInfo = try PhotosVideoInfo.read(database: legacy, ids: ["LEG-1", "LEG-2"])
    precondition(legInfo.hasAppColumns && legInfo.hasPeopleTable)
    precondition(legInfo.app(for: "LEG-1") == "Signal" && legInfo.app(for: "LEG-2") == "ClipMaker")
    precondition(legInfo.hasPerson(in: "LEG-1") && !legInfo.hasPerson(in: "LEG-2"))
}
