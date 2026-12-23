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
    policy.scanForPets = true
    precondition(!policy.needsPetCheck(earlier) && !policy.needsPetCheck(unknown) && policy.needsPetCheck(first))
    let pendingJSON = #"{"id":"pending","items":[],"received":[],"skipped":[],"unavailable":0}"#
    history.pending = try JSONDecoder().decode(PendingBatch.self, from: Data(pendingJSON.utf8))
    precondition(full.suggestedStart(history: history, zone: zone) == nil)
    history.pending = nil
    history.record(later, as: .confirmed)
    precondition(full.suggestedStart(history: history, zone: zone) == nil)
    print("Import dates passed for legacy and current replies, history, inclusive scope, pets and yearly counts")
}

/// New photos without a name must not look as if there were none.
func checkDatedLeftOut() {
    let day = Date(timeIntervalSince1970: 1_700_000_000), people = [
        Person(id: "a", name: "A"), Person(id: "b", name: "B"), Person(id: "dog", name: "Dog", pet: true), Person(id: "group", name: "Unnamed group", unnamed: true)]
    func shot(_ id: String, _ cards: Set<String>, after seconds: Double = 60, change: (inout Shot) -> Void = { _ in }) -> Shot {
        var shot = Shot(id: id, cards: cards)
        shot.date = day.addingTimeInterval(seconds)
        change(&shot)
        return shot
    }
    let shots = [shot("nobody", []), shot("group", ["group"]), shot("other", ["b"]), shot("sent", ["a"]), shot("old", [], after: -60),
                 shot("dog", ["dog"]) { $0.petCards = ["dog"] }, shot("screen", []) { $0.screenshot = true }, shot("hidden", []) { $0.hidden = true },
                 shot("undated", []) { $0.date = nil }]
    var policy = Policy()
    policy.rules["a"] = .include
    let library = Catalog(people: people, shots: shots)
    precondition(policy.plan(library).dated.count == 0, "Without chosen days there is nothing to compare")
    policy.startDate = day
    let plan = policy.plan(library)
    precondition(plan.ready.map(\.id) == ["sent"])
    precondition(plan.dated.withoutFaces == 1 && plan.dated.withoutNames == 2 && plan.dated.tooFew == 1)
    precondition(plan.dated.examples.map(\.id) == ["nobody", "group", "other", "dog"])
    policy.minimum = 2
    precondition(policy.plan(library).dated.tooFew == 2)
    policy.endDate = day.addingTimeInterval(-86_400 * 3)
    precondition(policy.plan(library).dated.count == 0)
    let many = Catalog(people: people, shots: (0..<30).map { shot("\($0)", []) })
    policy = Policy()
    policy.rules["a"] = .include
    policy.startDate = day
    precondition(policy.plan(many).dated.withoutFaces == 30 && policy.plan(many).dated.examples.count == 12)
}

/// The tick for photos without a name: only from Apple Photos, only from a first day on, and never instead of a rule.
func checkNameless() {
    let day = Date(timeIntervalSince1970: 1_700_000_000)
    let people = [Person(id: "a", name: "A"), Person(id: "b", name: "B"), Person(id: "dog", name: "Dog", pet: true),
                  Person(id: "group", name: "Unnamed group", unnamed: true), Person(id: "out", name: "Unnamed group", unnamed: true)]
    func shot(_ id: String, _ cards: Set<String>, nameless: Bool, after seconds: Double = 60, change: (inout Shot) -> Void = { _ in }) -> Shot {
        var shot = Shot(id: id, cards: cards)
        shot.date = day.addingTimeInterval(seconds)
        shot.revision = shot.date
        shot.nameless = nameless
        change(&shot)
        return shot
    }
    let shots = [shot("nobody", [], nameless: true), shot("group", ["group"], nameless: true), shot("friend", ["b"], nameless: false),
                 shot("family", ["a"], nameless: false), shot("old", [], nameless: true, after: -60), shot("out", ["out"], nameless: true),
                 shot("dog", ["dog"], nameless: false) { $0.petCards = ["dog"] }, shot("screen", [], nameless: true) { $0.screenshot = true },
                 shot("hidden", [], nameless: true) { $0.hidden = true }, shot("undated", [], nameless: true) { $0.date = nil }]
    let library = Catalog(people: people, shots: shots)
    var policy = Policy()
    policy.rules = ["a": .include, "out": .exclude]
    policy.startDate = day
    func ready() -> [String] { policy.plan(library).ready.map(\.id) }
    precondition(ready() == ["family"] && policy.plan(library).nameless.count == 2, "Off until the person asks for it")
    policy.includeUnlabelled = true
    precondition(ready() == ["nobody", "group", "family"])
    let plan = policy.plan(library)
    precondition(plan.nameless.count == 2 && plan.nameless.examples.map(\.id) == ["nobody", "group"])
    precondition(plan.dated.withoutFaces == 0 && plan.dated.tooFew == 1 && plan[.blocked] == 1)
    precondition(plan.ready.map(policy.recognizeOnAlbum) == [true, true, false])
    // Somebody chose this group and linked it: it goes with its member and not as unknown.
    policy.rules["group"] = .include
    precondition(!policy.recognizeOnAlbum(shots[1]) && ready().contains("group"))
    policy.rules["group"] = nil
    policy.minimum = 2
    precondition(ready().isEmpty, "The album has to promise the minimum")
    policy.albumEnforcesMinimum = true
    precondition(ready() == ["nobody", "group"])
    policy.minimum = 1
    policy.startDate = nil
    precondition(ready() == ["family"], "Never the whole library")
    policy.endDate = day.addingTimeInterval(86_400)
    precondition(!ready().contains("nobody"))
    // Names that came later are another question.
    var history = History()
    history.record(shots[3], as: .confirmed)
    policy.endDate = nil
    policy.startDate = day.addingTimeInterval(86_400)
    precondition(history.latePhotos(in: shots.filter { $0.id != "family" }, before: policy.startDate!, policy: policy, now: day.addingTimeInterval(172_800)) == nil)
}
