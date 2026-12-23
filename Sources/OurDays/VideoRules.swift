import AlbumCore
import SwiftUI

extension Wizard {
    var mediaImport: Bool { source != nil && (source?.takeout == nil || fileSource != nil) }
    var videoOnly: Bool { mediaImport && policy.media == .videos }
    var wantsVideos: Bool { mediaImport && (videoOnly || policy.media == .both) }
    var videoEnabled: Bool {
        wantsVideos && album?.video?.supported == true &&
            (policy.minimum == 1 || album?.minimumMembers == true)
    }
    var hasTransfer: Bool {
        (!videoOnly && !toSend.isEmpty) || (videoEnabled && videoConsent && videos?.ready.isEmpty == false)
    }

    func chooseMedia() async {
        guard choosingMedia, mediaImport, !busy else { return }
        choosingMedia = false
        if videoOnly {
            needsNaming = false
            stage = .rules
        } else if let fileSource, let source {
            await readExport(fileSource, at: source.package)
            if stage == .rules { choosingMedia = true }
        } else {
            await refresh()
            if stage == .rules { choosingMedia = true }
        }
    }

    func previewVideos() async -> Bool {
        guard let album, let source, !busy, videoConsent else { return false }
        let saved = history, network = download, input = fileSource
        busy = true
        readingExport = previewText("Checking local videos…", "Перевіряємо локальні відео…")
        defer { busy = false; readingExport = ""; videoScan = nil }
        let task = Task.detached(priority: .utility) {
            let client = try AlbumClient(saved.address)
            let files: FileVideos?
            let clips: [Clip]
            if let input {
                files = try await FileVideos.scan(input, history: saved, album: album.video)
                clips = files?.clips ?? []
            } else {
                files = nil
                clips = try await AppleVideos.scan(saved.policy, package: source.package)
            }
            let result = try await VideoPreview.check(clips, history: saved, album: album, client: client, network: network)
            return (result, files)
        }
        videoScan = task
        do {
            (videos, fileVideos) = try await task.value
            return true
        } catch {
            if !(error is CancellationError) { message = error.localizedDescription }
            return false
        }
    }
}

struct VideoRules: View {
    @ObservedObject var model: Wizard

    var body: some View {
        Text(previewText("What to import", "Що імпортувати")).font(.title2.bold())
        Picker(previewText("What to import", "Що імпортувати"), selection: Binding(
            get: { model.policy.media ?? .photos },
            set: { choice in
                let wasOnly = model.videoOnly
                model.policy.media = choice
                model.videoConsent = false
                model.videos = nil
                if wasOnly != model.videoOnly && !model.choosingMedia {
                    model.choosingMedia = true
                    model.album = nil
                    model.issues = []
                    model.library = Catalog(people: [], shots: [])
                    model.policy.indexAvailable = true
                }
            })) {
            Text(previewText("Photos only", "Лише фото")).tag(MediaChoice.photos)
            Text(previewText("Videos only", "Лише відео")).tag(MediaChoice.videos)
            Text(previewText("Photos and videos", "Фото й відео")).tag(MediaChoice.both)
        }.pickerStyle(.segmented).labelsHidden().disabled(model.history.unfinished)
        if model.choosingMedia {
            Text(previewText("For a second pass, choose Videos only. This skips the photo scan, including edited photos.",
                             "Для повторного імпорту виберіть «Лише відео». Фото, зокрема відредаговані, не перевірятимуться."))
        } else if model.wantsVideos {
            if model.videoOnly {
                ImportDates(model: model)
                if model.fileSource == nil {
                    Toggle(previewText("Allow iCloud downloads after Start", "Дозволити завантаження з iCloud після початку"), isOn: $model.download)
                }
                if model.fileSource?.isPhotoFolder != true {
                    Toggle(previewText("Favorites only", "Лише улюблені"), isOn: $model.policy.favoritesOnly)
                }
                Picker(previewText("People per video", "Людей на відео"), selection: $model.policy.minimum) {
                    Text(previewText("At least one", "Принаймні одна")).tag(1)
                    Text(previewText("At least two", "Принаймні дві")).tag(2)
                }
                AlbumConnection(model: model)
            }
            if model.history.unfinished {
                Text(previewText("Finish the photo import before adding videos.", "Завершіть імпорт фото перед додаванням відео."))
            } else if model.videoEnabled {
                Toggle(previewText("Include videos longer than 10 minutes", "Додати відео довші за 10 хвилин"),
                       isOn: Binding(get: { model.policy.longVideos == true }, set: { model.policy.longVideos = $0 }))
                Text(previewText("Photo name rules cannot filter videos on this Mac. The album checks videos privately. Review the date range before sharing.",
                                 "Правила імен для фото не фільтрують відео на цьому Mac. Альбом перевірить відео приватно. Перегляньте період перед надсиланням."))
                Text(model.policy.minimum > 1
                     ? previewText("These videos wait in the album until an administrator names two people in them, in People & pets under “Faces in videos”. An administrator can also add them by hand in “Videos to check”: choose “Show them”.",
                                   "Ці відео чекатимуть в альбомі, доки адміністратор не назве на них двох людей: «Люди й тварини», розділ «Обличчя у відео». Адміністратор може й додати їх вручну в розділі «Відео для перевірки»: натисніть «Показати їх».")
                     : previewText("Videos then wait in the album under “Videos to check”. An administrator adds them there.",
                                   "Потім відео чекатимуть в альбомі в розділі «Відео для перевірки». Їх додає там адміністратор."))
                Toggle(previewText("I’ve checked which videos may be sent", "Я перевірив, які відео можна надсилати"), isOn: $model.videoConsent)
            } else {
                Text(model.album?.videoUnavailable ?? previewText(
                    "Connect to an album that supports these video rules. Until then, only photos can be sent.",
                    "Під’єднайте альбом із підтримкою цих правил для відео. До того часу можна надіслати лише фото."))
            }
        }
    }
}

struct VideoSummary: View {
    let preview: VideoPreview
    var files: FileVideos? = nil

    func size(_ clips: [Clip]) -> String {
        let bytes = clips.compactMap(\.bytes)
        let total = ByteCountFormatter.string(fromByteCount: Int64(bytes.reduce(0,+)), countStyle: .file)
        return bytes.count == clips.count ? total : total + previewText(" + unknown sizes", " + невідомі розміри")
    }

    var body: some View {
        let items = preview.ready
        let cloud = preview.cloud
        let minutes = Int(ceil(items.reduce(0) { $0 + ($1.seconds ?? 0) } / 60))
        let noLength = preview.noLength, more = items.contains { $0.seconds == nil } ? "+" : ""
        let free = ByteCountFormatter.string(fromByteCount: Int64(preview.limits.freeBytes), countStyle: .file)
        VStack(alignment: .leading, spacing: 8) {
            Text(previewText("Video preview", "Перегляд відео")).font(.title2.bold())
            Text(previewText("Selected: \(items.count) · \(minutes)\(more) min · estimated \(size(items))",
                             "Вибрано: \(items.count) · \(minutes)\(more) хв · орієнтовно \(size(items))"))
            Text(previewText("Already handled: \(preview.known) · Over 10 minutes: \(preview.long)",
                             "Уже опрацьовано: \(preview.known) · Понад 10 хвилин: \(preview.long)"))
            if preview.refused > 0 {
                Text(previewText("Previously refused: \(preview.refused)", "Раніше відхилено: \(preview.refused)"))
            }
            if !noLength.isEmpty {
                Text(previewText("Length not known: \(noLength.count), together \(size(noLength)). To send them, include videos longer than 10 minutes.",
                                 "Тривалість невідома: \(noLength.count), разом \(size(noLength)). Щоб надіслати їх, додайте відео довші за 10 хвилин."))
            }
            if preview.undated > 0 {
                Text(previewText("Videos left out, because they have no date and you chose a period: \(preview.undated)",
                                 "Відео, які не додано, бо вони не мають дати, а ви вибрали період: \(preview.undated)"))
            }
            if let files, files.tooLarge > 0 {
                Text(previewText("Videos left out, because they are larger than 4 GB: \(files.tooLarge)",
                                 "Відео, які не додано, бо вони більші за 4 ГБ: \(files.tooLarge)"))
            }
            if let files, files.withoutDetails > 0 {
                Text(previewText("Videos left out, because Google sent no details: \(files.withoutDetails)",
                                 "Відео, які не додано, бо Google не надіслав даних про них: \(files.withoutDetails)"))
            }
            if let files, files.unreadable > 0 {
                Text(previewText("Videos left out, because they cannot be read: \(files.unreadable)",
                                 "Відео, які не додано, бо їх не вдалося прочитати: \(files.unreadable)"))
            }
            let formats = preview.otherFormats.merging(files?.otherFormats ?? [:], uniquingKeysWith: +)
            if !formats.isEmpty {
                let count = formats.values.reduce(0,+), names = formats.keys.sorted().joined(separator: ", ").uppercased()
                Text(previewText("Videos left out, because the album does not take this format yet: \(count) (\(names))",
                                 "Відео, які не додано, бо альбом ще не приймає цього формату: \(count) (\(names))"))
            }
            Text(previewText("iCloud: \(cloud.count) · \(size(cloud)) · Skipped offline: \(preview.unavailable)",
                             "iCloud: \(cloud.count) · \(size(cloud)) · Пропущено без мережі: \(preview.unavailable)"))
            if preview.unknownAvailability > 0 {
                Text(previewText("Availability unknown: \(preview.unknownAvailability)", "Доступність невідома: \(preview.unknownAvailability)"))
            }
            Text(previewText("Available on album: \(free)", "Вільно в альбомі: \(free)"))
            if preview.estimatedBytes > preview.limits.freeBytes {
                Text(previewText("Space may run out. Try a shorter date range.", "Може забракнути місця. Скоротіть період.")).foregroundStyle(.orange)
            }
            Text(previewText("No media sent. Start sends photos first, then the current versions of videos, one at a time.",
                             "Медіафайли не надіслано. Спочатку буде надіслано фото, а тоді поточні версії відео по одному."))
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
