import AlbumCore
import Foundation

// One import of the app, step by step as `Send.swift` does it, for scripts/check-videos.py. Reads a made-up Google Takeout
// folder, sends to an album on this computer and never asks for Photos access.
let args = CommandLine.arguments
guard args.count == 5, let port = UInt16(args[1]), port > 1024, let stopAt = Int(args[4])
else { fatalError("Run python3 scripts/check-videos.py") }
let library = URL(fileURLWithPath: args[2], isDirectory: true)
let state = URL(fileURLWithPath: args[3], isDirectory: true)

let client = try AlbumClient("http://127.0.0.1:\(port)")
let album = try await client.info()
let store = try HistoryFile(package: library, root: state, takeout: true)
var history = try store.load()
try history.connect(client.address.url.absoluteString, album: album)
if !history.unfinished { try history.selectTakeoutZone(.current) }
let source = TakeoutSource.folder(library)
let photos = try TakeoutLibrary.read(source, history: history)
for card in photos.catalog.people {
    history.policy.rules[card.id] = .include
    history.policy.aliases[card.id] = album.match(card, previous: nil)
}
try store.save(history)
let files = try await FileVideos.scan(source, history: history, album: album.video)
let preview = try await VideoPreview.check(files.clips, history: history, album: album, client: client, network: false)
let ready = history.policy.plan(history.applying(to: photos.catalog)).ready
if !ready.isEmpty { history = try store.beginTakeout(ready, expected: history, album: album) }

@Sendable func update(_ value: TransferProgress) {
    // Leave without a goodbye in the middle of a video, as when somebody closes the lid.
    guard stopAt > 0, value.phase.hasSuffix("%"), let part = Int(value.phase.dropLast().split(separator: " ").last ?? ""),
          part >= stopAt, part < 100 else { return }
    _exit(73)
}
var result = TransferProgress()
if !ready.isEmpty {
    var transfer = Transfer(client: client, store: store, history: history, read: { try photos.image($0) }, update: update)
    transfer.allowBackground = preview.ready.isEmpty
    result = try await transfer.run(ready, expected: album)
}
let counted = result
nonisolated(unsafe) var exported = 0
if !preview.ready.isEmpty {
    let checked = try await FileVideos.scan(source, history: store.load(), verifying: files)
    let videos = VideoTransfer(client: client, store: store, expected: album, update: update)
    result = try await videos.run(preview.ready, history: store.load(), progress: counted, validate: { _ in },
                                  export: { clip, file in exported += 1; try checked.export(clip, to: file) })
}
func counts(_ value: TransferProgress) -> [String: Int] {
    ["added": value.added, "already": value.already, "waiting": value.waiting, "failed": value.failed, "unavailable": value.unavailable]
}
let after = try store.load()
let answer: [String: Any] = ["photos": counts(counted), "all": counts(result), "found": files.clips.count, "withoutDetails": files.withoutDetails, "known": preview.known,
                             "sent": preview.ready.count, "exported": exported, "receipts": after.videoResults?.count ?? 0]
print(String(decoding: try JSONSerialization.data(withJSONObject: answer, options: [.sortedKeys]), as: UTF8.self))
