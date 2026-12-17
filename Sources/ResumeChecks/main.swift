import AlbumCore
import Foundation

// Run only with scripts/check-resume.py. No Photos access or real library.
let args = CommandLine.arguments
guard args.count == 4, let port = UInt16(args[1]), port > 1024,
      ["interrupt", "resume", "replay", "pause", "exclude", "handoff", "watch"].contains(args[3]) else { fatalError("Run scripts/check-resume.py") }
let folder = URL(fileURLWithPath: args[2], isDirectory: true)
let stage = args[3]
let store = try HistoryFile(package: folder, root: folder)
let client = try AlbumClient("http://127.0.0.1:\(port)")
let album = try await client.info()
let member = album.members.first { $0.kind == "person" }!
let person = Person(id: member.id, name: member.name)
var saved = try store.load()
if stage == "watch" {
    guard let recent = HistoryFile.recent(root: folder) else { preconditionFailure("Missing status shortcut") }
    let history = try recent.load()
    precondition(history.processingOnAlbum && history.pending == nil)
    var watcher = Transfer(client: client, store: recent, history: history,
                           read: { _ in preconditionFailure("Watch opened an image") }, update: { _ in })
    let result = try await watcher.follow(includeProcessing: album.processingProgress == true)
    let completed = try recent.load()
    precondition(result.added == 301 && completed.receipts.count == 301 && !completed.unfinished)
    precondition(HistoryFile.recent(root: folder) == nil)
    print("New process reconciled 301 files without reading the originals")
    exit(0)
}
if stage == "interrupt" || stage == "pause" || stage == "handoff" {
    precondition(saved.pending == nil && saved.receipts.isEmpty)
    try saved.connect(client.address.url.absoluteString, album: album)
    saved.policy.rules[person.id] = .include
    saved.policy.aliases[person.id] = member.id
    try store.save(saved)
} else {
    precondition((saved.pending != nil) == (stage == "resume" || stage == "exclude"))
}
let small = stage == "pause" || stage == "exclude"
if stage == "exclude" { saved.policy.rules["excluded"] = .exclude }
let shots = (0..<(small ? 4 : stage == "handoff" ? 301 : 1001)).map { n -> Shot in
    var item = Shot(id: "sample-\(n)/L0/001", cards: [person.id])
    item.date = Date(timeIntervalSince1970: 1700000000 + Double(n * 1800))
    item.revision = item.date
    if n == 1 { item.cards.insert("excluded") }
    return item
}
let catalog = Catalog(people: [person, Person(id: "excluded", name: "Sample")], shots: shots)
let ready = saved.policy.plan(saved.applying(to: catalog)).ready
var transfer = Transfer(client: client, store: store, history: saved, read: { shot in
    precondition(stage != "replay", "Known revisions requested again")
    precondition(stage != "exclude" || !shot.cards.contains("excluded"))
    let name = String(shot.id.prefix(while: { $0 != "/" })) + ".png"
    let bytes = try Data(contentsOf: folder.appendingPathComponent(name))
    return try CurrentFile(bytes: bytes, type: "public.png")
}, update: { progress in
    // Abrupt process exit, between durable checkpoints in the second batch.
    if stage == "handoff" && progress.handedOff {
        precondition(progress.received == 301 && progress.batchDone == 0)
        _exit(73)
    }
    if stage == "interrupt" && progress.received == 501 { _exit(73) }
    if stage == "pause" && progress.received == 2 { _exit(73) }
})
transfer.allowBackground = stage == "handoff"
if stage == "replay" { precondition(ready.count == shots.count) }
let result = try await transfer.run(ready, expected: album)
precondition(stage != "interrupt" && result.failed == 0 && result.unavailable == 0)
if stage == "replay" { precondition(result.already == shots.count && result.received == 0) }
let final = try store.load()
if stage == "exclude" { precondition(result.alreadyReceivedOutsideSelection == 1) }
precondition(final.pending == nil && Set(final.receipts.keys) == Set((stage == "exclude" ? ready : shots).map(\.id)))
precondition(final.receipts.values.allSatisfy { $0.result == .confirmed })
print("Swift \(stage) verified \(final.receipts.count) receipts")
