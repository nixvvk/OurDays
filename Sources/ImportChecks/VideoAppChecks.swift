import AlbumCore
import Foundation

private struct Names: Decodable {
    struct Example: Decodable { let name: String; let app: String? }
    let names: [Example]
}

/// The names that WhatsApp gives, the lines of the preview, and that a tick changes what is sent without a new question.
func checkVideoApps(_ root: URL) async throws {
    let table = try JSONDecoder().decode(Names.self, from: Data(contentsOf: root.appendingPathComponent("Fixtures/VideoApps.json")))
    precondition(table.names.count > 10)
    for item in table.names { precondition(VideoApp.named(item.name) == item.app, item.name) }

    let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: temp) }
    let store = try HistoryFile(package: temp, root: temp)
    var saved = try store.load()
    let server = VideoAlbum()
    let client = try AlbumClient("https://album.invalid") { try await server.exchange($0) }
    let album = try await client.info()
    try saved.connect(client.address.url.absoluteString, album: album)
    let day = Date(timeIntervalSince1970: 1600000000)
    func clip(_ id: String, _ app: String?, cloud: Bool? = false, seconds: Double = 5) -> Clip {
        Clip(id: id, revision: day, taken: day, seconds: seconds, bytes: 10, cloud: cloud, location: nil, format: "mp4", app: app)
    }
    let items = [clip("known", "WhatsApp"), clip("long", "WhatsApp", seconds: 601), clip("chat", "WhatsApp"),
                 clip("cloud", "WhatsApp", cloud: true), clip("own", nil), clip("other", nil, cloud: nil)]
    var preview = try await VideoPreview.check(items, history: saved, album: album, client: client, network: true)
    func lines(_ value: VideoPreview) -> [String] { value.apps.map { "\($0.app) \($0.count)" } }
    precondition(lines(preview) == ["WhatsApp 2", " 2"] && preview.ready.count == 4 && preview.leftOutByApp == 0)
    preview.leftOutApps = ["WhatsApp"]
    precondition(preview.ready.map(\.sourceID) == ["own", "other"] && preview.leftOutByApp == 2 && preview.cloud.isEmpty)
    precondition(lines(preview) == ["WhatsApp 2", " 2"] && preview.known == 1 && preview.long == 1)

    // The choice comes back with the next import, and nothing slips past it at the moment of sending.
    saved.policy.media = .videos
    saved.policy.leftOutApps = ["WhatsApp"]
    try store.save(saved)
    saved = try store.load()
    let next = try await VideoPreview.check(items, history: saved, album: album, client: client, network: true)
    precondition(next.ready.map(\.sourceID) == ["own", "other"])
    let transfer = VideoTransfer(client: client, store: store, expected: album, update: { _ in })
    do {
        _ = try await transfer.run([clip("chat", "WhatsApp")], history: saved, progress: TransferProgress(), validate: { _ in },
                                   export: { _, _ in preconditionFailure("A video that stays out was prepared") })
        preconditionFailure("A video that stays out was sent")
    } catch TransferError.changed {}

    // No list without a known app. But when all stay out for "not known", the line is there to take that back.
    let plain = [clip("own", nil)]
    saved.policy.leftOutApps = nil
    let quiet = try await VideoPreview.check(plain, history: saved, album: album, client: client, network: true)
    precondition(quiet.apps.isEmpty && quiet.ready.count == 1)
    saved.policy.leftOutApps = [VideoApp.unknown]
    let none = try await VideoPreview.check(plain, history: saved, album: album, client: client, network: true)
    precondition(none.ready.isEmpty && lines(none) == [" 1"])
    print("Videos by app: names, counts, a tick, the saved choice and the last look before sending passed")
}
