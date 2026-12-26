import AlbumCore
import SwiftUI

/// The look at the videos before Start. It runs while the preview is open, because Photos needs time for every single video.
struct VideoCheck: Equatable {
    var done = 0, all = 0       // 0: the list is still being made
    var failed = false
}

extension Wizard {
    /// Start waits for this. Otherwise it would leave the videos out without a word.
    var checksVideos: Bool { videoCheck?.failed == false }

    func checkVideos() {
        stopVideoCheck()
        guard stage == .preview, videoEnabled, !history.unfinished, let album, let source else { return }
        let saved = history, network = download, input = fileSource, began = Date(), keys = keys
        let run = UUID()
        videoRun = run
        videoCheck = VideoCheck()
        let update: @Sendable (Int, Int) -> Void = { [weak self] done, all in
            Task { @MainActor in
                guard let self, self.videoRun == run else { return }
                self.videoCheck = VideoCheck(done: done, all: all)
            }
        }
        let work = Task.detached(priority: .userInitiated) {
            let client = try await AlbumClient.saved(saved, keys: keys)
            if let input {
                let files = try await FileVideos.scan(input, history: saved, album: album.video)
                return (try await VideoPreview.check(files.clips, history: saved, album: album, client: client, network: network), Optional(files))
            }
            let clips = try await AppleVideos.scan(saved.policy, package: source.package)
            let result = try await VideoPreview.check(clips, history: saved, album: album, client: client, network: network) {
                try await AppleVideos.measure($0, update: update)
            }
            return (result, FileVideos?.none)
        }
        videoScan = work
        Task {
            let result = await work.result
            guard videoRun == run else { return }
            (videoRun, videoScan) = (nil, nil)
            switch result {
            case let .success((preview, files)):
                (videos, fileVideos, videoCheck) = (preview, files, nil)
                if videoOnly { libraryRead = began }
            case let .failure(error):
                videoCheck = VideoCheck(failed: true)
                if let problem = error as? ConnectProblem { refused = problem }
                else if !(error is CancellationError) { message = error.localizedDescription }
            }
        }
    }

    /// The preview was left, or the person stopped it. Then Start sends the photos, and the videos wait for the next import.
    func stopVideoCheck(byPerson: Bool = false) {
        videoRun = nil
        videoScan?.cancel()
        videoScan = nil
        let next = byPerson ? VideoCheck(failed: true) : nil
        if videoCheck != next { videoCheck = next }
    }
}

struct VideoCheckNote: View {
    @ObservedObject var model: Wizard

    var body: some View {
        if let check = model.videoCheck {
            VStack(alignment: .leading, spacing: 8) {
                if check.failed {
                    Text(previewText("The videos were not checked.", "Відео не перевірено.")).fontWeight(.semibold)
                    Text(model.videoOnly
                         ? previewText("Nothing can be sent before that.", "До того нічого не можна надіслати.")
                         : previewText("You can send the photos now. The videos then wait for your next import.",
                                       "Фото можна надіслати зараз. Тоді відео чекатимуть на наступний імпорт."))
                        .fixedSize(horizontal: false, vertical: true)
                    QuietLink(previewText("Check the videos", "Перевірити відео")) { model.checkVideos() }.disabled(model.exporting || model.comparing)
                } else {
                    Text(previewText("Checking your videos before anything is sent", "Перевіряємо відео, перш ніж щось надсилати")).fontWeight(.semibold)
                    if check.all > 0 {
                        ProgressView(value: Double(check.done), total: Double(check.all))
                        Text(previewText("\(check.done.formatted()) of \(check.all.formatted())", "\(check.done.formatted()) з \(check.all.formatted())")).monospacedDigit()
                    } else { ProgressView().progressViewStyle(.linear) }
                    Text(previewText("The app finds out which videos the album does not have yet, how large they are and which are only in iCloud. With many videos this takes a few minutes. You can send when it is done.",
                                     "Програма з’ясовує, яких відео ще немає в альбомі, скільки місця вони займають і які є лише в iCloud. Якщо відео багато, це триває кілька хвилин. Після цього можна надсилати."))
                        .fixedSize(horizontal: false, vertical: true)
                    QuietLink(model.videoOnly ? previewText("Stop", "Зупинити") : previewText("Leave the videos for later", "Залишити відео на потім")) {
                        model.stopVideoCheck(byPerson: true)
                    }
                }
            }
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .background(wizardAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 12))
        }
    }
}
