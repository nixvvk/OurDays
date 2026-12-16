import AlbumCore
import Foundation

func checkExportBoundaries() throws {
    let fm = FileManager.default
    let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let input = base.appendingPathComponent("Export")
    let package = input.appendingPathComponent("Sample.photoslibrary")
    let nested = package.appendingPathComponent("originals")
    try fm.createDirectory(at: nested, withIntermediateDirectories: true)
    defer { try? fm.removeItem(at: base) }
    let store = try HistoryFile(package: input, root: base, takeout: true)
    let history = try store.load()
    let label = Data(#"{"people":[{"name":"Cloud"}]}"#.utf8)
    try Data([1]).write(to: nested.appendingPathComponent("secret.jpg"))
    try label.write(to: nested.appendingPathComponent("secret.jpg.json"))
    func photo(_ name: String, _ id: UInt8, _ json: Data? = nil) throws {
        try Data([id]).write(to: input.appendingPathComponent(name))
        try json?.write(to: input.appendingPathComponent(name+".json"))
    }
    try photo("ok.jpg",2,label)
    let first = try TakeoutLibrary.read(.folder(input), history: history)
    guard first.catalog.shots.count == 1 else { throw Failure("photo library was entered") }
    try checkSkippedFolder(base, history: history, label: label)
    for url in [package, nested] {
        do { _ = try TakeoutLibrary.read(.folder(url), history: history) }
        catch { continue }
        throw Failure("package was allowed as a root")
    }
    let ordinary = base.appendingPathComponent("Plain")
    try fm.createDirectory(at: ordinary, withIntermediateDirectories: false)
    try Data([1]).write(to: ordinary.appendingPathComponent("sample.jpg"))
    try Data("{}".utf8).write(to: ordinary.appendingPathComponent("settings.json"))
    do {
        _ = try TakeoutLibrary.read(.folder(ordinary), history: history)
        throw Failure("plain folder was accepted")
    } catch TakeoutIssue.layout {}
    let allowed = ordinary.appendingPathComponent("Google Foto")
    try fm.createDirectory(at: allowed, withIntermediateDirectories: false)
    try Data([11]).write(to: allowed.appendingPathComponent("No label.jpg"))
    let exported = try TakeoutLibrary.read(.folder(ordinary), history: history)
    precondition(exported.catalog.shots.count == 1 && exported.totals.unreadable == 1)
    // A folder copied from another product can have the same name and valid sidecars.
    let split = base.appendingPathComponent("Split")
    func writePair(_ path: String, _ byte: UInt8) throws {
        let file = split.appendingPathComponent(path)
        try fm.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data([byte]).write(to: file)
        try label.write(to: file.appendingPathExtension("json"))
    }
    try writePair("Google Photos/synced.jpg", 18)
    try writePair("plain.jpg", 19)
    let ordinaryPair = try TakeoutLibrary.read(.folder(split), history: history)
    guard ordinaryPair.catalog.shots.count == 2 else { throw Failure("an ordinary folder was narrowed") }
    try writePair("part-002/Takeout/Google Foto/second.jpg", 23)
    let onlyProduct = try TakeoutLibrary.read(.folder(split), history: history)
    guard onlyProduct.catalog.shots.count == 1 else { throw Failure("a product included sibling folders") }
    let empty = base.appendingPathComponent("Empty/Takeout")
    try fm.createDirectory(at: empty.appendingPathComponent("Google Photos"), withIntermediateDirectories: true)
    try fm.createDirectory(at: empty.appendingPathComponent("Drive/Google Photos"), withIntermediateDirectories: true)
    let unrelated = empty.appendingPathComponent("Drive/Google Photos/private.jpg")
    try Data([20]).write(to: unrelated)
    try label.write(to: unrelated.appendingPathExtension("json"))
    do {
        _ = try TakeoutLibrary.read(.folder(empty), history: history)
        throw Failure("an empty Photos product leaked a different product")
    } catch TakeoutIssue.layout {}
    try writePair("part-003/export/Takeout/Google Photos/third.jpg", 24)
    try writePair("Takeout/Drive/Google Photos/private.jpg", 21)
    try writePair("Takeout/Google Photos/first.jpg", 22)
    let both = try TakeoutLibrary.read(.folder(split), history: history)
    guard both.catalog.shots.count == 3 else { throw Failure("mixed Takeout folder scope") }
    for path in ["Takeout", "Takeout/Google Photos"] {
        let justOne = try TakeoutLibrary.read(.folder(split.appendingPathComponent(path)), history: history)
        guard justOne.catalog.shots.count == 1 else { throw Failure("mixed subfolder scope") }
    }
    // Finder disambiguates a second extracted folder. A label in either copy must win.
    for folder in ["Takeout 2", "Renamed export"] {
        let path = folder + "/Google Photos/duplicate.jpg"
        try writePair(path, 22)
        try Data(#"{"people":[{"name":"Cloud"},{"name":"Sky"}]}"#.utf8)
            .write(to: split.appendingPathComponent(path + ".json"))
        try writePair(folder + "/Drive/Google Photos/other.jpg", 25)
        let selected = try TakeoutLibrary.read(.folder(split.appendingPathComponent(folder)), history: history)
        guard selected.catalog.shots.count == 1 else { throw Failure("Drive entered a renamed export") }
        let all = try TakeoutLibrary.read(.folder(split), history: history)
        guard let cloud = all.catalog.people.first(where: { $0.name == "Cloud" })?.id,
              let sky = all.catalog.people.first(where: { $0.name == "Sky" })?.id,
              all.catalog.shots.count == 3, all.copies == 1
        else { throw Failure("Lost an export or included Drive under " + folder) }
        var rules = history.policy
        rules.rules = [cloud:.include, sky:.exclude]
        rules.takeoutKinds = [cloud:false, sky:false]
        guard rules.plan(all.catalog)[.blocked] == 1 else { throw Failure("Keep out lost in " + folder) }
        try fm.removeItem(at: split.appendingPathComponent(folder))
    }
    try photo("missing.jpg",3)
    try photo("broken.jpg",4,Data("broken".utf8))
    try photo("zero.jpg",5,Data())
    try photo("big.jpg",6,Data(repeating:32,count:2_097_153))
    try photo("repeat.jpg",2)
    try photo("Screen-shot 123.png",7,label)
    try photo("Знімок екрана.png",8,label)
    try Data().write(to: input.appendingPathComponent("empty.jpg"))
    let large = input.appendingPathComponent("large.jpg")
    try Data().write(to: large)
    let handle = try FileHandle(forWritingTo: large)
    try handle.truncate(atOffset: 128*1024*1024+1)
    try handle.close()
    let mixed = try TakeoutLibrary.read(.folder(input), history: history)
    var policy = Policy()
    policy.includePets = true
    let card = mixed.catalog.people[0].id
    policy.rules[card] = .include
    precondition(mixed.catalog.shots.count == 7 && mixed.copies == 1)
    precondition(mixed.catalog.shots.filter(\.screenshot).count == 2)
    precondition(mixed.catalog.shots.filter(\.needsReview).count == 5)
    for var item in mixed.catalog.shots {
        precondition(!policy.needsPetCheck(item))
        item.animal = true
        precondition(policy.evaluate(item) != .ready)
    }
    var item = first.catalog.shots[0]
    item.animal = true
    policy.minimum = 2
    precondition(policy.evaluate(item) != .ready)
    policy.rules[card] = .withOthers
    precondition(policy.evaluate(item) == .onlyAlone)
    policy.takeoutKinds = [card:false]
    precondition(policy.evaluate(item) == .ready)
    policy.takeoutKinds = [card:true]
    let pet = policy.typed(first.catalog)
    precondition(pet.people.first?.pet == true && policy.evaluate(pet.shots[0]) != .ready)
    precondition(mixed.totals.invalidJSON == 3 && mixed.totals.skippedFiles == 2)
    try requireBlocked(mixed, history)
    try photo("ok.jpg",2,Data(#"{"trashed":true}"#.utf8))
    do {
        _ = try mixed.checkedCatalog(history: history)
        throw Failure("changed metadata was accepted")
    } catch ImportProblem.changed {}
    var saved = history
    let zone = TimeZone(secondsFromGMT:43200)!
    try saved.selectTakeoutZone(zone)
    saved.pending = try JSONDecoder().decode(PendingBatch.self, from:Data(
        #"{"id":"batch","items":[],"received":[],"skipped":[],"unavailable":0}"#.utf8))
    try store.save(saved)
    var resumed = try store.load()
    precondition(resumed.takeoutZone == zone.identifier)
    do {
        try resumed.selectTakeoutZone(TimeZone(secondsFromGMT:0)!)
        throw Failure("time zone changed during resume")
    } catch TakeoutIssue.zone {}
    try resumed.selectTakeoutZone(zone)
    do {
        _ = try TakeoutLibrary.read(.folder(input), history: resumed, zone: .init(secondsFromGMT:0)!)
        throw Failure("mismatched time zone reached the scan")
    } catch TakeoutIssue.zone {}
    print("Takeout boundaries, damaged items, veto across copies, pet and screenshot tests passed")
}

private func requireBlocked(_ export: TakeoutLibrary, _ history: History) throws {
    do {
        _ = try export.checkedCatalog(history: history)
        throw Failure("Unchecked duplicate reached send")
    } catch is TakeoutIssue {}
}

private func checkSkippedFolder(_ base: URL, history: History, label: Data) throws {
    let fm = FileManager.default
    let root = base.appendingPathComponent("Google Photos")
    let blocked = root.appendingPathComponent("Photos from 2020")
    let veto = Data(#"{"people":[{"name":"Cloud"},{"name":"Sky"}]}"#.utf8)
    try fm.createDirectory(at: blocked, withIntermediateDirectories: true)
    for (folder, tags) in [(root, label), (blocked, veto)] {
        let photo = folder.appendingPathComponent("lake.jpg")
        try Data([11]).write(to: photo)
        try tags.write(to: photo.appendingPathExtension("json"))
    }
    try fm.setAttributes([.posixPermissions: 0], ofItemAtPath: blocked.path)
    defer { try? fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: blocked.path) }
    let partial = try TakeoutLibrary.read(.folder(root), history: history)
    guard partial.catalog.shots.count == 1 else { throw Failure("unreadable subfolder was read") }
    precondition(partial.totals.skippedFolders == 1 && partial.totals.skippedFiles == 0)
    try requireBlocked(partial, history)
    do {
        _ = try TakeoutLibrary.read(.folder(blocked), history: history)
        throw Failure("unreadable root accepted")
    } catch let error as CocoaError where error.code == .fileReadNoPermission {}
    try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: blocked.path)
    do {
        _ = try partial.checkedCatalog(history: history)
        throw Failure("newly readable folder was missed")
    } catch ImportProblem.changed {}
    let complete = try TakeoutLibrary.read(.folder(root), history: history)
    let cloud = complete.catalog.people.first { $0.name == "Cloud" }!.id
    let sky = complete.catalog.people.first { $0.name == "Sky" }!.id
    var choice = history
    choice.policy.rules = [cloud:.include, sky:.exclude]
    choice.policy.takeoutKinds = [cloud:false, sky:false]
    precondition(complete.copies == 1 && choice.policy.plan(complete.catalog)[.blocked] == 1)
    let locked = blocked.appendingPathComponent("lake.jpg")
    try fm.setAttributes([.posixPermissions: 0], ofItemAtPath: locked.path)
    defer { try? fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: locked.path) }
    func scan() throws -> TakeoutLibrary { try TakeoutLibrary.read(.folder(root), history: history) }
    let one = try scan()
    precondition(one.totals.skippedFiles == 1)
    try requireBlocked(one, choice)
    precondition(one.catalog.people.contains { $0.id == sky } && one.catalog.counts[sky] == nil)
    choice.policy.rules[sky] = .neutral
    choice.policy.takeoutKinds?[sky] = nil
    _ = try one.checkedCatalog(history: choice)
    choice.policy.rules[sky] = .include
    _ = try one.checkedCatalog(history: choice)
    choice.policy.includePets = true
    try requireBlocked(one, choice)
    choice.policy.rules[sky] = .neutral
    try requireBlocked(one, choice)
    choice.policy.takeoutKinds?[sky] = false
    _ = try one.checkedCatalog(history: choice)
    choice.policy.rules[sky] = .exclude
    try requireBlocked(one, choice)
    choice.policy.rules[sky] = .neutral
    choice.policy.includePets = false
    choice.policy.takeoutKinds?[sky] = nil
    choice.policy.aliases = [cloud:"same",sky:"same"]
    choice.policy.rules[cloud] = .exclude
    try requireBlocked(one,choice)
    choice.policy.aliases = [:]
    choice.policy.rules[cloud] = .include
    let json = locked.appendingPathExtension("json")
    try Data(#"{"archived":true}"#.utf8).write(to: json)
    let archived = try scan()
    try requireBlocked(archived, choice)
    choice.policy.skipArchived = true
    try requireBlocked(archived, choice)
    choice.policy.skipArchived = false
    _ = try archived.checkedCatalog(history: choice)
    try Data(#"{"trashed":true}"#.utf8).write(to: json)
    try requireBlocked(scan(), choice)
    try Data("broken".utf8).write(to: json)
    try requireBlocked(scan(), choice)
    try veto.write(to: json)
    try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: locked.path)
    let empty = root.appendingPathComponent("empty.jpg")
    let info = empty.appendingPathExtension("json")
    try Data().write(to: empty)
    try label.write(to: info)
    choice.policy.takeoutKinds = nil
    let withEmpty = try scan()
    precondition(withEmpty.totals.skippedFiles == 1)
    _ = try withEmpty.checkedCatalog(history: choice)
    choice.policy.rules[cloud] = .exclude
    try requireBlocked(withEmpty,choice)
    try fm.removeItem(at: info)
    try fm.removeItem(at: empty)
    let companion = root.appendingPathComponent("lake.jpg.json")
    try fm.setAttributes([.posixPermissions: 0], ofItemAtPath: companion.path)
    defer { try? fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: companion.path) }
    let missing = try TakeoutLibrary.read(.folder(root), history: history)
    precondition(missing.totals.invalidJSON == 1 && missing.totals.skippedFolders == 0)
    precondition(missing.catalog.shots.filter(\.needsReview).count == 1)
}

private struct Failure: Error {
    let problem: String
    init(_ problem: String) { self.problem = problem }
}
