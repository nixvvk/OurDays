import AlbumCore
import SwiftUI

/// What Start knows about somebody whose computer is connected, from the history file alone: no Keychain, no network, no photos.
struct Returning: Equatable, Sendable {
    let name: String
    let media: MediaChoice
    let photos, videos: Date?
    let unfinished: Bool
    let library: String
    let albumID: String?
    let generation: Int?
    var searchOn: Bool?

    init?(_ history: History?) {
        guard let history, let person = history.sendsFor else { return nil }
        name = person.name
        media = history.policy.media ?? .photos
        photos = media == .videos ? nil : history.nextStart(for: .photos)
        videos = media == .photos ? nil : history.nextStart(for: .videos)
        unfinished = history.unfinished
        library = history.library
        albumID = history.albumId
        generation = history.generation
        if !unfinished && media != .videos && (history.repeatPhotos || history.search?.on != nil || history.policy.includeUnlabelled == true) {
            searchOn = history.searchByDefault
        }
    }

    var title: String { previewText("Sending for \(name)", "Від імені: \(name)") }

    static var resume: String { previewText("Resume import", "Продовжити імпорт") }

    var action: String {
        if unfinished { return previewText("Review unfinished import", "Переглянути незавершений імпорт") }
        switch media {
        case .both: return previewText("Look for new photos and videos", "Знайти нові фото й відео")
        case .videos: return previewText("Look for new videos", "Знайти нові відео")
        case .photos: return previewText("Look for new photos", "Знайти нові фото")
        }
    }

    var state: String {
        func day(_ date: Date) -> String { date.formatted(date: .long, time: .omitted) }
        if unfinished { return previewText("Check your unfinished import before looking for new items.", "Перед пошуком нових матеріалів перевірте незавершений імпорт.") }
        let known: String
        switch (photos, videos) {
        case let (photos?, videos?) where photos == videos:
            known = previewText("Your photos and videos are in the album up to \(day(photos)).", "Ваші фото й відео є в альбомі до \(day(photos)) включно.")
        case let (photos?, videos?):
            known = previewText("Your photos are in the album up to \(day(photos)), your videos up to \(day(videos)).",
                                "Ваші фото є в альбомі до \(day(photos)) включно, відео — до \(day(videos)) включно.")
        case let (photos?, nil): known = previewText("Your photos are in the album up to \(day(photos)).", "Ваші фото є в альбомі до \(day(photos)) включно.")
        case let (nil, videos?): known = previewText("Your videos are in the album up to \(day(videos)).", "Ваші відео є в альбомі до \(day(videos)) включно.")
        default: return previewText("This computer is connected. Nothing has been imported from this computer yet.", "Цей комп’ютер під’єднано. Із цього комп’ютера ще нічого не імпортовано.")
        }
        return known + " " + previewText("The import goes on from there.", "Імпорт продовжиться звідти.")
    }
}

extension Wizard {
    /// Start asks this for the library that it shows. Everybody else sees the page of always.
    func greet(_ package: URL, root: URL? = nil) async {
        let found = await Task.detached(priority: .userInitiated) { Returning(HistoryFile.kept(for: package, root: root)) }.value
        guard stage == .start, !Task.isCancelled else { return }
        greeting = found
    }

    var showsGreeting: Bool { stage == .start && greeting != nil && !otherLibrary }

    /// One button: read the library, open the album and show what is new.
    func lookForNew() async {
        guard !busy, !looking else { return }
        looking = true
        defer { looking = false }
        let choice = greeting
        await connect()
        guard source != nil, videoOnly || (libraryRead != nil && !choosingMedia) else { return }
        await goOnLooking(choice: choice) { await self.connectAlbum() }
    }

    /// People only when there is a reason: somebody new, a card that changed, rules for another album, or nobody was looked at yet.
    func goOnLooking(choice: Returning? = nil, open: () async -> Void) async {
        returning = true
        download = history.downloads ?? false
        guard videoOnly || (issues.isEmpty && !plan.paused) else { return }
        let before = (history.albumId, history.generation)
        await open()
        guard before == (history.albumId, history.generation) else { return }
        if let choice, let enabled = choice.searchOn {
            guard choice.library == history.library, choice.albumID == history.albumId,
                  choice.generation == history.generation else { stage = .rules; return }
            if enabled != maySearchDuringCheck { setSearchBeforeCheck(enabled) }
        }
        if !videoOnly {
            newcomers = history.peopleUnseen ? [] : history.newPeople(in: library)
            guard newcomers.isEmpty, !history.peopleUnseen, canAdvance else { return }
        }
        await showNew()
    }

    /// From People back to the preview, once everybody there was looked at.
    func continueFromPeople() async {
        guard returning, stage == .people, canAdvance else { return }
        if let album {
            for card in selectedCards where policy.aliases[card.id] == nil { policy.aliases[card.id] = album.match(card, previous: nil) }
        }
        await showNew()
    }

    /// The preview, or Rules when something there needs an answer first.
    private func showNew() async {
        reviewed = true
        if album != nil, code.library == nil, allowed, memberProblem == nil {
            if maySearchDuringCheck && !history.unfinished {
                stage = .rules
                await checkSelection()
            } else { await preview() }
        }
        if stage != .preview { stage = .rules }
    }

    var newPhotos: [Shot] { videoOnly ? [] : history.unsent(reviewedPhotos) }
    var newVideos: Int { reviewedClips.count }
    /// Only when this is known for all files that were asked for.
    var nothingNew: Bool {
        returning && stage == .preview && !history.unfinished && !scanningPets && reviewCandidates.isEmpty && (videos?.ready.isEmpty ?? true) && (search?.sends ?? 0) == 0
            && search?.isRunning != true && search?.state != .checking && videoCheck == nil
    }

    var possibleMatchesOnly: Bool {
        guard let search, search.isOn, !search.unsure.isEmpty else { return false }
        return nothingNew
    }

    var newTitle: String {
        let photos = newPhotos.count + (search?.sends ?? 0), clips = newVideos
        if history.unfinished { return previewText("Your unfinished import", "Незавершений імпорт") }
        if possibleMatchesOnly { return previewText("Review possible matches", "Перевірте можливі збіги") }
        if photos + clips == 0, search?.isRunning == true || search?.state == .checking || videoCheck != nil { return previewText("No new photos so far.", "Поки що нових фото немає.") }
        if search?.sure.isEmpty == false && photos + clips == 0 { return previewText("No items selected", "Нічого не вибрано") }
        if photos + clips == 0 { return previewText("Nothing new.", "Нічого нового.") }
        let photoText = previewText(photos == 1 ? "1 new photo" : "\(photos.formatted()) new photos", "Нові фото: \(photos.formatted())")
        let videoText = previewText(clips == 1 ? "1 new video" : "\(clips.formatted()) new videos", "Нові відео: \(clips.formatted())")
        if clips == 0 { return photoText }
        return photos == 0 ? videoText : photoText + previewText(" and ", " · ") + videoText
    }

    var newDetail: String {
        if history.processingOnAlbum {
            return previewText("The album has your files. Choose Check import progress above.",
                               "Альбом отримав файли. Натисніть «Перевірити стан імпорту» вгорі.")
        }
        if history.unfinished {
            return previewText("Choose Resume import to continue with the saved selection. Check for new items afterward.",
                               "Натисніть «Продовжити імпорт», щоб надіслати збережений вибір. Потім перевірте нові матеріали.")
        }
        if possibleMatchesOnly || (nothingNew && search?.sure.isEmpty == false) {
            return previewText("Review the marked photos above, or choose Done to leave them out.",
                               "Перегляньте позначені фото вгорі або натисніть «Готово», щоб пропустити їх.")
        }
        guard let start = policy.startDate else {
            return nothingNew ? previewText("This computer has already sent everything that your rules let through.", "Цей комп’ютер уже надіслав усе, що дозволяють ваші правила.")
                : previewText("From all dates.", "За всі дати.")
        }
        if let search, search.whole, search.sends > 0 {
            return previewText("With the same rules as last time. Photos without names are from the whole library.", "За тими самими правилами, що й минулого разу. Фото без імен — з усієї медіатеки.")
        }
        let day = start.formatted(date: .long, time: .omitted)
        let nothing = videoOnly ? previewText("There are no new videos for the album since \(day), the day of your last import.", "Від \(day), дня останнього імпорту, немає нових відео для альбому.")
            : videos == nil ? previewText("There are no new photos for the album since \(day), the day of your last import.", "Від \(day), дня останнього імпорту, немає нових фото для альбому.")
            : previewText("There are no new photos or videos for the album since \(day), the day of your last import.", "Від \(day), дня останнього імпорту, немає нових фото чи відео для альбому.")
        return nothingNew ? nothing
            : previewText("Since \(day), with the same rules as last time.", "Від \(day), за тими самими правилами, що й минулого разу.")
    }
}

/// Start for somebody whose computer is connected.
struct GreetingPage: View {
    @ObservedObject var model: Wizard
    let greeting: Returning
    var large = false

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text(greeting.title).importTitle(large)
            Text(greeting.state).foregroundStyle(.secondary)
            controls
        }
        .frame(maxWidth: 704, alignment: .leading).frame(maxWidth: .infinity)
        .tint(wizardAccent)
    }

    @ViewBuilder private var controls: some View {
        if let recent = HistoryFile.recent() {
            Button(previewText("Check last import", "Перевірити останній імпорт")) { model.checkLastImport(recent) }
        }
        if greeting.searchOn != nil {
            SearchChoice(enabled: Binding(get: { model.greeting?.searchOn == true },
                                          set: { model.greeting?.searchOn = $0 }))
        }
        Button(greeting.action) {
            Task { await model.lookForNew() }
        }.buttonStyle(.borderedProminent).controlSize(.large)
        QuietLink(previewText("Choose another library", "Вибрати іншу медіатеку")) { model.otherLibrary = true }
        Text(previewText("Same library and same rules as last time. Review before sending originals.",
                         "Та сама медіатека й ті самі правила, що й минулого разу. Перегляньте вибір перед надсиланням оригіналів."))
            .font(.callout).foregroundStyle(.secondary)
    }
}

/// The preview for somebody who comes back: how many, from which day, and one button to send in the footer.
struct NewPreview<Details: View>: View {
    @ObservedObject var model: Wizard
    @ViewBuilder let details: () -> Details

    var body: some View {
        if model.returning && (model.nothingNew || !model.showsReview) {
            PageTitle(model.newTitle, model.newDetail)
        } else if model.returning {
            Text(model.newDetail).foregroundStyle(.secondary)
        }
        HStack(spacing: 18) {
            if model.returning && !model.videoOnly { QuietLink(previewText("Family", "Родина")) { model.stage = .people } }
            QuietLink(previewText("Import settings", "Параметри імпорту")) { model.stage = .rules }
            if model.scanningPets {
                Text(model.petStatus)
                Button(previewText("Skip search", "Пропустити пошук")) { model.skipPetSearch() }
            }
        }.disabled(model.comparing)
        VideoCheckNote(model: model)
        if model.newVideos > 0 {
            Text(videosGoTo(model.newVideos, albumAdds: model.album?.video?.keepOut == true))
        }
        if let videos = model.videos {
            if videos.unavailable > 0 {
                Text(previewText("Videos that are only in iCloud and stay out: \(videos.unavailable). You can allow the download in Import settings.",
                                 "Відео, які є лише в iCloud і не будуть надіслані: \(videos.unavailable). Завантаження можна дозволити в «Параметрах імпорту»."))
            }
            if model.reviewedClips.reduce(0, { $0 + ($1.bytes ?? 0) }) > videos.limits.freeBytes {
                Text(previewText("Space on the album may run out. Choose a shorter date range in Import settings.", "В альбомі може забракнути місця. Скоротіть період у «Параметрах імпорту».")).foregroundStyle(.orange)
            }
        }
        if let problem = model.memberProblem { Text(problem).foregroundStyle(.orange) }
        if !model.videoOnly {
            if model.returning {
                LatePhotosLine(model: model) {
                    model.includeLatePhotos()
                    model.stage = .rules
                    Task { await model.preview() }
                }
            }
            if model.source?.takeout == nil { FamilySearchBox(model: model) }
            if model.search == nil && model.source?.takeout == nil { DatedLeftOutNote(model: model) }
        }
        if let issue = model.source?.takeout?.transferIssue(for: model.policy) {
            Text(issue.localizedDescription).foregroundStyle(wizardWarning)
        }
        DisclosureGroup(previewText("Details", "Докладніше")) {
            VStack(alignment: .leading, spacing: 16) { details() }.padding(.top, 8)
        }
    }
}

struct PageTitle: View {
    let text, detail: String
    init(_ text: String, _ detail: String) { self.text = text; self.detail = detail }

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            Text(text).font(.system(size: 32, weight: .medium, design: .serif))
            Text(detail).foregroundStyle(wizardMuted).fixedSize(horizontal: false, vertical: true)
        }
    }
}
