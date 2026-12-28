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
        (!videoOnly && (!toSend.isEmpty || (search?.sends ?? 0) > 0)) || (videoEnabled && !reviewedClips.isEmpty)
    }

    func chooseMedia() async {
        guard choosingMedia, mediaImport, !busy else { return }
        await openMedia()
    }

    /// People comes right after the library, with the choice of photos and videos on top. Videos only reads no photos and
    /// has nobody to choose, so there the same choice stands on top of the dates and the album.
    func openMedia() async {
        guard mediaImport, !busy else { return }
        choosingMedia = false
        stage = videoOnly ? .rules : .people
        if videoOnly { reviewed = true; return }
        let before = libraryRead
        if let fileSource, let source { await readExport(fileSource, at: source.package) }
        else { await refresh() }
        choosingMedia = libraryRead == before
    }

    /// True when the photos have to be read now.
    func setMedia(_ choice: MediaChoice) -> Bool {
        guard !busy, !history.unfinished else { return false }
        let wasOnly = videoOnly
        policy.media = choice
        videos = nil
        let turned = wasOnly != videoOnly
        if turned {
            choosingMedia = false
            reviewed = videoOnly
            fileVideos = nil
            clearComparison()
            repeatCheck = TakeoutRepeat()
            issues = []
            library = Catalog(people: [], shots: [])
            policy.indexAvailable = true
            if videoOnly { stage = .rules }
        }
        proposeDates()
        return turned && !videoOnly
    }
}

/// On top of People, before anything that depends on it.
struct MediaPicker: View {
    @ObservedObject var model: Wizard

    var body: some View {
        Picker(previewText("What to import", "Що імпортувати"), selection: Binding(
            get: { model.policy.media ?? .photos },
            set: { if model.setMedia($0) { Task { await model.openMedia() } } })) {
            Text(previewText("Photos only", "Лише фото")).tag(MediaChoice.photos)
            Text(previewText("Videos only", "Лише відео")).tag(MediaChoice.videos)
            Text(previewText("Photos and videos", "Фото й відео")).tag(MediaChoice.both)
        }.pickerStyle(.segmented).disabled(model.history.unfinished)
        if model.choosingMedia {
            Text(previewText("The photos were not read. Press Continue to try again, or choose Videos only.",
                             "Фото не прочитано. Натисніть «Далі», щоб повторити, або виберіть «Лише відео»."))
        } else if model.videoOnly {
            Text(previewText("The photos on this Mac are not read, and names do not filter videos.",
                             "Фото на цьому Mac не читаються, а імена не фільтрують відео."))
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct VideoRules: View {
    var compact = false
    @ObservedObject var model: Wizard

    var body: some View {
        if model.wantsVideos {
            if !model.videoOnly { Text(previewText("Videos", "Відео")).font(.title2.bold()) }
            if model.videoOnly {
                if !compact { ImportDates(model: model) }
                if model.fileSource == nil {
                    Toggle(previewText("Allow iCloud downloads after Start", "Дозволити завантаження з iCloud після початку"), isOn: $model.download)
                }
                if model.fileSource?.isPhotoFolder != true {
                    Toggle(previewText("Favorites only", "Лише улюблені"), isOn: $model.policy.favoritesOnly)
                }
                Picker(previewText("People per video", "Людей на відео"), selection: $model.policy.minimum) {
                    Text(previewText("At least one", "Принаймні одна")).tag(1)
                    Text(previewText("At least two", "Принаймні дві")).tag(2)
                }.id("video-people")
                if !compact { AlbumConnection(model: model) }
            }
            if model.videoEnabled && !model.history.unfinished {
                Toggle(previewText("Include videos longer than 10 minutes", "Додати відео довші за 10 хвилин"),
                       isOn: Binding(get: { model.policy.longVideos == true }, set: { model.policy.longVideos = $0 }))
                Text(model.album?.video?.keepOut == true
                     ? model.policy.minimum > 1
                     ? previewText("The album can add a video by itself when it is sure of two people of your family in it. The others wait until an administrator names two people in them, in Recognition → People under “Faces in videos”, or adds them by hand in “Videos to check”: choose “Show them”.",
                                   "Альбом може сам додати відео, коли впевнено впізнає на ньому двох людей із вашої родини. Решта чекатиме, доки адміністратор не назве на них двох людей: «Розпізнавання» → «Люди», розділ «Обличчя у відео», або не додасть їх вручну в розділі «Відео для перевірки»: натисніть «Показати їх».")
                     : previewText("The album can add a video by itself when it is sure of somebody of your family in it. The others wait in the album under “Videos to check”. An administrator adds them there.",
                                   "Альбом може сам додати відео, коли впевнено впізнає на ньому когось із вашої родини. Решта чекатиме в альбомі в розділі «Відео для перевірки». Їх додає там адміністратор.")
                     : model.policy.minimum > 1
                     ? previewText("These videos wait in the album until an administrator names two people in them, in Recognition → People under “Faces in videos”. An administrator can also add them by hand in “Videos to check”: choose “Show them”.",
                                   "Ці відео чекатимуть в альбомі, доки адміністратор не назве на них двох людей: «Розпізнавання» → «Люди», розділ «Обличчя у відео». Адміністратор може й додати їх вручну в розділі «Відео для перевірки»: натисніть «Показати їх».")
                     : previewText("Videos then wait in the album under “Videos to check”. An administrator adds them there.",
                                   "Потім відео чекатимуть в альбомі в розділі «Відео для перевірки». Їх додає там адміністратор."))
            } else if !model.videoOnly || model.album != nil || model.history.unfinished {
                Text(model.videoStep.note + (model.videoOnly || model.history.unfinished ? "" : " " + previewText(
                    "Until then, only photos can be sent.", "До того часу можна надіслати лише фото."))).id("video-note")
            }
        }
        if model.plainFolder && !model.videoOnly && !model.choosingMedia {
            Text(previewText("All subfolders are included. People you keep out of other libraries are not left out here. Is something in it that should stay out? Move it to another folder and start over.",
                             "Вкладені папки також включено. Люди, яких ви виключили в інших медіатеках, тут не виключаються. Якщо щось не має потрапити в альбом, перемістіть це в іншу папку й почніть спочатку."))
            Toggle(previewText("I checked this folder and its subfolders", "Я перевірив папку й вкладені папки"), isOn: $model.reviewed)
                .id("folder-check")
        }
    }
}

/// Said before anything is sent, so it has to be true for the album at the other end: only a newer one adds videos by itself.
func videosGoTo(_ count: Int, albumAdds: Bool) -> String {
    albumAdds
        ? previewText("All \(count) videos go to the album, also those of people you leave out. It adds a video by itself only when it is sure of somebody of your family in it. Your family does not see the others before an administrator adds them.",
                      "До альбому потраплять усі відео (\(count)), також із людьми, яких ви не вибрали. Сам альбом додає відео, лише коли впевнено впізнає на ньому когось із вашої родини. Решту родина не побачить, доки їх не додасть адміністратор.")
        : previewText("People rules do not apply to videos: all \(count) go to the album. Your family does not see them before an administrator adds them there.",
                      "Правила для людей не діють на відео: до альбому потраплять усі \(count). Родина не побачить їх, доки адміністратор не додасть їх.")
}

struct VideoSummary: View {
    let preview: VideoPreview
    var files: FileVideos? = nil
    var model: Wizard? = nil

    func size(_ clips: [Clip]) -> String {
        let bytes = clips.compactMap(\.bytes)
        let total = ByteCountFormatter.string(fromByteCount: Int64(bytes.reduce(0,+)), countStyle: .file)
        return bytes.count == clips.count ? total : total + previewText(" + unknown sizes", " + невідомі розміри")
    }

    var body: some View {
        let items = model?.reviewedClips ?? preview.ready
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
            if !items.isEmpty {
                Label(videosGoTo(items.count, albumAdds: preview.limits.keepOut == true),
                      systemImage: "info.circle").bold().fixedSize(horizontal: false, vertical: true)
            }
            if let model { VideoAppChoice(model: model, preview: preview) }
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

#if WIZARD_CHECKS
extension WizardChecks {
    /// One page for the choice of media and the people. Switching never leaves an old list, and a failed reading keeps the choice open.
    @MainActor static func checkMediaChoice(_ base: URL) async throws {
        let w = Wizard(), folder = base.appendingPathComponent("Media choice")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        w.source = SourceLibrary(package: base.appendingPathComponent("Missing.photoslibrary"))
        w.policy.media = .both
        await w.openMedia()
        precondition(w.stage == .people && w.choosingMedia && w.message != nil && w.canAdvance, "A failed reading must offer another try")
        w.message = nil
        precondition(!w.setMedia(.photos) && w.choosingMedia, "Still nothing was read")
        precondition(!w.setMedia(.videos) && w.videoOnly && !w.choosingMedia && w.reviewed)
        precondition(w.stage == .rules && w.videoHint == .address, "No page with nothing to choose")
        precondition(w.setMedia(.both) && !w.reviewed && !w.canAdvance, "Photos have to be read first")
        await w.openMedia()
        precondition(w.choosingMedia && w.stage == .people)
        // A list that was read stays when only the videos are added or left out.
        w.acceptScan(Catalog(people: [Person(id: "a", name: "A")], shots: [Shot(id: "one", cards: ["a"])]))
        w.choosingMedia = false
        w.policy.rules["a"] = .include
        precondition(!w.setMedia(.photos) && w.library.people.count == 1 && w.canAdvance)
        precondition(!w.setMedia(.both) && w.library.people.count == 1)
        precondition(!w.setMedia(.videos) && w.stage == .rules && w.library.people.isEmpty && w.policy.rules["a"] == .include)
        try await checkLibraryButton(folder)
        // The number on People says which days it counts.
        w.policy.startDate = nil
        w.policy.endDate = nil
        precondition(w.chosenDays.isEmpty)
        w.policy.startDate = Date(timeIntervalSince1970: 1_700_000_000)
        precondition(w.chosenDays.contains("2023"))
    }

    /// “Use this library” is still busy with finding the library when it goes on to People. It must get there.
    @MainActor static func checkLibraryButton(_ base: URL) async throws {
        let package = base.appendingPathComponent("Pressed.photoslibrary")
        try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
        for choice in [MediaChoice.both, .videos] {
            let root = base.appendingPathComponent("pressed \(choice)"), store = try HistoryFile(package: package, root: root)
            var saved = History()
            saved.policy.media = choice
            try store.save(saved)
            let w = Wizard()
            w.busy = true
            await w.openLibrary(at: package, root: root)
            precondition(w.stage == (choice == .videos ? .rules : .people), "The button must lead to the next page")
            precondition(!w.busy, "The next page must not start blocked")
            precondition(choice == .videos || w.choosingMedia && w.message != nil, "An unreadable library must say so")
        }
    }
}
#endif
