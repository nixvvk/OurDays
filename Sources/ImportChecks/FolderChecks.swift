import Foundation
import AlbumCore

private actor FolderAlbum {
    private let two: Bool
    private let source: String
    init(two: Bool = false, source: String = "photo-folder") { self.two = two; self.source = source }
    private var id = ""
    private var finished = false
    private var count = 0

    func exchange(_ request: URLRequest) throws -> (Data,Int) {
        let path = request.url!.path
        if path == "/api/import/info" {
            if two {
                return (Data(#"{"contract":2,"members":[],"album":"Example","unlabelledImport":true,"minimumMembers":true}"#.utf8),200)
            }
            return (Data(#"{"contract":2,"members":[],"album":"Example","unlabelledImport":true,"faceReader":false}"#.utf8),200)
        }
        if path == "/api/uploads/status" {
            return (Data(#"{"enabled":true,"indexReady":true,"keepsOriginals":true,"maxFileBytes":40000000,"maxBatch":100,"formats":["jpeg"],"error":""}"#.utf8),200)
        }
        if path.hasSuffix("/files") {
            count += 1
            id = request.value(forHTTPHeaderField:"X-Upload-Id")!
            precondition(!id.contains("example"))
            return (Data("{}".utf8),202)
        }
        var result: Dict = [:]
        let bytes = request.httpBody ?? Data()
        let body = bytes.isEmpty ? [:] : try JSONSerialization.jsonObject(with:bytes) as! Dict
        switch path {
        case "/api/import/known":
            precondition(body["source"] as? String == source)
            result = ["known":finished ? [id] : []]
        case "/api/import/batches":
            if two { precondition(body["minimumMembers"] as? Int == 2) }
            else { precondition(body["minimumMembers"] == nil) }
            precondition(body["source"] as? String == source)
            return (Data(#"{"id":"0123456789abcdef0123456789abcdef"}"#.utf8),201)
        case let path where path.hasSuffix("/finish"):
            let rows = body["photos"] as! [Dict]
            precondition(rows.count == 1 && rows[0]["id"] as? String == id)
            precondition((rows[0]["members"] as? [String]) == [] && rows[0]["pet"] as? Bool == false)
            precondition(rows[0]["recognize"] as? Bool == true)
            finished = true
            result = ["added":0,"waiting":1,"alreadyInAlbum":0,"failed":0]
        default:
            precondition(request.httpMethod == "GET" && !id.isEmpty)
            result = ["files":[["id":id,"status":finished ? "similar" : "ready"]]]
        }
        return try (JSONSerialization.data(withJSONObject:result),200)
    }

    func verify() { precondition(count == 1 && finished) }
}

/// A photo from Apple Photos without a name asks the album to look for the family, and an album without that gets nothing.
private func checkNamelessSend(_ bytes: Data, in base: URL) async throws {
    let package = base.appendingPathComponent("Example.photoslibrary"), dst = "https://example.invalid"
    try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
    let file = try HistoryFile(package: package, root: base)
    var history = try file.load()
    var shot = Shot(id: "new-photo/L0/001", cards: [])
    shot.date = Date(timeIntervalSince1970: 1_700_000_000)
    shot.revision = shot.date
    shot.nameless = true
    history.policy.startDate = shot.date
    history.policy.includeUnlabelled = true
    let old = Data(#"{"contract":2,"members":[],"album":"Example"}"#.utf8)
    let previous = try JSONDecoder().decode(AlbumInfo.self, from: old)
    try history.connect(dst, album: previous)
    try file.save(history)
    let shots = history.policy.plan(Catalog(people: [], shots: [shot])).ready
    precondition(shots.count == 1)
    var refused = Transfer(client: try AlbumClient(dst) { _ in (old, 200) }, store: file, history: history, read: { _ in preconditionFailure() }, update: { _ in })
    do {
        _ = try await refused.run(shots, expected: previous)
        preconditionFailure("An older album must not receive it")
    } catch TransferError.recognitionUnavailable {}
    let album = FolderAlbum(source: "apple-photos")
    let client = try AlbumClient(dst) { try await album.exchange($0) }
    var sender = Transfer(client: client, store: file, history: history, read: { _ in try CurrentFile(bytes: bytes, type: "public.jpeg") }, update: { _ in })
    let report = try await sender.run(shots, expected: try await client.info())
    precondition(report.waiting == 1 && report.added == 0)
    await album.verify()
}

func checkFolders(_ bytes: Data) async throws {
    let fm = FileManager.default
    let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let root = base.appendingPathComponent("Pictures")
    let nested = root.appendingPathComponent("Subfolder")
    try fm.createDirectory(at:nested,withIntermediateDirectories:true)
    defer { try? fm.removeItem(at:base) }
    try bytes.write(to:root.appendingPathComponent("example.jpg"))
    try bytes.write(to:nested.appendingPathComponent("duplicate.jpg"))
    try Data("broken".utf8).write(to:nested.appendingPathComponent("bad.jpeg"))
    try (bytes + Data([1])).write(to:root.appendingPathComponent(".hidden.jpg"))
    try (bytes + Data([2])).write(to:base.appendingPathComponent("outside.jpg"))
    try fm.createSymbolicLink(at:root.appendingPathComponent("linked.jpg"),withDestinationURL:base.appendingPathComponent("outside.jpg"))
    try await checkNamelessSend(bytes, in: base)
    let file = try HistoryFile(package:root,root:base,photoFolder:true)
    var history = try file.load()
    let google = try HistoryFile(package:root,root:base,takeout:true).load()
    precondition(history.source == "photo-folder" && history.library != google.library)
    try history.selectTakeoutZone(.current)
    let source = try TakeoutLibrary.read(.photos(root),history:history)
    precondition(source.copies == 1 && source.totals.skippedFiles == 1 && source.catalog.shots.count == 1)
    precondition(history.policy.plan(source.catalog).ready.isEmpty)
    history.policy.includeUnlabelled = true
    let plan = history.policy.plan(source.catalog)
    precondition(plan.ready.count == 1 && plan.pets == 0)
    precondition(history.policy.evaluate(Shot(id:"ordinary",cards:[])) == .noMatch)
    let dst = "https://example.invalid"
    let old = Data(#"{"contract":2,"members":[],"album":"Example"}"#.utf8)
    let previous = try JSONDecoder().decode(AlbumInfo.self,from:old)
    try history.connect(dst,album:previous)
    try file.save(history)
    let oldClient = try AlbumClient(dst) { request in
        precondition(request.url!.path == "/api/import/info")
        return (old,200)
    }
    var blocked = Transfer(client:oldClient,store:file,history:history,read:{ _ in preconditionFailure() },update:{ _ in })
    do {
        _ = try await blocked.run(plan.ready,expected:previous)
        preconditionFailure()
    } catch TransferError.recognitionUnavailable {}
    let album = FolderAlbum()
    let client = try AlbumClient(dst) { try await album.exchange($0) }
    let peer = try await client.info()
    let modern = FolderAlbum(two: true)
    let capable = try AlbumClient(dst) { try await modern.exchange($0) }
    let advertised = try await capable.info()
    var strict = history
    strict.policy.minimum = 2
    precondition(strict.policy.plan(source.catalog).ready.isEmpty)
    strict.policy.albumEnforcesMinimum = true
    let selected = strict.policy.plan(source.catalog).ready
    precondition(selected.count == 1)
    try file.save(strict)
    // Losing the announcement after preview must stop before any file read.
    var stale = Transfer(client:client,store:file,history:strict,read:{ _ in preconditionFailure() },update:{ _ in })
    do {
        _ = try await stale.run(selected,expected:advertised)
        preconditionFailure()
    } catch TransferError.recognitionUnavailable {}
    var interrupted = Transfer(client:capable,store:file,history:strict,read:{ _ in throw CancellationError() },update:{ _ in })
    do {
        _ = try await interrupted.run(selected,expected:advertised)
        preconditionFailure()
    } catch is CancellationError {}
    let saved = try file.load()
    precondition(saved.pending != nil)
    var relaxed = saved
    relaxed.policy.minimum = 1
    var changed = Transfer(client:capable,store:file,history:relaxed,read:{ _ in preconditionFailure() },update:{ _ in })
    do {
        _ = try await changed.run(selected,expected:advertised)
        preconditionFailure()
    } catch TransferError.changed {}
    var resumed = Transfer(client:capable,store:file,history:saved,read:{ try source.image($0) },update:{ _ in })
    _ = try await resumed.run(selected,expected:advertised)
    await modern.verify()
    try file.save(history)
    for _ in 0..<2 {
        let current = try file.load()
        var sender = Transfer(client:client,store:file,history:current,read:{ try source.image($0) },update:{ _ in })
        let report = try await sender.run(plan.ready,expected:peer)
        precondition(report.waiting + report.already == 1 && report.added == 0)
    }
    await album.verify()
    try (bytes + Data([3])).write(to:root.appendingPathComponent("other.jpg"))
    do { _ = try source.checkedCatalog(history:history); preconditionFailure() } catch ImportProblem.changed {}
    let export = base.appendingPathComponent("Google Photos")
    try fm.createDirectory(at:export,withIntermediateDirectories:false)
    for (i,json) in [#"{"title":"0.jpg"}"#,#"{"trashed":true}"#,#"{"archived":true}"#,"damaged",#"{"people":[{"name":"Sky"}]}"#].enumerated() {
        try (bytes + Data([UInt8(i)])).write(to:export.appendingPathComponent("\(i).jpg"))
        try Data(json.utf8).write(to:export.appendingPathComponent("\(i).jpg.json"))
    }
    let takeout = try TakeoutLibrary.read(.folder(export),history:google)
    var policy = google.policy
    precondition(policy.plan(takeout.catalog).ready.isEmpty)
    policy.includeUnlabelled = true
    policy.rules[takeout.catalog.people[0].id] = .exclude
    let result = policy.plan(takeout.catalog)
    precondition(result.ready.count == 1 && result[.blocked] == 1 && result[.hidden] == 1)

    let largeRoot = base.appendingPathComponent("LargePictures")
    try fm.createDirectory(at: largeRoot, withIntermediateDirectories: false)
    let largeValid = syntheticNoisyJPEG(width: 960, height: 720, seed: 303, exifDate: "2025:04:19 16:40:05")
    precondition(largeValid.count > 550_000)
    try largeValid.write(to: largeRoot.appendingPathComponent("hill.jpg"))
    try Data(repeating: 0x5A, count: 600_000).write(to: largeRoot.appendingPathComponent("not-an-image.jpg"))
    let largeHistory = try HistoryFile(package: largeRoot, root: base, photoFolder: true).load()
    let largeFolder = try TakeoutLibrary.read(.photos(largeRoot), history: largeHistory)
    precondition(largeFolder.catalog.shots.count == 1 && largeFolder.totals.skippedFiles == 1)
    let hillParts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second],
                                                    from: largeFolder.catalog.shots[0].date!)
    precondition(hillParts.year == 2025 && hillParts.month == 4 && hillParts.day == 19 && hillParts.hour == 16 && hillParts.minute == 40 && hillParts.second == 5)
    print("Local photos and unlabelled Takeout, verified source scope, held receipt, repeat and old-server refusal passed")
}
