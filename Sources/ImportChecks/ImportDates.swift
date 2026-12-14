import AlbumCore
import Foundation

func checkImportDates() throws {
    let zone = TimeZone(identifier: "America/Los_Angeles")!
    func info(_ extra: String, _ album: String = "Sample") throws -> AlbumInfo {
        let text = #"{"album":"\#(album)","contract":2,"members":[]\#(extra)}"#
        return try JSONDecoder().decode(AlbumInfo.self, from: Data(text.utf8))
    }
    let old = try info("")
    let full = try info(#","photos":9,"newest":"2024-03-30""#)
    let other = try info("", "Somewhere else")
    var history = History()
    precondition(full.sameDestination(as: old) && !full.sameDestination(as: other))
    for payload in ["", #","photos":0"#, #","photos":0,"newest":"2025-01-03""#,
                    #","photos":1,"newest":"2023-02-29""#, #","photos":1,"newest":"2022-5-3""#,
                    #","photos":4"#, #","newest":"2023-03-31""#] {
        let decoded = try info(payload)
        precondition(decoded.suggestedStart(history: history, zone: zone) == nil)
    }

    // Cross both a leap day and the change to daylight saving.
    let day = full.suggestedStart(history: history, zone: zone)!
    precondition(day == ISO8601DateFormatter().date(from: "2024-02-29T08:00:00Z"))
    var policy = Policy()
    policy.rules["a"] = .include
    var first = Shot(id: "first", cards: ["a"])
    first.revision = day
    first.date = day
    var earlier = first
    earlier.id = "before"
    earlier.date = day.addingTimeInterval(-1)
    var later = first
    later.id = "later"
    later.date = ISO8601DateFormatter().date(from: "2025-01-02T18:00:00Z")
    var unknown = first
    unknown.id = "unknown"
    unknown.date = nil
    let catalog = Catalog(people: [Person(id: "a", name: "A")], shots: [earlier, first, unknown, later])
    precondition(policy.plan(catalog).selectedByYear(zone: zone) == [0: 1, 2024: 2, 2025: 1])
    policy.startDate = day
    let scoped = policy.plan(catalog)
    precondition(scoped.ready == [first, later])
    precondition(scoped.selectedByYear(zone: zone) == [2024: 1, 2025: 1])
    earlier.cards = []
    unknown.cards = []
    first.cards = []
    policy.includePets = true
    precondition(!policy.needsPetCheck(earlier) && !policy.needsPetCheck(unknown) && policy.needsPetCheck(first))
    let pendingJSON = #"{"id":"pending","items":[],"received":[],"skipped":[],"unavailable":0}"#
    history.pending = try JSONDecoder().decode(PendingBatch.self, from: Data(pendingJSON.utf8))
    precondition(full.suggestedStart(history: history, zone: zone) == nil)
    history.pending = nil
    history.record(later, as: .confirmed)
    precondition(full.suggestedStart(history: history, zone: zone) == nil)
    print("Import dates passed for legacy and current replies, history, inclusive scope, pets and yearly counts")
}
