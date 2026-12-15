import AlbumCore
import Foundation

func checkTakeout(_ root: URL) throws {
    let source = root.appendingPathComponent("Fixtures/Takeout.json")
    let fixture = try JSONSerialization.jsonObject(with: Data(contentsOf: source)) as! Dict
    let zone = TimeZone(identifier: fixture["zone"] as! String)!
    let photos = fixture["photos"] as! [Dict]
    let paths = photos.map { $0["path"] as! String }
    var entries: [Takeout.Sidecar] = []
    for row in fixture["sidecars"] as! [Dict] {
        let data = try (row["raw"] as? String).map { Data($0.utf8) }
            ?? JSONSerialization.data(withJSONObject: row["json"]!)
        entries.append(.init(path: row["path"] as! String, bytes: data))
    }
    let index = Takeout(paths: paths, sidecars: entries)
    var counts = ["photos": photos.count, "uniqueBytes": Set(photos.map { $0["bytesKey"] as! String }).count]
    for (n, row) in photos.enumerated() {
        let expected = row["expected"] as! Dict
        let actual = index.match(paths[n])
        precondition(actual.match == expected["match"] as? String, "Takeout match at row \(n)")
        precondition(actual.people == expected["people"] as! [String])
        precondition(actual.trashed == expected["trashed"] as? Bool)
        precondition(actual.archived == expected["archived"] as? Bool)
        precondition(actual.favorite == expected["favorite"] as? Bool)
        precondition(actual.day(in: zone) == expected["day"] as? String)
        counts[actual.match, default: 0] += 1
    }
    precondition(counts == fixture["counts"] as! [String:Int])
    let bad = Takeout.Sidecar(path: "a.jpg.json", bytes: Data(repeating: 0, count: 2_097_153))
    precondition(Takeout(paths:["a.jpg"], sidecars:[bad]).match("a.jpg").match == "invalid")
    let duplicate = Takeout(paths: paths, sidecars: entries + [entries[0]])
    precondition(duplicate.match(paths[0]).match == "ambiguous")
    print("Takeout shared fixture, optional flags, local date and ambiguity checks passed")
}

func checkTakeoutFolder() async throws {
    let fm = FileManager.default
    let root = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try fm.createDirectory(at: root, withIntermediateDirectories: false)
    defer { try? fm.removeItem(at: root) }
    let dir = root.appendingPathComponent("Export")
    try fm.createDirectory(at: dir, withIntermediateDirectories: false)
    let store = try HistoryFile(package: dir, root: root, takeout: true)
    let history = try store.load()
    try store.save(history)
    let reopened = try store.load()
    let apple = try HistoryFile(package: dir, root: root).load()
    precondition(reopened.source == "google-takeout" && apple.source == "apple-photos")
    let blob = Data([1, 2, 3])
    for name in ["First.jpg", "Second.jpg"] { try blob.write(to: dir.appendingPathComponent(name)) }
    let side = dir.appendingPathComponent("First.jpg.json")
    try Data(#"{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1704151800"}}"#.utf8).write(to: side)
    try Data(#"{"people":[{"name":"Fern"}]}"#.utf8).write(to: dir.appendingPathComponent("Second.jpg.json"))
    let source = try TakeoutLibrary.read(.folder(dir), history: reopened, zone: .init(identifier:"Europe/Helsinki")!)
    let catalog = source.catalog
    precondition(catalog.people.map(\.name) == ["Fern","Sky"] && catalog.shots.count == 1)
    let shot = catalog.shots[0]
    let days = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: shot.date!)
    precondition(days.year == 2024 && days.month == 1 && days.day == 2 && days.hour == 1 && days.minute == 30)
    precondition(shot.captureTimestamp == "2024-01-02T01:30:00+02:00", "Wrong capture offset")
    let local = try CurrentFile(bytes:blob, type:"public.jpeg").write(to:root, number:102, shot:shot, people:[])
    precondition(local.date == Date(timeIntervalSince1970:1704151800), "Local manifest discarded the trip offset")
    let gap = root.appendingPathComponent("Gap")
    try fm.createDirectory(at: gap, withIntermediateDirectories: false)
    try blob.write(to: gap.appendingPathComponent("Morning.jpg"))
    try Data(#"{"photoTakenTime":{"timestamp":"1711848600"}}"#.utf8)
        .write(to: gap.appendingPathComponent("Morning.jpg.json"))
    let almost = try TakeoutLibrary.read(.folder(gap), history: reopened, zone: TimeZone(secondsFromGMT: 0)!)
    let morning = almost.catalog.shots[0]
    precondition(morning.date != nil, "A gap on the Mac clock swallowed a valid UTC capture")
    let day = Calendar.current.dateComponents([.year, .month, .day], from: morning.date!)
    precondition(day.year == 2024 && day.month == 3 && day.day == 31)
    precondition(morning.captureTimestamp == "2024-03-31T01:30:00Z")
    let copy = try CurrentFile(bytes:blob, type:"public.jpeg").write(to:root, number:101, shot:morning, people:[])
    precondition(copy.date == Date(timeIntervalSince1970:1711848600), "Local manifest changed the Takeout instant")
    var policy = Policy()
    policy.indexAvailable = true
    policy.rules[catalog.people[0].id] = .withOthers
    policy.rules[catalog.people[1].id] = .exclude
    precondition(policy.evaluate(shot) == .blocked)
    policy.rules[catalog.people[1].id] = .include
    precondition(policy.evaluate(shot) == .ready)
    var approved = reopened
    approved.connect("https://album.invalid")
    policy.aliases = [catalog.people[0].id:"fern", catalog.people[1].id:"sky"]
    approved.policy = policy
    let probe = try AlbumClient(approved.address) { request in
        precondition(request.url?.path == "/api/import/known")
        let body = try JSONSerialization.jsonObject(with: request.httpBody!) as! Dict
        precondition(body["source"] as? String == "google-takeout")
        let photos = body["photos"] as! [[String: String]]
        precondition(photos.count == 1 && photos[0]["id"] == shot.id)
        return (try JSONEncoder().encode(["known":[shot.id]]), 200)
    }
    let comparison = try await LibraryComparison.check([shot], history: approved, client: probe)
    precondition(comparison.count(at: approved.address) == 1)
    precondition(!shot.id.contains("First") && !shot.id.contains("Sky"))
    let reloaded = try TakeoutLibrary.read(.folder(dir), history: reopened, zone: .init(identifier:"Europe/Helsinki")!)
    precondition(reloaded.catalog.shots == catalog.shots)
    try Data(#"{"trashed":true}"#.utf8).write(to: side)
    let edited = try TakeoutLibrary.read(.folder(dir), history: reopened)
    precondition(edited.catalog.shots[0].hidden)
    precondition(edited.totals.trashed == 1 && edited.totals.archived == 0)
    try Data(#"{"archived":true,"people":[{"name":"Sky"}]}"#.utf8).write(to: side)
    try Data([99, 14]).write(to: dir.appendingPathComponent("Unknown.jpg"))
    try Data("bad".utf8).write(to: dir.appendingPathComponent("Unknown.jpg.json"))
    let mixed = try TakeoutLibrary.read(.folder(dir), history: reopened)
    precondition(mixed.totals.trashed == 0 && mixed.totals.archived == 1)
    precondition(mixed.totals.unlabelled == 1 && mixed.totals.unreadable == 1)
    precondition(mixed.catalog.shots.first { $0.id != shot.id }?.cards.isEmpty == true)
    for name in ["First.jpg", "Second.jpg"] { try Data([4]).write(to: dir.appendingPathComponent(name)) }
    do {
        _ = try source.image(shot)
        preconditionFailure("Replaced file was accepted")
    } catch ImportProblem.changed {}
    print("Takeout folder, isolated history, veto across copies and changed-file checks passed")
}
