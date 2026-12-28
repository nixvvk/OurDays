import AlbumCore
import Foundation
import ImageIO
import SQLite3
import UniformTypeIdentifiers

// Executable checks also run with just Apple's Command Line Tools.
typealias Dict = [String: Any]
let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .deletingLastPathComponent().deletingLastPathComponent()
var availability = LibraryCheck()
precondition(availability.notOnMac == -1)
availability.startAvailability()
availability.record(.local)
availability.record(.unknown)
availability.record(.requiresNetwork)
precondition(availability.checkedStills == 3 && availability.notOnMac == 1 && availability.availabilityUnknown == 1)
try checkTogether(root)
try checkTakeout(root)
try await checkTakeoutFolder()
try checkExportBoundaries()
try checkTakeoutZip()
let file = root.appendingPathComponent("Fixtures/Import-Cases.json")
let tests = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! Dict
let cases = tests["cases"] as! [Dict]
for test in cases {
    let a = (tests["assetDefaults"] as! Dict).merging(test["asset"] as! Dict) { _, v in v }
    let s = (tests["settingsDefaults"] as! Dict).merging(test["settings"] as! Dict) { _, v in v }
    var policy = Policy()
    policy.aliases = s["includedCardsToFamilyIds"] as! [String: String]
    for k in policy.aliases.keys { policy.rules[k] = .include }
    for k in s["blockedCards"] as! [String] { policy.rules[k] = .exclude }
    policy.minimum = s["minimum"] as! Int
    policy.indexAvailable = (s["indexAvailable"] as! Bool) && (s["blockedMappingValid"] as! Bool)
    var shot = Shot(id: test["id"] as! String, cards: Set(a["cards"] as! [String]))
    shot.unnamed = (a["unidentifiedFaces"] as! Int) > 0
    shot.hidden = a["hidden"] as! Bool
    shot.screenshot = a["screenshot"] as! Bool
    shot.skippedAlbum = (s["skipPrivateAlbum"] as! Bool) && (a["privateAlbum"] as! Bool)
    shot.rejected = a["previouslyRejected"] as! Bool
    shot.needsReview = a["possibleSensitive"] as! Bool
    shot.known = a["knownRevision"] as! Bool
    precondition(policy.evaluate(shot).rawValue == (test["expected"] as! String), shot.id)
}
print("\(cases.count) import rules passed")

// The denominator is all visible stills, including those Photos is still indexing.
func checkCoverage(_ matched: Int, _ missing: Int, accepted: Bool) throws {
    let shots = (0..<matched).map { Shot(id: "indexed-\($0)", cards: ["family"]) }
    do {
        let catalog = try Catalog(people: [], indexedShots: shots, unmatched: missing)
        precondition(accepted && catalog.pendingIndexCount == missing)
        precondition(catalog.shots.count == matched && catalog.counts["family"] == matched)
        precondition(History().applying(to: catalog).pendingIndexCount == missing)
    } catch ImportProblem.mismatch { precondition(!accepted) }
}
try checkCoverage(0, 0, accepted: false)
try checkCoverage(0, 1, accepted: false)
try checkCoverage(1, 0, accepted: true)
try checkCoverage(98, 1, accepted: false)
try checkCoverage(99, 1, accepted: true)
try checkCoverage(198, 2, accepted: true)
try checkCoverage(197, 2, accepted: false)
try checkCoverage(1200, 12, accepted: true)

let demo = Catalog.example()
let refreshed = Catalog.example(refreshed: true)
var policy = Policy()
precondition(policy.plan(demo).ready.isEmpty)
policy.rules[demo.people[0].id] = .include
let first = policy.plan(demo)
precondition(first.unnamed > 0 && first.counts.values.reduce(0, +) == demo.shots.count)
policy.rules[refreshed.people[7].id] = .exclude
precondition(policy.plan(demo).paused)
let second = policy.plan(refreshed)
precondition(!second.paused && second.ready.count < first.ready.count)
precondition(second.ready.allSatisfy { $0.cards.isDisjoint(with: policy.blocked) })
print("Demo, refresh and missing exclusion passed")

let work = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
try FileManager.default.createDirectory(at: work, withIntermediateDirectories: false)
defer { try? FileManager.default.removeItem(at: work) }

func fixture(_ suffix: String) throws {
    let url = work.appendingPathComponent("test-\(suffix).sqlite")
    var db: OpaquePointer?
    precondition(sqlite3_open(url.path, &db) == SQLITE_OK)
    let query = """
    CREATE TABLE ZASSET(Z_PK INTEGER PRIMARY KEY,ZUUID);
    CREATE TABLE ZDETECTEDFACE(ZASSET\(suffix), ZPERSON\(suffix));
    CREATE TABLE ZPERSON(Z_PK INTEGER PRIMARY KEY,ZPERSONUUID,ZFULLNAME,ZDISPLAYNAME);
    INSERT INTO ZASSET VALUES(1,'abc');
    INSERT INTO ZPERSON VALUES(1,'AA','Alex','Alex'), (2,'BB',NULL,'Alex'), (3,'orphan',NULL,'Ren'), (4,'other','Dana',NULL);
    INSERT INTO ZDETECTEDFACE VALUES(1,1),(1,1),(1,2),(1,NULL);
    """
    precondition(sqlite3_exec(db, query, nil, nil, nil) == SQLITE_OK)
    sqlite3_close(db)
    let before = try Data(contentsOf: url)
    let index = try PeopleIndex.read(database: url)
    let recovered = try PeopleIndex.read(database: url, savedCards: ["orphan", "unknown", "AA"])
    precondition(index.savedNames.isEmpty && recovered.savedNames == ["orphan":"Ren"])
    precondition(recovered.names == index.names && recovered.membership == index.membership)
    let after = try Data(contentsOf: url)
    precondition(before == after)
    precondition(index.names.count == 2 && index.membership["ABC"] == Set(["AA", "BB"]))
    precondition(index.unnamed.contains("ABC"))
}
try fixture("")
try fixture("FORFACE")
do { try fixture("OTHER"); fatalError("Unknown schema accepted") } catch ImportProblem.unsupported {}
print("Synthetic People indexes passed")

let canvas = CGContext(data: nil, width: 36, height: 24, bitsPerComponent: 8, bytesPerRow: 0,
                       space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
let buffer = NSMutableData()
let writer = CGImageDestinationCreateWithData(buffer, UTType.jpeg.identifier as CFString, 1, nil)!
let gps: [CFString: Any] = [kCGImagePropertyGPSLatitude: 30, kCGImagePropertyGPSLatitudeRef: "N"]
let metadata: [CFString: Any] = [kCGImagePropertyGPSDictionary: gps, kCGImagePropertyOrientation: 6,
  kCGImagePropertyExifDictionary: [kCGImagePropertyExifDateTimeOriginal: "2026:09:05 12:00:00"]]
CGImageDestinationAddImage(writer, canvas.makeImage()!, metadata as CFDictionary)
precondition(CGImageDestinationFinalize(writer))
func props(_ data: Data) -> [String: Any] {
    let image = CGImageSourceCreateWithData(data as CFData, nil)!
    return CGImageSourceCopyPropertiesAtIndex(image, 0, nil)! as! [String: Any]
}
precondition(props(buffer as Data)[kCGImagePropertyGPSDictionary as String] != nil)
let received = try CurrentFile(bytes: buffer as Data, type: UTType.jpeg.identifier)
var picture = Shot(id: "fixture", cards: [])
picture.date = ISO8601DateFormatter().date(from: "2026-09-05T12:00:00Z")!
picture.revision = picture.date
picture.location = Coordinates(latitude: 30, longitude: -35)
picture.width = 24
picture.height = 36
let entry = try received.write(to: work, number: 1, shot: picture, people: [])
let saved = try Data(contentsOf: work.appendingPathComponent(entry.file))
precondition(saved == buffer as Data)
precondition(entry.location?.latitude == 30 && entry.date == picture.date && entry.date != nil)
precondition(entry.id == picture.id && entry.revision == picture.revision && entry.type == UTType.jpeg.identifier)
precondition(entry.width == 24 && entry.height == 36)
precondition(props(saved)[kCGImagePropertyGPSDictionary as String] != nil)
let exif = props(saved)[kCGImagePropertyExifDictionary as String] as! Dict
precondition(exif[kCGImagePropertyExifDateTimeOriginal as String] as? String == "2026:09:05 12:00:00")
do {
    _ = try LocalCopies.destination(in: work.appendingPathComponent("fake.photoslibrary"))
    fatalError("unsafe destination")
} catch ImportProblem.unsafeFolder {}
print("Byte identity, capture date, GPS, dimensions and destination checks passed")

let pkg = work.appendingPathComponent("Synthetic.photoslibrary")
let dir = pkg.appendingPathComponent("database")
try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
let sqlfile = dir.appendingPathComponent("Photos.sqlite")
var checkDB: OpaquePointer?
precondition(sqlite3_open(sqlfile.path, &checkDB) == SQLITE_OK)
let tables = """
CREATE TABLE ZASSET(Z_PK,ZKIND,ZTRASHEDSTATE,ZHIDDEN,ZKINDSUBTYPE,ZAVALANCHEUUID,ZLIBRARYSCOPE,ZCLOUDPLACEHOLDERKIND);
CREATE TABLE ZDETECTEDFACE(ZASSETFORFACE,ZPERSONFORFACE,ZDETECTIONTYPE);
CREATE TABLE ZPERSON(Z_PK,ZPERSONUUID,ZFULLNAME,ZDISPLAYNAME);
INSERT INTO ZPERSON VALUES(1,'id-secret','never-serialize',NULL),(2,'anonymous',NULL,NULL),(3,'id-person',NULL,'Display Name');
INSERT INTO ZASSET VALUES
  (1,0,0,0,2,'burst',NULL,3),(2,0,0,0,10,NULL,1,0),(3,0,0,1,0,NULL,0,0),
  (4,1,0,0,0,NULL,NULL,0),(5,1,0,0,0,NULL,NULL,0),(6,1,0,0,0,NULL,NULL,0),
  (7,1,0,0,0,NULL,NULL,0),(8,1,0,1,0,NULL,NULL,0),(9,1,1,0,0,NULL,NULL,0);
INSERT INTO ZDETECTEDFACE VALUES
  (1,1,3),(1,2,1),(1,2,1),(2,2,1),
  (4,3,1),(4,2,1),(5,2,1),(6,1,3),(8,3,1),(9,3,1);
"""
precondition(sqlite3_exec(checkDB,tables,nil,nil,nil) == SQLITE_OK)
sqlite3_close(checkDB)
let check = LibraryCheck.run(package: pkg)
precondition(check.failedCheck == 0 && check.layout == 2 && check.photos == 3 && check.visibleStills == 2)
precondition(check.videos == 5 && check.visibleVideos == 4 && check.videosWithFaces == 2 && check.namedVideos == 1)
precondition(check.hidden == 2 && check.largestUnnamed == [2] && check.petCards == 1 && check.screenshots == 1)
precondition(check.livePhotos == 1 && check.bursts == 1 && check.cloudOnlyEstimate == 1 && check.sharedItems == 1)
let reportJSON = try JSONSerialization.jsonObject(with: check.json) as! Dict
precondition(reportJSON.values.allSatisfy { $0 is NSNumber || $0 is [NSNumber] })
precondition(LibraryCheck.run(package: work).failedCheck == 1)

// Legacy layout (layout 1: ZASSET / ZPERSON, no ZDETECTIONTYPE column) also counts video faces and named videos.
let legacyPkg = work.appendingPathComponent("Legacy.photoslibrary")
try FileManager.default.createDirectory(at: legacyPkg.appendingPathComponent("database"), withIntermediateDirectories: true)
var legacyDB: OpaquePointer?
precondition(sqlite3_open(legacyPkg.appendingPathComponent("database/Photos.sqlite").path, &legacyDB) == SQLITE_OK)
let legacyTables = """
CREATE TABLE ZASSET(Z_PK,ZKIND,ZTRASHEDSTATE,ZHIDDEN,ZKINDSUBTYPE,ZAVALANCHEUUID);
CREATE TABLE ZDETECTEDFACE(ZASSET,ZPERSON);
CREATE TABLE ZPERSON(Z_PK,ZPERSONUUID,ZFULLNAME,ZDISPLAYNAME);
INSERT INTO ZPERSON VALUES(1,'p-one','Alex',NULL),(2,'p-two',NULL,NULL);
INSERT INTO ZASSET VALUES(1,1,0,0,0,NULL),(2,1,0,0,0,NULL),(3,1,0,0,0,NULL);
INSERT INTO ZDETECTEDFACE VALUES(1,1),(2,2),(2,NULL);
"""
precondition(sqlite3_exec(legacyDB, legacyTables, nil, nil, nil) == SQLITE_OK)
sqlite3_close(legacyDB)
let legacyCheck = LibraryCheck.run(package: legacyPkg)
precondition(legacyCheck.failedCheck == 0 && legacyCheck.layout == 1 && legacyCheck.videos == 3 && legacyCheck.visibleVideos == 3)
precondition(legacyCheck.videosWithFaces == 2 && legacyCheck.namedVideos == 1 && legacyCheck.petCards == -1)
print("Numbers-only library report passed")

let storage = try HistoryFile(package: pkg, root: work)
var history = try storage.load()
history.connect("https://album.invalid")
history.policy.rules["A"] = .include
history.policy.rules["B"] = .exclude
history.policy.aliases["A"] = "ivy"
let cards = [Person(id: "A", name: "Ivy"), Person(id: "B", name: "Sam")]
var old = Shot(id: "one", cards: ["A"])
old.revision = Date(timeIntervalSince1970: 100)
old.date = old.revision
history.record(old, as: .confirmed)
try storage.save(history)
var savedHistory = try storage.load()
precondition(savedHistory.library == history.library && savedHistory.policy.blocked == ["B"])
precondition(savedHistory.policy.aliases["A"] == "ivy" && savedHistory.address == history.address)
// A legacy save contains only IDs. No name or match is invented.
do {
    var legacy = savedHistory
    precondition(legacy.includedCards == nil)
    var rules = legacy.policy
    rules.minimum = 2
    let stale = Person(id: "old", name: "Orin")
    let replacement = Person(id: "new", name: "Orin")
    let visible = Catalog(people: cards + [replacement], shots: [old])
    rules.rules[stale.id] = .include
    rules.aliases[stale.id] = "outdated"
    let issue = rules.cardIssues(in: visible, previous: [:]).first!
    precondition(issue.rule == .include && issue.before == nil && issue.now == nil)
    precondition(!rules.resolve(issue, using: cards[1], in: visible, previous: [:]))
    precondition(!rules.resolve(issue, using: stale, in: visible, previous: [:]))
    var removed = rules
    precondition(removed.resolve(issue, using: nil, in: visible, previous: [:]))
    precondition(removed.minimum == 2 && removed.aliases == ["A":"ivy"] && removed.blocked == ["B"])
    precondition(!removed.resolve(issue, using: replacement, in: visible, previous: [:]))
    precondition(rules.resolve(issue, using: replacement, in: visible, previous: [:]))
    precondition(rules.included == ["A", "new"] && rules.blocked == ["B"] && rules.minimum == 2)
    precondition(rules.aliases == ["A":"ivy"])
    legacy.policy = rules
    legacy.rememberIncluded(in: visible)
    let restored = try JSONDecoder().decode(History.self, from: JSONEncoder().encode(legacy))
    precondition(restored.includedCards == ["A":cards[0], "new":replacement])
    struct OlderHistory: Decodable {
        let library, address: String
        let policy: Policy
        let receipts: [String: History.Receipt]
        let pending: PendingBatch?
    }
    let oldReader = try JSONDecoder().decode(OlderHistory.self, from: JSONEncoder().encode(restored))
    precondition(oldReader.library == legacy.library && oldReader.policy == legacy.policy)
    precondition(oldReader.address == legacy.address && oldReader.receipts.count == 1 && oldReader.pending == nil)
    precondition(restored.receipts.count == 1 && restored.library == history.library)
    let renamed = Person(id: "A", name: "Ivy Lee")
    let changed = Catalog(people: [renamed, replacement, stale], shots: [old])
    let previous = restored.includedCards!
    let issues = rules.cardIssues(in: changed, previous: previous)
    precondition(issues.count == 2 && issues[0].before == cards[0] && issues[0].now == renamed)
    precondition(!rules.resolve(issues[1], using: nil, in: changed, previous: previous))
    precondition(!rules.resolve(issues[1], using: replacement, in: changed, previous: previous))
    precondition(rules.plan(changed).paused)
    var optedOut = rules
    precondition(!optedOut.resolve(issues[1], using: nil, in: changed, previous: previous, confirmedRemoval: false))
    precondition(optedOut == rules)
    precondition(optedOut.resolve(issues[1], using: nil, in: changed, previous: previous, confirmedRemoval: true))
    precondition(optedOut.blocked.isEmpty && optedOut.included == rules.included && optedOut.minimum == rules.minimum)
    let knownB = ["B": Person(id: "B", name: "Old label")]
    let changedB = rules.cardIssues(in: visible, previous: knownB).first { $0.id == "B" }!
    precondition(!rules.resolve(changedB, using: nil, in: visible, previous: knownB, confirmedRemoval: true))
    precondition(rules.resolve(issues[1], using: stale, in: changed, previous: previous))
    precondition(rules.blocked == ["old"])
    precondition(rules.resolve(issues[0], using: renamed, in: changed, previous: previous))
    precondition(rules.aliases.isEmpty && rules.included == ["A","new"])
    print("Legacy People recovery, missing exclusions, replacements and local display labels passed")
}
func nextRun(_ items: [Shot]) -> [String] {
    savedHistory.policy.plan(savedHistory.applying(to: Catalog(people: cards, shots: items))).ready.map(\.id)
}
precondition(nextRun([old]) == ["one"])
// A local receipt can mean waiting for review. Its absence on a new Mac
// says nothing about whether the same photo exists in the album.
let replayCatalog = Catalog(people: cards, shots: [old])
var waitingHistory = history
waitingHistory.record(old, as: .waiting)
precondition(history.policy.plan(waitingHistory.applying(to: replayCatalog)).ready.count == 1)
let freshPreview = history.policy.plan(History().applying(to: replayCatalog))
precondition(freshPreview[.known] == 0 && freshPreview.ready.count == 1)
var added = old
added.id = "two"
precondition(nextRun([old, added]) == ["one", "two"])
var edited = old
edited.revision = Date(timeIntervalSince1970: 101)
precondition(nextRun([edited]) == ["one"])
savedHistory.record(added, as: .failed)
precondition(nextRun([added]) == ["two"])
savedHistory.policy.startDate = Date(timeIntervalSince1970: 101)
precondition(nextRun([added]).isEmpty)
savedHistory.connect("https://another.invalid")
precondition(savedHistory.receipts.isEmpty && savedHistory.policy.aliases.isEmpty && savedHistory.policy.blocked == ["B"])
print("Library settings, date, unchanged, new, edited, failed and changed destination passed")

var pets = Policy()
pets.rules["B"] = .exclude
let dog = Person(id: "dog", name: "Pip", pet: true)
var petOnly = Shot(id: "pet", cards: ["dog"])
petOnly.petCards = ["dog"]
petOnly.revision = old.revision
precondition(pets.includePets && !pets.scansPets && !pets.needsPetCheck(petOnly))
var unlabelled = Shot(id: "extra", cards: [])
unlabelled.revision = old.revision
precondition(!pets.needsPetCheck(unlabelled) && pets.evaluate(petOnly) == .noMatch)
pets.rules["dog"] = .include
var recognized = petOnly
recognized.animal = true
precondition(pets.evaluate(recognized) == .ready && !pets.needsPetReview(recognized))
pets.scanForPets = true
precondition(!pets.needsPetCheck(petOnly) && pets.needsPetCheck(unlabelled))
unlabelled.animal = true
precondition(pets.needsPetReview(unlabelled))
pets.scanForPets = nil
precondition(pets.evaluate(unlabelled) == .noMatch && pets.evaluate(petOnly) == .ready)
for savedChoice in [true, false] {
    var previous = History()
    previous.policy.rules["dog"] = .include
    previous.policy.includePets = savedChoice
    let restored = try JSONDecoder().decode(History.self, from: JSONEncoder().encode(previous))
    precondition(restored.policy.includePets == savedChoice && !restored.policy.scansPets)
    precondition(!restored.policy.needsPetCheck(petOnly))
    precondition(restored.policy.evaluate(petOnly) == (savedChoice ? .ready : .noMatch))
}
pets.includePets = true
precondition(!pets.needsPetCheck(petOnly))
petOnly.animal = true
let petPlan = pets.plan(Catalog(people: cards + [dog], shots: [petOnly]))
precondition(petPlan.pets == 1 && petPlan.ready.count == 1)
var blockedPet = petOnly
blockedPet.cards.insert("B")
precondition(pets.evaluate(blockedPet) == .blocked)
blockedPet.animal = nil
precondition(!pets.needsPetCheck(blockedPet))
pets.includePets = false
precondition(pets.evaluate(petOnly) == .noMatch)
print("Pet-only, blocked pet and disabled pet rule passed")

let groupsDB = work.appendingPathComponent("groups.sqlite")
var groupDB: OpaquePointer?
precondition(sqlite3_open(groupsDB.path, &groupDB) == SQLITE_OK)
let groupSchema = """
CREATE TABLE ZASSET(Z_PK,ZUUID);
CREATE TABLE ZDETECTEDFACE(ZASSETFORFACE,ZPERSONFORFACE,ZCENTERX,ZCENTERY,ZSIZE);
CREATE TABLE ZPERSON(Z_PK,ZPERSONUUID,ZFULLNAME,ZDISPLAYNAME);
INSERT INTO ZPERSON VALUES(1,'local-group',NULL,NULL);
WITH RECURSIVE seq(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM seq WHERE x<40)
INSERT INTO ZASSET SELECT x,'A'||x FROM seq;
INSERT INTO ZDETECTEDFACE SELECT Z_PK,1,0.25,0.75,0.2 FROM ZASSET;
UPDATE ZDETECTEDFACE SET ZSIZE=0.4 WHERE ZASSETFORFACE=2;
"""
precondition(sqlite3_exec(groupDB, groupSchema, nil, nil, nil) == SQLITE_OK)
sqlite3_close(groupDB)
let groups = try PeopleIndex.read(database: groupsDB)
precondition(groups.groups == ["local-group"])
do {
    var examples = FaceExamples()
    let day = Date(timeIntervalSince1970: 86400)
    func add(_ id: String, _ date: Date?, _ large: Bool, hidden: Bool = false, screen: Bool = false) {
        var shot = Shot(id: id, cards: ["local-group"])
        shot.date = date
        shot.hidden = hidden
        shot.screenshot = screen
        examples.add(shot, regions: groups.regions[large ? "A2" : "A1"]!)
    }
    func chosen(_ start: Date?) -> String? { examples.example(for: "local-group", since: start)?.id }
    add("hidden", day, true, hidden: true)
    add("screenshot", day, true, screen: true)
    precondition(chosen(day) == nil)
    add("old", day.addingTimeInterval(-1), true)
    add("undated", nil, false)
    precondition(chosen(day) == "old")
    add("today", day, false)
    precondition(chosen(day) == "today" && chosen(nil) == "old")
    add("new", day.addingTimeInterval(1), true)
    precondition(chosen(day) == "new")
}
let region = groups.regions["A1"]!["local-group"]!.crop(width: 100, height: 100)
precondition(region.midX == 25 && region.midY == 25)
let family = Catalog(people: [Person(id: "local-group", name: "Group", unnamed: true)],
                     shots: groups.membership.map { Shot(id: $0.key, cards: $0.value) })
var groupAnswer = History()
precondition(groupAnswer.policy.plan(family).ready.isEmpty)
groupAnswer.policy.rules["local-group"] = .include
groupAnswer.policy.aliases["local-group"] = "ivy"
try storage.save(groupAnswer)
let reloaded = try storage.load()
precondition(reloaded.policy.plan(family).ready.count == 40 && reloaded.policy.aliases["local-group"] == "ivy")
groupAnswer.policy.rules["local-group"] = .exclude
precondition(groupAnswer.policy.plan(family)[.blocked] == 40)
print("One saved group decision selected 40 synthetic pictures. Crop and veto passed.")

var fixedRules = Policy()
fixedRules.rules["A"] = .include
precondition(!fixedRules.favoritesOnly)
var hidden = old
hidden.hidden = true
precondition(fixedRules.evaluate(hidden) == .hidden)
fixedRules.favoritesOnly = true
precondition(fixedRules.evaluate(old) == .skip)
var favorite = old
favorite.favorite = true
precondition(fixedRules.evaluate(favorite) == .ready)
favorite.screenshot = true
precondition(fixedRules.evaluate(favorite) == .skip)
print("Hidden, screenshots and favorites passed")

let infoPayload = Data("""
{"contract":2,"album":"Example","members":[
 {"id":"a","name":"Ivy","aliases":["Iv","T"],"kind":"person"},
 {"id":"b","name":"Kit","aliases":["T"],"kind":"person"},
 {"id":"p","name":"Pip","aliases":[],"kind":"pet"}]}
""".utf8)
for bad in ["http://outside.invalid", "http://172.32.0.1", "http://10.0.0.1@outside.invalid",
            "https://album.invalid/path", "http://10.0.0.1?foo", "file:///tmp", "http://192.168.42.23.invalid"] {
    do { _ = try AlbumClient(bad); fatalError("invalid origin") } catch TransferError.address {}
}
_ = try AlbumClient("http://192.168.42.23:8080")
let fakeAlbum = try AlbumClient("https://album.invalid/") { request in
    precondition(request.url?.absoluteString == "https://album.invalid/api/import/info")
    precondition(request.httpMethod == "GET" && request.httpBody == nil)
    return (infoPayload, 200)
}
let album = try await fakeAlbum.info()
var petHistory = History()
petHistory.connect("https://album.invalid")
petHistory.policy.scanForPets = true
var unsafeSend = Transfer(client: fakeAlbum, store: storage, history: petHistory, read: { _ in
    preconditionFailure("An older album must never receive a scan-only file")
}, update: { _ in })
do {
    _ = try await unsafeSend.run([unlabelled], expected: album)
    preconditionFailure("Expected a missing review capability")
} catch TransferError.petReviewUnavailable {}
try checkFacePositions(in: work, album: album, suffix: "")
try checkFacePositions(in: work, album: album, suffix: "FORFACE")
print("Local named positions, ambiguous detections and exclusion checks passed")
precondition(album.match(Person(id: "A", name: " iv "), previous: nil) == "a")
precondition(album.match(Person(id: "B", name: "T"), previous: nil) == nil)
precondition(album.match(Person(id: "B", name: "T"), previous: "b") == "b")
precondition(album.match(Person(id: "B", name: "Pip"), previous: nil) == nil)
precondition(album.match(dog, previous: nil) == "p")
let refused = try AlbumClient("https://album.invalid") { _ in
    (Data(#"{"error":"Check home Wi-Fi."}"#.utf8), 403)
}
do { _ = try await refused.info(); fatalError("accepted error") }
catch TransferError.server(let sentence) { precondition(sentence == "Check home Wi-Fi.") }
print("Connection, address policy, member matching and server errors passed")

let statusPayload = Data("""
{"enabled":true,"indexReady":true,"keepsOriginals":true,"maxBatch":2,
 "maxFileBytes":41943040,"formats":["JPEG","PNG"],"error":""}
""".utf8)
try await checkBatchProgress(root: work, file: received, info: infoPayload, limits: statusPayload)
try await checkPetTransfer(store: storage, file: received, limits: statusPayload)
actor InterruptedConnection {
    var polls = 0
    var creates = 0
    var uploads = [String]()
    var failOnce = true
    let picture: Data
    let info, limits: Data
    init(_ data: Data, _ info: Data, _ limits: Data) {
        picture = data; self.info = info; self.limits = limits
    }
    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        switch request.url!.path {
        case "/api/import/info": return (info, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known": return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches":
            creates += 1
            return (Data("{\"id\":\"\(String(format: "%032x", creates))\"}".utf8), 201)
        case let path where path.hasSuffix("/finish"):
            let object = try JSONSerialization.jsonObject(with: request.httpBody!) as! Dict
            let rows = object["photos"] as! [Dict]
            precondition(rows.allSatisfy { Set($0.keys) == ["id", "members", "pet"] })
            precondition(rows.count == (creates == 1 ? 2 : 1))
            precondition(rows.allSatisfy { $0["members"] as? [String] == ["a"] && $0["pet"] as? Bool == false })
            precondition(polls >= 3)
            return (Data("{\"added\":1,\"waiting\":\(rows.count - 1),\"alreadyInAlbum\":0,\"failed\":0,\"events\":[]}".utf8), 200)
        case let path where !path.hasSuffix("/files"):
            precondition(request.httpMethod == "GET")
            polls += 1
            if creates == 2 { return (Data(#"{"files":[{"id":"test-2","status":"ready"}]}"#.utf8), 200) }
            let state = polls == 1 ? "queued" : polls == 2 ? "processing" : "ready"
            return (Data("{\"files\":[{\"id\":\"test-0\",\"status\":\"\(state)\"},{\"id\":\"test-1\",\"status\":\"unfamiliar\"}]}".utf8), 200)
        default:
            let id = request.value(forHTTPHeaderField: "X-Upload-Id")!
            precondition(request.url!.path == "/api/uploads/batches/\(String(format: "%032x", creates))/files")
            precondition(request.httpBody == picture && request.httpMethod == "POST")
            precondition(request.value(forHTTPHeaderField: "Content-Type") == "application/octet-stream")
            precondition(request.value(forHTTPHeaderField: "X-Source-Id") == id + "/L0/001")
            precondition(request.value(forHTTPHeaderField: "X-File-Name")?.removingPercentEncoding?.hasPrefix(id + ".") == true)
            precondition(request.value(forHTTPHeaderField: "X-Source-Rev") == "1970-01-01T00:01:40Z")
            precondition(request.value(forHTTPHeaderField: "X-Taken-At") != nil)
            precondition(request.value(forHTTPHeaderField: "X-Location") == "30.0,-35.0")
            uploads.append(id)
            if failOnce && uploads.count == 2 { failOnce = false; throw CancellationError() }
            return (Data(), 202)
        }
    }
}
var sendHistory = History()
sendHistory.connect("https://album.invalid")
sendHistory.policy.rules["A"] = .include
sendHistory.policy.aliases["A"] = "a"
try storage.save(sendHistory)
let fakeWire = InterruptedConnection(saved, infoPayload, statusPayload)
let sendClient = try AlbumClient(sendHistory.address) { request in try await fakeWire.exchange(request) }
let selected = (0..<4).map { n -> Shot in
    var image = old
    image.id = "test-\(n)/L0/001"
    image.location = picture.location
    return image
}
try checkAlbumIdentity(old, history: sendHistory, store: storage, info: infoPayload)
try await checkNameReview(old)
try await checkTakeoutRepeat(buffer as Data)
try await checkFolders(buffer as Data)
try await checkSenders(sendHistory, store: storage, shots: selected, file: received,
                       info: infoPayload, limits: statusPayload)
func resumeTest(_ state: History, input: [Shot]) async throws -> TransferProgress {
    var session = Transfer(client: sendClient, store: storage, history: state, read: { item in
        if item.id.hasPrefix("test-3/") { throw ImportProblem.notLocal }
        return received
    }, update: { _ in })
    return try await session.run(input, expected: album)
}
do { _ = try await resumeTest(sendHistory, input: selected); fatalError("missing stop") }
catch is CancellationError {}
let interrupted = try storage.load()
precondition(interrupted.pending != nil)
try await checkChangedBatch(interrupted, store: storage, shots: selected, file: received,
                            expected: album, info: infoPayload, limits: statusPayload)
let done = try await resumeTest(interrupted, input: selected)
let wireBatches = await fakeWire.creates
let wireItems = await fakeWire.uploads
precondition(done.received == 3 && done.unavailable == 1 && wireBatches == 2)
precondition(wireItems == ["test-0", "test-1", "test-1", "test-2"])
let remaining = try storage.load()
precondition(remaining.pending == nil)
precondition(done.added == 2 && done.waiting == 1 && done.issue != nil)
precondition(remaining.receipts["test-1/L0/001"]?.result == .waiting)
precondition(remaining.receipts["test-3/L0/001"] == nil)
print("Queued and processing states drained before finish. Unknown status flagged for review.")
print("Raw files, headers, batch limit, interrupted acknowledgement, resume and cloud-only skip passed")

// Finishing may promote a stack frame or adopt a held file from an earlier import.
actor MixedReview {
    let before: [String]
    let held: String
    var finished = false
    init(before: [String], held: String) {
        self.before = before
        self.held = held
    }
    func reply(_ request: URLRequest, info: Data, limits: Data) throws -> (Data, Int) {
        switch request.url!.path {
        case "/api/import/info": return (info, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known": return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches": return (Data(#"{"id":"00000000000000000000000000000001"}"#.utf8), 201)
        case let path where path.hasSuffix("/files"): return (Data(), 202)
        case let path where path.hasSuffix("/finish"):
            finished = true
            return (Data(#"{"added":1,"alreadyInAlbum":0,"waiting":1,"failed":0}"#.utf8), 200)
        default:
            precondition(request.httpMethod == "GET")
            let statuses = finished ? ["published", held] : before
            let files = statuses.enumerated().map { ["id": "test-\($0.offset)", "status": $0.element] }
            return (try JSONEncoder().encode(["files": files]), 200)
        }
    }
}
for (before, held) in [(["similar", "similar"], "similar"),
                       (["similar", "duplicate"], "document"),
                       (["duplicate", "duplicate"], "similar")] {
    let mixedWire = MixedReview(before: before, held: held)
    let mixedClient = try AlbumClient(sendHistory.address) { request in
        try await mixedWire.reply(request, info: infoPayload, limits: statusPayload)
    }
    var mixed = Transfer(client: mixedClient, store: storage, history: sendHistory,
                         read: { _ in received }, update: { _ in })
    let mixedResult = try await mixed.run(Array(selected.prefix(2)), expected: album)
    let mixedHistory = try storage.load()
    precondition(mixedResult.added == 1 && mixedResult.waiting == 1)
    precondition(mixedHistory.receipts[selected[0].id]?.result == .confirmed)
    precondition(mixedHistory.receipts[selected[1].id]?.result == .waiting)
}
print("Mixed review and adopted files record the correct photo as waiting")

actor KnownProbe {
    var sizes = [Int]()
    func respond(_ request: URLRequest, info: Data, limits: Data) throws -> (Data, Int) {
        switch request.url!.path {
        case "/api/import/info": return (info, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known":
            let body = try JSONSerialization.jsonObject(with: request.httpBody!) as! Dict
            let rows = body["photos"] as! [[String: String]]
            precondition(body["source"] as? String == "apple-photos" && body["library"] != nil)
            precondition(rows.allSatisfy { Set($0.keys) == ["id", "rev"] })
            sizes.append(rows.count)
            return (try JSONEncoder().encode(["known": rows.map { $0["id"]! }]), 200)
        default: fatalError("started an upload for a known photo")
        }
    }
}
// Even a stale selection must fail before preflight IDs, file reads or image sends.
var scopedHistory = sendHistory
let cutoff = Date(timeIntervalSince1970: 1_000_000)
scopedHistory.policy.startDate = cutoff
let scopedClient = try AlbumClient(scopedHistory.address) { request in
    switch request.url!.path {
    case "/api/import/info": return (infoPayload, 200)
    case "/api/uploads/status": return (statusPayload, 200)
    default: fatalError("an excluded date reached the album")
    }
}
for date in [cutoff.addingTimeInterval(-1), nil] {
    var excluded = old
    excluded.date = date
    var stale = Transfer(client: scopedClient, store: storage, history: scopedHistory,
                         read: { _ in fatalError("read outside the date range") }, update: { _ in })
    do {
        _ = try await stale.run([excluded], expected: album)
        fatalError("accepted an excluded date")
    } catch TransferError.changed {}
}

let probe = KnownProbe()
let preflight = try AlbumClient(sendHistory.address) { request in
    try await probe.respond(request, info: infoPayload, limits: statusPayload)
}
let many = (0..<4001).map { n -> Shot in
    var image = old
    image.id = "s\(n)/L0/001"
    return image
}
var onlyKnown = Transfer(client: preflight, store: storage, history: sendHistory,
                         read: { _ in fatalError("read known bytes") }, update: { _ in })
let knownProgress = try await onlyKnown.run(many, expected: album)
let sizes = await probe.sizes
let confirmed = try storage.load()
precondition(sizes == [2000, 2000, 1] && knownProgress.already == 4001 && confirmed.receipts.count == 4001)
print("Known preflight split 4001 photos into three requests without reading image data")

// A comparison is an explicit metadata-only request. No batch or photo bytes.
let previousEdit = try AlbumClient(sendHistory.address) { request in
    let query = try JSONSerialization.jsonObject(with: request.httpBody!) as! [String:Any]
    let id = (query["photos"] as! [[String:String]])[0]["id"]!
    return (try JSONSerialization.data(withJSONObject: ["known": [], "older": [id]]), 200)
}
let repeatCheck = try await LibraryComparison.check([selected[0]], history: sendHistory, client: previousEdit)
precondition(repeatCheck.count(at: sendHistory.address) == 1, "Do not resend an edited item")
let emptyAlbum = try AlbumClient(sendHistory.address) { request in
    precondition(request.url?.path == "/api/import/known")
    return (Data(#"{"known":[]}"#.utf8), 200)
}
let noMatches = try await LibraryComparison.check(selected, history: sendHistory, client: emptyAlbum)
precondition(sendHistory.receipts.isEmpty && noMatches.count(at: sendHistory.address) == 0)
precondition(noMatches.count(at: "https://other.invalid") == nil)
let prior = try await LibraryComparison.check(selected, history: sendHistory, client: preflight)
precondition(prior.count(at: sendHistory.address) == selected.count)
var otherDestination = sendHistory
otherDestination.record(selected[0], as: .waiting)
otherDestination.connect("https://other.invalid")
precondition(otherDestination.receipts.isEmpty)
do {
    _ = try await LibraryComparison.check(selected, history: otherDestination, client: emptyAlbum)
    fatalError("accepted another destination")
} catch TransferError.changed {}
for size in [4, 4001] {
    let offline = try AlbumClient(sendHistory.address) { request in
        precondition(request.url?.path == "/api/import/known")
        let rows = (try JSONSerialization.jsonObject(with: request.httpBody!) as! Dict)["photos"] as! [Dict]
        if rows.count == 2000 { return (Data(#"{"known":[]}"#.utf8), 200) }
        throw TransferError.connection
    }
    do {
        _ = try await LibraryComparison.check(Array(many.prefix(size)), history: sendHistory, client: offline)
        fatalError("an incomplete check must not show zero")
    } catch TransferError.connection {}
}
print("Preview distinguishes complete, missing, interrupted and unrelated library results")

try checkFingerprints()
try checkImportDates()
checkDatedLeftOut()
checkNameless()
try checkLastImport()
checkLastImportOfLargeHistory()
try await checkLastImportRestart(file: received)
try checkOrientations()
try await checkVideos()
try await checkVideoApps(root)
try await checkFileVideos()
try await checkConnect()
try await checkLibraryDays()
try checkSmallCopy()
try await checkFamilyLook()
try await checkOldVideos()
try await checkGuessedDates()
try checkApproved()
