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
