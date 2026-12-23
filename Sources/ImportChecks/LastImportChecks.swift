import AlbumCore
import Foundation

private struct Table: Decodable {
    struct Days: Decodable { let photos, videos: String? }
    struct Run: Decodable {
        let read: String
        let newest, start, end: String?
        let export, finished, videosDone: Bool?
        let media: MediaChoice
        let leftOut: [String]?
    }
    struct After: Decodable { let id: String; let before: Days; let `import`: Run; let after: Days }
    struct Proposal: Decodable { let id: String; let days: Days; let media: MediaChoice; let today: String; let start: String? }
    struct Older: Decodable { let id: String; let known: [String]; let end: String?; let failed, unfinished: Bool?; let today: String; let day: String? }
    struct People: Decodable { let id: String; let then: [String: String]?; let now: [String: String]; let older: Bool }
    struct Part<Case: Decodable>: Decodable { let cases: [Case] }
    let after: Part<After>, proposal: Part<Proposal>, olderHistory: Part<Older>, people: Part<People>
}

private func rules(_ names: [String: String]) -> [String: Rule] {
    let known: [String: Rule] = ["include": .include, "withOthers": .withOthers, "neutral": .neutral, "exclude": .exclude]
    return names.mapValues { known[$0]! }
}

/// The table that the Windows app checks too, and then the same with real history files.
func checkLastImport() throws {
    let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../Fixtures/LastImport.json")
    let table = try JSONDecoder().decode(Table.self, from: Data(contentsOf: file))
    for item in table.after.cases {
        let run = item.import
        var days = ImportDays(photos: item.before.photos, videos: item.before.videos)
        if run.finished != false {
            days.finish(ImportRun(read: run.read, newest: run.newest, export: run.export == true, start: run.start, end: run.end, media: run.media,
                                  videosDone: run.videosDone != false),
                        photosLeftOut: run.leftOut?.contains("photos") == true, videosLeftOut: run.leftOut?.contains("videos") == true)
        }
        precondition(days.photos == item.after.photos && days.videos == item.after.videos, item.id)
    }
    for item in table.proposal.cases {
        precondition(ImportDays(photos: item.days.photos, videos: item.days.videos).start(for: item.media, today: item.today) == item.start, item.id)
    }
    for item in table.olderHistory.cases {
        precondition(ImportDays.older(known: item.known, failed: item.failed == true, unfinished: item.unfinished == true,
                                      end: item.end, today: item.today) == item.day, item.id)
    }
    for item in table.people.cases {
        precondition(ImportDays(rules: item.then.map(rules)).allowsMore(rules(item.now)) == item.older, item.id)
    }

    let base = FileManager.default.temporaryDirectory.appendingPathComponent("last-import-" + UUID().uuidString)
    let library = base.appendingPathComponent("Example.photoslibrary")
    try FileManager.default.createDirectory(at: library, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: base) }
    func album(_ id: String, _ generation: Int = 1) throws -> AlbumInfo {
        try JSONDecoder().decode(AlbumInfo.self, from: Data(#"{"album":"Sample","albumId":"\#(id)","generation":\#(generation),"contract":2,"members":[]}"#.utf8))
    }
    let store = try HistoryFile(package: library, root: base)
    let zone = TimeZone.current, now = LocalDay.date("2026-12-23", zone: zone)!.addingTimeInterval(3600)
    func day(_ history: History, _ media: MediaChoice) -> String? {
        history.nextStart(for: media, now: now, zone: zone).map { LocalDay.text($0, zone: zone) }
    }
    func run(_ read: String, _ media: MediaChoice, leftOut: Bool = false) -> ImportRun { ImportRun(read: read, media: media, videosLeftOut: leftOut) }
    let place = "http://127.0.0.1:8765/"
    var history = try store.load()
    history.connect(place)
    try history.connect(place, album: album("one"))

    // An older history: its receipts say how far it came, until the first import that keeps the day.
    var shot = Shot(id: "photo", cards: [])
    shot.revision = LocalDay.date("2026-11-20", zone: zone)!.addingTimeInterval(7200)
    history.record(shot, as: .confirmed)
    try store.save(history)
    precondition(day(history, .photos) == "2026-11-20" && day(history, .both) == nil)

    // A stopped import with videos leaves receipts behind. They must not look like a finished one.
    history = try store.begin(run("2026-12-01", .both), expected: history)
    let sent = LocalDay.date("2026-11-30", zone: zone)!.timeIntervalSinceReferenceDate
    history.videoResults = ["clip": try JSONDecoder().decode(History.Receipt.self, from: Data(#"{"revision":\#(sent),"result":"confirmed"}"#.utf8))]
    try store.save(history)
    history = try store.load()
    precondition(day(history, .photos) == "2026-11-20" && day(history, .videos) == nil)

    // Finished: photos all right, one video failed. Then once more without a fault.
    history = try store.begin(run("2026-12-02", .both), expected: history)
    var result = TransferProgress()
    try store.photosDone(result)
    result.failed = 1
    try store.finish(result)
    history = try store.load()
    precondition(day(history, .photos) == "2026-12-02" && day(history, .videos) == nil && history.importRun == nil)
    history = try store.begin(run("2026-12-03", .both), expected: history)
    result = TransferProgress()
    result.unavailable = 1
    try store.photosDone(result)
    try store.finish(result)
    history = try store.load()
    precondition(day(history, .photos) == "2026-12-02" && day(history, .videos) == "2026-12-03" && day(history, .both) == "2026-12-02")
    history = try store.begin(run("2026-12-05", .videos, leftOut: true), expected: history)
    try store.finish(TransferProgress())
    history = try store.load()
    precondition(day(history, .videos) == "2026-12-03", "a video in iCloud that could not be sent")

    // An import that goes on after a break keeps the day on which it began. Setting it aside keeps the old day.
    history = try store.begin(run("2026-12-06", .photos), expected: history)
    history.pending = try JSONDecoder().decode(PendingBatch.self, from: Data(#"{"id":"b","items":[],"received":[],"skipped":[],"unavailable":0}"#.utf8))
    try store.save(history)
    precondition(day(history, .photos) == nil, "nothing is proposed while an import is unfinished")
    history = try store.begin(run("2026-12-20", .photos), expected: history)
    precondition(history.importRun?.reach == "2026-12-06")
    try store.finish(TransferProgress())
    let going = try store.load()
    precondition(going.importRun != nil, "an unfinished import has no end yet")
    let aside = try store.setAside(history)
    precondition(aside.importRun == nil && day(aside, .photos) == "2026-12-02")
    history = aside

    try checkLatePhotos(zone: zone, now: now)

    // Every album has days of its own, and a restored album has none.
    let first = history
    try history.connect(place, album: album("two"))
    precondition(day(history, .photos) == nil)
    try history.connect(place, album: album("one"))
    precondition(history.imported == first.imported && day(history, .photos) == "2026-12-02")
    try history.connect(place, album: album("one", 2))
    precondition(day(history, .photos) == nil && day(history, .videos) == nil)
    print("Last import passed: \(table.after.cases.count + table.proposal.cases.count + table.olderHistory.cases.count + table.people.cases.count) shared cases, stopped, resumed and set aside imports, two albums and a restore")
}

/// Photos that got a name after the last import are counted. What the person left out, or the album has, is not.
private func checkLatePhotos(zone: TimeZone, now: Date) throws {
    func day(_ text: String) -> Date { LocalDay.date(text, zone: zone)! }
    func shot(_ id: String, _ text: String?, _ cards: Set<String> = ["a"]) -> Shot {
        var shot = Shot(id: id, cards: cards)
        shot.date = text.map { day($0).addingTimeInterval(3600) }
        shot.revision = day("2026-12-20")
        return shot
    }
    let base = FileManager.default.temporaryDirectory.appendingPathComponent("late-" + UUID().uuidString)
    try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: base) }
    let store = try HistoryFile(package: base, root: base)
    func imported(start: String?, read: String, _ result: TransferProgress = TransferProgress()) throws -> History {
        try store.save(store.load())
        _ = try store.begin(ImportRun(read: read, start: start, media: .photos), expected: store.load())
        try store.finish(result)
        return try store.load()
    }
    var policy = Policy()
    policy.rules = ["a": .include, "x": .exclude]
    let last = day("2026-12-15")
    var hidden = shot("hidden", "2026-12-10")
    hidden.hidden = true
    let shots = [shot("late", "2026-12-14"), shot("first", "2026-11-15"), shot("sent", "2026-12-10"), shot("too-old", "2026-11-14"),
                 shot("the-day", "2026-12-15"), shot("kept-out", "2026-12-10", ["a", "x"]), shot("nobody", "2026-12-10", []), shot("undated", nil), hidden]
    var history = try imported(start: nil, read: "2026-12-15")
    history.record(shot("sent", "2026-12-10"), as: .confirmed)
    try store.save(history)
    let historyLate = history.latePhotos(in: shots, before: last, policy: policy, now: now, zone: zone)
    precondition(historyLate?.count == 2 && historyLate?.start == day("2026-11-15"))
    precondition(history.latePhotos(in: [shots[2], shots[5]], before: last, policy: policy, now: now, zone: zone) == nil)

    // The person began at 1 December on purpose. Photos from before that day were left out by hand.
    let chosen = try HistoryFile(package: base, root: base.appendingPathComponent("chosen"))
    for (start, read) in [("2026-12-01", "2026-12-10"), ("2026-12-10", "2026-12-15")] {
        try chosen.save(chosen.load())
        _ = try chosen.begin(ImportRun(read: read, start: start, media: .photos), expected: chosen.load())
        try chosen.finish(TransferProgress())
    }
    let since = try chosen.load()
    let sinceLate = since.latePhotos(in: shots, before: last, policy: policy, now: now, zone: zone)
    precondition(sinceLate?.count == 2 && sinceLate?.start == day("2026-12-01"))
    precondition(since.latePhotos(in: [shots[1]], before: last, policy: policy, now: now, zone: zone) == nil)

    // Going back for them keeps the person's own range, and the day goes on from where it was.
    var wide = policy
    wide.propose(last)
    wide.beginEarlier(day("2026-11-15"))
    precondition(wide.startDate == day("2026-11-15") && wide.endDate == nil)
    wide.propose(nil)
    precondition(wide.startDate == nil)

    // 20,000 photos with as many receipts: the page asks again after every tick.
    let many = (0..<20_000).map { index in shot("many-\(index)", index % 10 == 0 ? "2026-12-0\(1 + index % 9)" : "2020-01-0\(1 + index % 9)") }
    for item in many where item.id.hasSuffix("1") || item.id.hasSuffix("5") { history.record(item, as: .confirmed) }
    let clock = ContinuousClock()
    var found: LatePhotos?
    let time = clock.measure { found = history.latePhotos(in: many, before: last, policy: policy, now: now, zone: zone) }
    precondition(found?.count == 2_000 && time < .milliseconds(500), "\(time)")
    print("Photos named later: counted within the 30 days, \(many.count) photos in \(time)")
}

/// The page asks for the day at every change, so a large history from an older app must not make it wait.
func checkLastImportOfLargeHistory() {
    let zone = TimeZone(identifier: "America/Los_Angeles")!, now = ISO8601DateFormatter().date(from: "2025-12-21T20:00:00Z")!
    var history = History()
    func record(_ id: String, _ date: String) {
        var shot = Shot(id: id, cards: [])
        shot.revision = ISO8601DateFormatter().date(from: date)
        history.record(shot, as: .confirmed)
    }
    precondition(history.importedDays(now: now, zone: zone).photos == nil)
    record("epoch", "1970-01-01T12:00:00Z")
    precondition(history.importedDays(now: now, zone: zone).photos == nil, "No real day")
    record("evening", "2025-12-16T07:30:00Z")
    precondition(history.importedDays(now: now, zone: zone).photos == "2025-12-15", "The day of this Mac, not of UTC")
    record("wrong-clock", "2031-01-01T12:00:00Z")
    record("tomorrow", "2025-12-22T08:00:00Z")
    precondition(history.importedDays(now: now, zone: zone).photos == "2025-12-15")
    record("today", "2025-12-22T07:59:59Z")
    precondition(history.importedDays(now: now, zone: zone).photos == "2025-12-21")
    for i in 0..<30_000 {
        var shot = Shot(id: "many-\(i)", cards: [])
        shot.revision = now.addingTimeInterval(Double(-i) * 1800)
        history.record(shot, as: .confirmed)
    }
    let start = ContinuousClock.now
    precondition(history.importedDays(now: now, zone: zone).photos == "2025-12-21")
    precondition(start.duration(to: .now) < .milliseconds(500), "A text for each receipt takes seconds")
}
