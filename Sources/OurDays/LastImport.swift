import AlbumCore
import SwiftUI

// Where the next import begins, so that a family does not look through old photos again.
extension Wizard {
    /// What Start will send. Without support for videos in the album, only photos go there.
    private var datedMedia: MediaChoice {
        guard wantsVideos else { return .photos }
        if videoOnly { return .videos }
        return album == nil || album?.video?.supported == true ? .both : .photos
    }

    var proposedStart: Date? { demo ? nil : history.nextStart(for: datedMedia) }

    /// Called whenever the library, the album or the kind of files changes. What the person chose for this import stays.
    func proposeDates() {
        guard !demo, !datesChosen, !history.unfinished else { return }
        policy.propose(proposedStart)
    }

    /// Only for Apple Photos, where names come later. Nobody names a photo in an export or a folder.
    var latePhotos: LatePhotos? {
        guard !demo, !videoOnly, fileSource == nil, source?.takeout == nil, !plan.paused,
              let day = proposedStart, policy.startDate == day else { return nil }
        return history.latePhotos(in: library.shots, before: day, policy: policy)
    }

    func includeLatePhotos() {
        guard let late = latePhotos else { return }
        datesChosen = true
        policy.beginEarlier(late.start)
    }

    func chooseDates(start: Date?, end: Date?) {
        datesChosen = true
        policy.chooseDates(start: start, end: end)
    }

    /// What the import that starts now covers.
    var importRun: ImportRun {
        let export = fileSource != nil || source?.takeout != nil
        var newest: Date?
        if export, let libraryRead {
            let photos = videoOnly ? [] : library.shots.compactMap(\.date), clips = fileVideos?.clips.compactMap(\.taken) ?? []
            newest = (photos + clips).filter { $0 <= libraryRead }.max()
        }
        let media: MediaChoice = videoOnly ? .videos : videoEnabled && videos != nil ? .both : .photos
        return ImportRun(read: libraryRead.map { LocalDay.text($0) }, newest: newest.map { LocalDay.text($0) }, export: export,
                         start: policy.startDate.map { LocalDay.text($0) }, end: policy.endDate.map { LocalDay.text($0) },
                         media: media, rules: policy.rules, videosLeftOut: (videos?.unavailable ?? 0) > 0, videosDone: videos?.ready.isEmpty == true)
    }

    /// Why the range is already set, and what it leaves out. Empty when the person chose another first day.
    var dateNotes: [String] {
        guard let day = proposedStart, policy.startDate == day else { return [] }
        let date = day.formatted(date: .long, time: .omitted)
        if let old = history.continued {
            let begins = previewText("The import goes on from your other computer and begins 30 days before its last one. Photos and videos that the album has are not sent twice.",
                                     "Імпорт продовжує роботу іншого комп’ютера й починається за 30 днів до його останнього імпорту. Те, що вже є в альбомі, не надсилатиметься двічі.")
            guard datedMedia != .videos, old.leavesOut(policy) else { return [begins] }
            return [begins, previewText("Now you chose somebody whose photos the other computer left out. To add their older photos too, choose “Everything”.",
                                        "Тепер ви вибрали людей, чиї фото той комп’ютер не надсилав. Щоб додати і їхні старіші фото, виберіть «Усі дати».")]
        }
        let first: String
        switch datedMedia {
        case .photos:
            first = previewText("Your last import went up to \(date). Photos that the album has are not sent twice. Choose an earlier date if older photos came to this computer later.",
                                "Минулого разу ви імпортували фото до \(date) включно. Фото, які вже є в альбомі, не надсилатимуться двічі. Виберіть ранішу дату, якщо старіші фото з’явилися на цьому комп’ютері пізніше.")
        case .videos:
            first = previewText("Your last import of videos went up to \(date). Videos that the album has are not sent twice. Choose an earlier date if older videos came to this computer later.",
                                "Минулого разу ви імпортували відео до \(date) включно. Відео, які вже є в альбомі, не надсилатимуться двічі. Виберіть ранішу дату, якщо старіші відео з’явилися на цьому комп’ютері пізніше.")
        case .both:
            first = previewText("Your last import went up to \(date). Photos and videos that the album has are not sent twice. Choose an earlier date if older ones came to this computer later.",
                                "Минулого разу ви імпортували фото й відео до \(date) включно. Те, що вже є в альбомі, не надсилатиметься двічі. Виберіть ранішу дату, якщо старіші файли з’явилися на цьому комп’ютері пізніше.")
        }
        guard datedMedia != .videos, history.importedDays().allowsMore(policy.rules) else { return [first] }
        return [first, previewText("Since then you allowed photos of more people. To add their older photos too, choose “Everything”.",
                                   "Відтоді ви дозволили фото більшої кількості людей. Щоб додати і їхні старіші фото, виберіть «Усі дати».")]
    }
}

#if WIZARD_CHECKS
extension Wizard {
    /// The range that Rules begins with, for each kind of files, and what a choice of the person changes.
    static func checkImportDates(_ base: URL) throws {
        let package = base.appendingPathComponent("Dates.photoslibrary")
        try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
        let store = try HistoryFile(package: package, root: base.appendingPathComponent("dates"))
        func info(_ id: String, video: Bool = true) throws -> AlbumInfo {
            let limits = #","video":{"version":1,"formats":["mov"],"maxBytes":1024,"maxBatch":1,"chunkBytes":8,"freeBytes":1024}"#
            return try JSONDecoder().decode(AlbumInfo.self, from: Data(#"{"contract":2,"members":[],"album":"Example","albumId":"\#(id)","generation":1\#(video ? limits : "")}"#.utf8))
        }
        func day(_ text: String) -> Date { LocalDay.date(text)! }
        let address = "http://127.0.0.1:8770/"
        let own = day("2020-01-01"), end = day("2020-12-31")
        var saved = try store.load()
        try saved.connect(address, album: info("one"))
        saved.policy.rules = ["a": .include]
        saved.policy.media = .photos
        saved.policy.startDate = own
        saved.policy.endDate = end
        try store.save(saved)

        func open() throws -> Wizard {
            let wizard = Wizard()
            wizard.store = store
            wizard.history = try store.load()
            wizard.policy = wizard.history.policy
            wizard.source = SourceLibrary(package: package)
            wizard.proposeDates()
            return wizard
        }
        func finish(_ wizard: Wizard, read: String, _ result: TransferProgress = TransferProgress()) throws {
            wizard.libraryRead = day(read).addingTimeInterval(7200)
            wizard.history.policy = wizard.policy
            try store.save(wizard.history)
            _ = try store.begin(wizard.importRun, expected: wizard.history)
            try store.finish(result)
        }

        // Nothing is known, so the choice from before stays. This import covers one old year and says so.
        var w = try open()
        precondition(w.policy.startDate == own && w.policy.endDate == end && w.dateNotes.isEmpty)
        w.chooseDates(start: nil, end: nil)
        w.proposeDates()
        precondition(w.policy.startDate == nil && w.policy.endDate == nil)
        w.chooseDates(start: own, end: nil)
        try finish(w, read: "2025-12-15")

        // The day of that import, without an end. For videos nothing is known: the person's own range is back, not the proposed one.
        w = try open()
        precondition(w.policy.startDate == day("2025-12-15") && w.policy.endDate == nil && w.dateNotes.count == 1)
        for media in [MediaChoice.videos, .both] {
            w.policy.media = media
            w.proposeDates()
            precondition(w.policy.startDate == own && w.dateNotes.isEmpty, "\(media)")
        }
        // An album that takes no videos gets photos only, so their day counts.
        w.album = try info("one", video: false)
        w.proposeDates()
        precondition(w.policy.startDate == day("2025-12-15"))

        // Saved with a proposal and opened again: the person's own range is still known.
        w.history.policy = w.policy
        try store.save(w.history)
        w = try open()
        w.policy.media = .videos
        w.proposeDates()
        precondition(w.policy.startDate == own)

        // Somebody new is allowed: older photos need Everything. Somebody new to keep out changes nothing. Videos have no names.
        w.policy.media = .photos
        w.proposeDates()
        w.policy.rules["b"] = .exclude
        precondition(w.dateNotes.count == 1)
        w.policy.rules["b"] = .include
        precondition(w.dateNotes.count == 2)

        // What the person chooses holds for this import, also after another look at the album, and ends with it.
        w.chooseDates(start: nil, end: nil)
        w.proposeDates()
        precondition(w.policy.startDate == nil && w.dateNotes.isEmpty)
        try finish(w, read: "2025-12-20")
        w = try open()
        precondition(w.policy.startDate == day("2025-12-20") && w.dateNotes.count == 1)

        // A failed photo keeps the day. A video in iCloud that cannot be sent keeps the day of the videos.
        var failed = TransferProgress()
        failed.failed = 1
        try finish(w, read: "2025-12-22", failed)
        w = try open()
        precondition(w.policy.startDate == day("2025-12-20"))

        // Photos found a name after the last import. The button goes back for them once, and the kept day goes on as before.
        w.library.shots = [("late", "2025-12-10"), ("too-old", "2025-11-19"), ("new", "2025-12-21")].map { id, text in
            var shot = Shot(id: id, cards: ["a"])
            shot.date = day(text)
            shot.revision = day(text)
            return shot
        }
        w.library.people = ["a", "b"].map { Person(id: $0, name: "Example \($0)") }
        w.plan = w.policy.plan(w.library)
        precondition(w.latePhotos?.count == 1 && w.latePhotos?.start == day("2025-11-20"))
        w.fileSource = .photos(package)
        precondition(w.latePhotos == nil, "Nobody names a photo in an export")
        w.fileSource = nil
        w.policy.media = .videos
        precondition(w.latePhotos == nil, "Videos have no names")
        w.policy.media = .photos
        w.includeLatePhotos()
        w.proposeDates()
        precondition(w.policy.startDate == day("2025-11-20") && w.latePhotos == nil && w.dateNotes.isEmpty)
        try finish(w, read: "2025-12-21")
        w = try open()
        precondition(w.policy.startDate == day("2025-12-21"), "Only for one import")
        w.policy.media = .videos
        w.proposeDates()
        precondition(w.policy.startDate == nil, "The person's own range is still known")
        w.policy.media = .photos
        w.proposeDates()

        // An export ends with its newest photo. A camera with a wrong clock does not count.
        w.fileSource = .photos(package)
        w.libraryRead = day("2025-12-24")
        w.library.shots = ["2025-12-21", "2031-01-01"].enumerated().map { index, text in
            var shot = Shot(id: "\(index)", cards: [])
            shot.date = day(text)
            return shot
        }
        precondition(w.importRun.reach == "2025-12-21")
        w.library.shots = []
        precondition(w.importRun.reach == nil)
        precondition(!w.importRun.videosDone, "Nobody has looked for videos")

        // Another album has days of its own, and the range that the person chose comes back there.
        try w.history.connect(address, album: info("two"))
        w.policy = w.history.policy
        w.datesChosen = false
        w.proposeDates()
        precondition(w.policy.startDate == nil && w.dateNotes.isEmpty)
        w.reset()
        precondition(!w.datesChosen && w.libraryRead == nil && w.policy.startDate == nil)
        print("The next import begins at the day of the last one, for photos, videos, exports and each album")
    }
}
#endif
