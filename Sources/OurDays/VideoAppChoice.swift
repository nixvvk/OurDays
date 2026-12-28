import AlbumCore
import SwiftUI

extension Wizard {
    /// On the preview, before anything is sent. The choice is kept with the other rules for this album.
    func sendVideos(from app: String, _ send: Bool) {
        guard stage == .preview, !busy, !exporting, !history.unfinished, videos != nil else { return }
        let before = policy
        var apps = policy.leftOutApps ?? []
        if send { apps.remove(app) } else { apps.insert(app) }
        policy.leftOutApps = apps.isEmpty ? nil : apps
        history.policy = policy
        do { try store?.save(history) } catch {
            policy = before
            history.policy = before
            message = previewText("Your settings could not be saved. Check Application Support and try again.",
                                  "Не вдалося зберегти налаштування. Перевірте папку Application Support і повторіть спробу.")
            return
        }
        videos?.leftOutApps = apps
    }
}

struct VideoAppChoice: View {
    @ObservedObject var model: Wizard
    let preview: VideoPreview

    var body: some View {
        let lines = preview.apps
        if !lines.isEmpty {
            VStack(alignment: .leading, spacing: 4) {
                Text(previewText("Where they came from", "Звідки вони")).font(.headline)
                ForEach(lines) { line in
                    let name = line.app == VideoApp.unknown ? previewText("App not known", "Програма невідома") : line.app
                    Toggle("\(name) · \(line.count.formatted())", isOn: Binding(
                        get: { !preview.leftOutApps.contains(line.app) },
                        set: { model.sendVideos(from: line.app, $0) }))
                }
                Text(previewText("Videos without a tick are not sent. A later import can still send them. The app is known by the name of the file, so a renamed video is under “App not known”.",
                                 "Відео без позначки не надсилаються. Їх можна надіслати під час наступного імпорту. Програму видно з назви файлу, тож перейменоване відео буде в рядку «Програма невідома»."))
                    .font(.callout).foregroundStyle(.secondary)
                if preview.leftOutByApp > 0 {
                    Text(previewText("Left out by app: \(preview.leftOutByApp)", "Не додано через програму: \(preview.leftOutByApp)"))
                }
            }.padding(.vertical, 6)
        }
    }
}

#if WIZARD_CHECKS
extension Wizard {
    /// A tick on the preview changes what Start would send, and is saved at once.
    static func checkVideoApps(_ wizard: Wizard, album: Data, at base: URL) async throws {
        let folder = base.appendingPathComponent("Apps")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let store = try HistoryFile(package: folder, root: base)
        var history = try store.load()
        let info = try JSONDecoder().decode(AlbumInfo.self, from: album)
        let client = try AlbumClient("http://127.0.0.1:8770") { _ in (Data(#"{"known":[]}"#.utf8), 200) }
        try history.connect(client.address.url.absoluteString, album: info)
        history.policy.media = .videos
        try store.save(history)
        let clips = ["WhatsApp", "WhatsApp", nil].enumerated().map { index, app in
            Clip(id: "clip-\(index)", revision: Date(timeIntervalSince1970: 0), taken: nil, seconds: 5, bytes: 1, cloud: false, location: nil, app: app)
        }
        wizard.store = store
        wizard.history = history
        wizard.policy = history.policy
        wizard.album = info
        wizard.videos = try await VideoPreview.check(clips, history: history, album: info, client: client, network: false)
        wizard.stage = .rules
        wizard.sendVideos(from: "WhatsApp", false)
        precondition(wizard.videos?.ready.count == 3, "Only the preview has these ticks")
        wizard.stage = .preview
        try wizard.loadReview()
        for clip in clips { wizard.toggleReview(.video(clip)) }
        try wizard.loadReview()
        precondition(!wizard.hasTransfer && wizard.reviewedClips.isEmpty)
        for clip in clips { wizard.toggleReview(.video(clip)) }
        precondition(wizard.reviewedClips.count == 3)
        wizard.sendVideos(from: "WhatsApp", false)
        precondition(wizard.videos?.ready.count == 1 && wizard.hasTransfer && wizard.policy == wizard.history.policy)
        let kept = try store.load().policy.leftOutApps
        precondition(kept == ["WhatsApp"])
        wizard.sendVideos(from: VideoApp.unknown, false)
        precondition(wizard.videos?.ready.isEmpty == true && !wizard.hasTransfer && wizard.videos?.apps.count == 2)
        wizard.sendVideos(from: VideoApp.unknown, true)
        wizard.sendVideos(from: "WhatsApp", true)
        precondition(wizard.videos?.ready.count == 3)
        let cleared = try store.load().policy.leftOutApps
        precondition(cleared == nil)
    }
}
#endif
