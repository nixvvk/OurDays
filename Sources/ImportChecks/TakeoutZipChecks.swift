import AlbumCore
import Foundation
import zlib

func sampleZip(_ path: String, _ plain: Data, deflate: Bool = false, large: Bool = false, link: Bool = false) -> Data {
    var file = Data()
    func put(_ x: Int, _ count: Int = 2) {
        for n in 0..<count { file.append(UInt8(truncatingIfNeeded: x >> (n * 8))) }
    }
    let crc = plain.withUnsafeBytes { crc32(0, $0.bindMemory(to: Bytef.self).baseAddress, uInt($0.count)) }
    let content = deflate ? Data([99, 100, 98, 6, 0]) : plain
    let size = path.utf8.count, marker = 0xffffffff
    func common() {
        put(large ? 45 : 20); put(2048); put(deflate ? 8 : 0); put(0,4)
        put(Int(crc),4); put(large ? marker : content.count,4); put(large ? marker : plain.count,4)
        put(size); put(large ? 20 : 0)
    }
    func name() {
        file.append(contentsOf: path.utf8)
        if large { put(1); put(16); put(plain.count,8); put(content.count,8) }
    }
    put(0x04034b50,4); common(); name(); file.append(content)
    let offset = file.count
    put(0x02014b50,4); put(link ? 0x0314 : 45); common(); put(0,8); put(link ? 0o120777 : 0); put(0,4); name()
    let end = file.count
    if large {
        put(0x06064b50,4); put(44,8); put(45); put(45); put(0,8); put(1,8); put(1,8)
        put(end-offset,8); put(offset,8)
        put(0x07064b50,4); put(0,4); put(end,8); put(1,4)
    }
    put(0x06054b50,4); put(0,4); put(large ? 65535 : 1); put(large ? 65535 : 1)
    put(large ? marker : end-offset,4); put(large ? marker : offset,4); put(0)
    return file
}

func checkTakeoutZip() throws {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: dir) }
    let urls = (1...3).map { dir.appendingPathComponent("takeout-example-00\($0).zip") }
    let name = "Summer/Été.jpg"
    let one = sampleZip(name, Data([1,2,3]), deflate: true, large: true)
    try one.write(to: urls[0])
    try sampleZip(name+".json", Data(#"{"people":[{"name":"Sky"}],"favorited":true,"archived":true,"photoTakenTime":{"timestamp":"1704151800"}}"#.utf8)).write(to: urls[1])
    try sampleZip("Other/Été.jpg", Data([4,5,6])).write(to: urls[2])
    let history = try HistoryFile(package: urls[0], root: dir, takeout: true).load()
    func read(_ parts: [URL]) throws -> TakeoutLibrary {
        try TakeoutLibrary.read(.archives(parts), history: history, zone: .init(identifier:"Europe/Helsinki")!)
    }
    func refused(_ parts: [URL]) {
        do { _ = try read(parts); preconditionFailure("Incomplete or corrupt archive accepted") } catch {}
    }
    refused([urls[2],urls[0]])
    refused([urls[1]])
    let export = try read(urls.reversed())
    precondition(export.catalog.shots.count == 2 && export.archived.count == 1)
    let cached = try export.checkedCatalog(history:history)
    precondition(cached.shots == export.catalog.shots)
    let other = try HistoryFile(package:urls[2],root:dir,takeout:true).load()
    do { _ = try export.checkedCatalog(history:other); preconditionFailure("Reused across libraries") }
    catch ImportProblem.changed {}
    let previous = try FileManager.default.attributesOfItem(atPath:urls[1].path)[.modificationDate] as! Date
    let original = try Data(contentsOf: urls[1])
    let revised = sampleZip(name+".json", Data(#"{"people":[{"name":"Sun"}],"favorited":true,"archived":true,"photoTakenTime":{"timestamp":"1704151800"}}"#.utf8))
    precondition(original.count == revised.count)
    try revised.write(to: urls[1])
    try FileManager.default.setAttributes([.modificationDate:previous], ofItemAtPath:urls[1].path)
    do { _ = try export.checkedCatalog(history:history); preconditionFailure("Changed sidecar in another part accepted") }
    catch ImportProblem.changed {}

    let first = export.catalog.shots.first { $0.favorite }!
    precondition(!first.cards.isEmpty && export.catalog.shots.filter { $0.cards.isEmpty }.count == 1)
    precondition(Calendar.current.component(.day, from: first.date!) == 2)
    let originalLabels = try Data(contentsOf: urls[2])
    try sampleZip("Other/Été.jpg", Data([8,9,10])).write(to: urls[2], options:.atomic)
    do {
        _ = try export.checkedCatalog(history:history)
        preconditionFailure("Replaced companion ZIP went unnoticed")
    } catch ImportProblem.changed {}
    try originalLabels.write(to: urls[2], options:.atomic)
    var policy = Policy()
    policy.rules[first.cards.first!] = .include
    policy.favoritesOnly = true
    precondition(policy.plan(export.catalog).ready.isEmpty)
    do { _ = try export.image(first); preconditionFailure("Archive bytes exposed before opt-in") }
    catch ImportProblem.changed {}
    policy.skipArchived = false
    precondition(policy.plan(export.catalog).ready == [first])
    policy.skipArchived = true
    precondition(policy.plan(export.catalog).ready.isEmpty)
    let stored = try JSONEncoder().encode(policy)
    let loaded = try JSONDecoder().decode(Policy.self, from: stored)
    precondition(loaded.evaluate(first) == .skip)
    policy.skipArchived = nil
    let old = try JSONDecoder().decode(Policy.self, from: JSONEncoder().encode(policy))
    precondition(old.evaluate(first) == .skip)
    try sampleZip(name+".json", Data(#"{"people":[{"name":"Sky"}],"favorited":true,"trashed":true}"#.utf8)).write(to: urls[1])
    let trashed = try read(urls)
    precondition(trashed.catalog.shots.contains { $0.hidden } && old.plan(trashed.catalog).ready.isEmpty)
    do { _ = try trashed.thumbnail(first.id, size: 32, includingArchived: true); preconditionFailure("Trash preview") }
    catch ImportProblem.changed {}
    do { _ = try trashed.image(first, includingArchived: true); preconditionFailure("Trash bytes") }
    catch ImportProblem.changed {}
    var broken = one
    broken[30 + 20 + name.utf8.count + 1] ^= 16
    try broken.write(to: urls[0], options: .atomic)
    refused(urls)
    do { _ = try export.image(first, includingArchived: true); preconditionFailure("Replaced part accepted") }
    catch ImportProblem.changed {} catch { preconditionFailure("Wrong change warning") }
    try sampleZip("../escape.jpg", Data([0])).write(to: urls[0])
    refused(urls)
    try Data(one.dropLast()).write(to: urls[0])
    refused(urls)
    // A mixed export can contain unrelated photos and JSON from other products.
    let scope = "Takeout/Google Photos/"
    try sampleZip(scope+name, Data([1,2,3])).write(to: urls[0])
    try sampleZip(scope+name+".json", Data(#"{"people":[{"name":"Sky"}]}"#.utf8)).write(to: urls[1])
    try sampleZip("Takeout/Drive/Other.jpg", Data([5,6])).write(to: urls[2])
    let photos = try read(urls)
    precondition(photos.catalog.shots.count == 1 && photos.totals.unreadable == 0)
    try sampleZip("Takeout/Drive/Google Photos/private.jpg", Data([5,6])).write(to: urls[2])
    let clean = try read(urls)
    precondition(clean.catalog.shots.count == 1 && clean.totals.unreadable == 0)
    try sampleZip("Other/Takeout/Google Photos/other.jpg", Data([8])).write(to: urls[2])
    let rooted = try read(urls)
    precondition(rooted.catalog.shots.count == 1 && rooted.totals.unreadable == 0)
    try sampleZip("Google Photos/only.jpg", Data([12])).write(to: urls[0])
    try sampleZip("Drive/Google Photos/extra.jpg", Data([13])).write(to: urls[1])
    let bare = try read(Array(urls.prefix(2)))
    precondition(bare.catalog.shots.count == 1 && bare.totals.unreadable == 1)
    try sampleZip(scope+name, Data([1,2,3])).write(to: urls[0])
    try sampleZip(scope+name+".json", Data(#"{"people":[{"name":"Sky"}]}"#.utf8)).write(to: urls[1])
    try sampleZip(scope+"link.jpg", Data([42]), link:true).write(to: urls[2])
    let links = try read(urls)
    precondition(links.totals.unreadable == 0 && links.catalog.shots.count == 1)
    try sampleZip(scope+name+".json", Data(#"{"people":[{"name":"Cloud"}]}"#.utf8)).write(to:urls[2])
    do { _ = try read(urls); preconditionFailure("Conflicting labels were silently dropped") }
    catch TakeoutArchiveIssue.conflict {}
    // An overly large companion must leave the image unselectable and other images usable.
    let extra = dir.appendingPathComponent("takeout-example-004.zip")
    let repeated = sampleZip(scope+"metadata.json", Data(#"{"title":"Holiday"}"#.utf8))
    try repeated.write(to: urls[2])
    try repeated.write(to: extra)
    let album = try read(urls + [extra])
    precondition(album.catalog.shots.count == 1)
    try sampleZip(scope+"Second.jpg", Data([9,8,7])).write(to: urls[2])
    let oversized = Data(repeating:32, count:2_097_153)
    try sampleZip(scope+"Second.jpg.json", oversized).write(to:extra)
    let mixed = try read(urls + [extra])
    precondition(mixed.totals.invalidJSON == 1 && mixed.totals.unreadable == 1)
    precondition(mixed.catalog.shots.filter(\.needsReview).count == 1)
    precondition(mixed.catalog.shots.filter { !$0.needsReview && !$0.cards.isEmpty }.count == 1)
    try sampleZip("Unrelated/example.jpg", Data([3,5])).write(to: urls[0])
    refused([urls[0]])
    print("Takeout split ZIP, ZIP64, CRC, day boundary, Unicode and changed-part checks passed")
}
