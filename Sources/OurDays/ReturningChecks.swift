#if DEBUG
import AlbumCore
import Foundation

/// A made-up person whose computer is connected. No Keychain, no network, no Photos.
@MainActor
struct ConnectedExample {
    let base: URL, package: URL, store: HistoryFile
    let mia = Person(id: "mia", name: "Mia"), alex = Person(id: "alex", name: "Alex"), taylor = Person(id: "taylor", name: "Taylor")

    init(_ base: URL) throws {
        self.base = base
        package = base.appendingPathComponent("Connected.photoslibrary")
        try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
        store = try HistoryFile(package: package, root: base.appendingPathComponent("connected"))
    }

    static func album(codes: Bool = true, nameless: Bool = false) throws -> AlbumInfo {
        try JSONDecoder().decode(AlbumInfo.self, from: Data(#"""
        {"contract":2,"album":"Our Days","albumId":"one","generation":1,"recordsSenders":true\#(codes ? #","people":1"# : "")\#(nameless ? #","unlabelledImport":true,"minimumMembers":true"# : ""),"members":[
        {"id":"mia","kind":"person","name":"Mia","aliases":[]},{"id":"alex","kind":"person","name":"Alex","aliases":[]},
        {"id":"taylor","kind":"person","name":"Taylor","aliases":[]}]}
        """#.utf8))
    }

    static func library(_ text: String) throws -> AlbumLibrary {
        try JSONDecoder().decode(AlbumLibrary.self, from: Data(#"{"source":"apple-photos","library":"old","photos":{"from":null,"to":"\#(text)"},"videos":null,"members":["mia"],"minimum":1}"#.utf8))
    }

    func shot(_ id: String, _ cards: Set<String>, _ text: String) -> Shot {
        var shot = Shot(id: id, cards: cards)
        shot.date = LocalDay.date(text)!.addingTimeInterval(36_000)
        shot.revision = shot.date
        return shot
    }

    /// As the window is after the first import of Mia and Alex, with its first photo sent. `stuck`: another photo did not get through.
    func imported(on text: String, stuck: Bool = false) throws {
        var history = History()
        history.policy.media = .photos
        history.policy.rules = ["mia": .include, "alex": .withOthers]
        history.policy.aliases = ["mia": "mia", "alex": "alex"]
        let album = try Self.album()
        // The first connection takes nothing away.
        try history.connect("http://127.0.0.1:8770/", album: album)
        history.policy.aliases = ["mia": "mia", "alex": "alex"]
        history.send(for: "mia", in: album)
        history.remember(peopleIn: Catalog(people: [mia, alex], shots: []))
        history.record(shot("sent", ["mia"], text), as: .confirmed)
        if stuck { history.record(shot("stuck", ["mia"], text), as: .failed) }
        try store.save(history)
        _ = try store.begin(ImportRun(read: text, media: .photos, rules: history.policy.rules), expected: history)
        var result = TransferProgress()
        result.failed = stuck ? 1 : 0
        try store.finish(result)
    }

    /// The window after "Look for new photos" has read the library, before the album is asked.
    func read(_ people: [Person], _ shots: [Shot]) throws -> Wizard {
        let wizard = Wizard()
        wizard.searching.open = nil
        wizard.store = store
        wizard.history = try store.load()
        wizard.address = wizard.history.address
        wizard.policy = wizard.history.policy
        wizard.source = SourceLibrary(package: package)
        wizard.proposeDates()
        wizard.acceptScan(Catalog(people: people, shots: shots))
        return wizard
    }
}

#if WIZARD_CHECKS
extension WizardChecks {
    @MainActor private static func checkWalkthrough(_ base: URL) async throws {
        let home = try ConnectedExample(base.appendingPathComponent("walkthrough"))
        let album = try ConnectedExample.album()
        let photos = [home.shot("old", ["mia"], "2018-06-08"), home.shot("new", ["mia"], "2025-12-01")]
        let w = Wizard(), entry = ImportEntry(), family = FamilyChoices()
        w.source = SourceLibrary(package: home.package)
        w.store = home.store
        w.libraryRead = Date()
        w.acceptScan(Catalog(people: [home.mia], shots: photos))
        entry.finish(w, photos: true)
        precondition(entry.page == .code && entry.guided)
        w.address = "https://album.example/"
        try w.history.connect(w.address, album: album)
        w.album = album
        w.history.send(for: "mia", in: album)
        entry.connect(w)
        precondition(entry.page == .classic && w.stage == .people)
        family.apply(.family, to: [home.mia], in: w, individual: true)
        precondition(family.blocked(w) == nil)
        w.leavePeople()
        precondition(w.stage == .rules && w.reviewed)
        w.policy.media = .photos
        await w.checkSelection()
        precondition(w.stage == .preview && w.showsReview && w.toSend.count == 2 && w.hasTransfer)
        w.toggleReview(.photo(photos[0]))
        precondition(w.toSend.map(\.id) == ["new"])
        w.toggleReview(.photo(photos[0]))
        precondition(w.toSend.count == 2)
        var saved = try home.store.load()
        saved.policy.media = .both
        precondition(Returning(saved)?.action == previewText("Look for new photos and videos", "Знайти нові фото й відео"))
        saved.policy.media = .photos
        let batch = #"{"id":"overnight","items":[],"received":[],"skipped":[],"unavailable":0}"#
        saved.pending = try JSONDecoder().decode(PendingBatch.self, from: Data(batch.utf8))
        precondition(RestartReceipts.count(saved) == nil)
        let received = #"{"id":"overnight","items":[{"sourceID":"first","id":"a","revision":0,"members":[],"pet":false},{"sourceID":"second","id":"b","revision":0,"members":[],"pet":false}],"received":["a"],"skipped":["b"],"unavailable":1}"#
        saved.pending = try JSONDecoder().decode(PendingBatch.self, from: Data(received.utf8))
        precondition(RestartReceipts.count(saved) == 1)
        var json = try JSONSerialization.jsonObject(with: JSONEncoder().encode(saved)) as! [String: Any]
        json["delivery"] = ["run":"example", "batches":["previous"], "sent":["first":0, "queued":0],
                            "sealed":false, "added":0, "already":0, "waiting":0, "unavailable":0, "failed":0]
        let queued = try JSONDecoder().decode(History.self, from: JSONSerialization.data(withJSONObject: json))
        precondition(RestartReceipts.count(queued) == 2)
        try home.store.save(saved)
        let reopened = try home.read([home.mia], photos)
        precondition(Returning(reopened.history)?.action == previewText("Review unfinished import", "Переглянути незавершений імпорт"))
        await reopened.goOnLooking { reopened.album = album }
        precondition(reopened.stage == .preview && reopened.newDetail.contains(Returning.resume) && reopened.recoveringImport && !reopened.showsReview && reopened.history.pending?.id == "overnight")
        let route = ImportEntry()
        precondition(route.returningRoute(reopened) && !route.returningChoices(reopened))
        print("Whole library through Preview and reopened overnight import reached", reopened.stage)
    }

    @MainActor static func checkReturning(_ base: URL) async throws {
        try await checkWalkthrough(base)
        let example = try ConnectedExample(base), album = try ConnectedExample.album()
        let mia = example.mia, alex = example.alex, taylor = example.taylor
        let root = base.appendingPathComponent("connected")
        // Nobody may read that every video waits for a person when the album adds sure ones by itself.
        precondition(videosGoTo(3, albumAdds: true).contains(previewText("by itself", "Сам альбом додає")) && videosGoTo(3, albumAdds: true).contains("3"))
        precondition(!videosGoTo(3, albumAdds: false).contains(previewText("by itself", "Сам альбом додає")))
        precondition(Returning(HistoryFile.kept(for: example.package, root: root)) == nil, "Nobody is known yet")
        let untouched = base.appendingPathComponent("untouched")
        precondition(HistoryFile.kept(for: example.package, root: untouched) == nil && !FileManager.default.fileExists(atPath: untouched.path))
        try example.imported(on: "2025-12-01")
        let day = LocalDay.date("2025-12-01")!
        let greeting = Returning(HistoryFile.kept(for: example.package, root: root))
        precondition(greeting?.name == "Mia" && greeting?.photos == day && greeting?.videos == nil && greeting?.unfinished == false)
        let start = Wizard()
        await start.greet(example.package, root: root)
        precondition(start.showsGreeting)
        start.otherLibrary = true
        precondition(!start.showsGreeting)
        start.reset()
        await start.greet(base, root: root)
        precondition(!start.showsGreeting, "Another library has nobody to greet")

        let sent = example.shot("sent", ["mia"], "2025-12-01"), new = example.shot("new", ["mia"], "2025-12-05")
        func look(_ people: [Person], _ shots: [Shot], _ info: AlbumInfo? = album) async throws -> Wizard {
            let wizard = try example.read(people, shots)
            await wizard.goOnLooking { wizard.album = info }
            return wizard
        }

        // Nobody new: straight to the preview, with the number of new photos and the day.
        var w = try await look([mia, alex], [sent, new])
        precondition(w.stage == .preview && w.reviewed && w.newPhotos == [new] && !w.nothingNew && w.hasTransfer && w.memberProblem == nil)
        precondition(w.policy.startDate == day && w.newTitle.contains("1") && w.newDetail.contains("2025"))
        let route = ImportEntry()
        precondition(route.returningRoute(w) && route.returningChoices(w))
        route.advanced = true
        precondition(!route.returningChoices(w))
        route.prefersClassic = true
        precondition(!route.returningRoute(w))
        // People and Rules are one click away, and lead back.
        w.stage = .people
        await w.continueFromPeople()
        precondition(w.stage == .preview)
        w.stage = .rules
        await w.preview()
        precondition(w.stage == .preview && w.returning)

        // A photo that was changed since then counts again. One that failed, too.
        var changed = sent
        changed.revision = sent.revision!.addingTimeInterval(60)
        w = try await look([mia, alex], [changed])
        precondition(w.newPhotos == [changed])

        // Nothing new: one sentence with the day, nothing to send.
        w = try await look([mia, alex], [sent])
        precondition(w.stage == .preview && w.nothingNew && w.newPhotos.isEmpty && w.newDetail.contains("2025"))

        // Somebody new with a name stops at People, on top. Nobody is sent unseen.
        let together = example.shot("both", ["mia", "taylor"], "2025-12-06")
        w = try await look([mia, alex, taylor], [new, together])
        precondition(w.stage == .people && !w.reviewed && w.newcomers == ["taylor"] && w.shown.map(\.id) == ["taylor", "mia", "alex"])
        w.stage = .rules
        await w.preview()
        precondition(w.stage == .rules, "Not looked at")
        w.stage = .people
        w.role(taylor).wrappedValue = .exclude
        await w.continueFromPeople()
        precondition(w.stage == .preview && w.newPhotos == [new] && w.newcomers.isEmpty)
        w = try await look([mia, alex, taylor], [new, together])
        precondition(w.stage == .preview && w.newPhotos == [new], "Asked once, and Keep out is kept")
        // Somebody new who is included finds the member of the same name.
        let robin = Person(id: "robin", name: "Robin"), other = Person(id: "alex-2", name: "Alex")
        w = try await look([mia, alex, taylor, other], [new])
        precondition(w.stage == .people && w.newcomers == ["alex-2"])
        w.role(other).wrappedValue = .include
        await w.continueFromPeople()
        precondition(w.stage == .rules && !w.policy.conflicts.isEmpty, "Two rules for one member are settled first")
        w.stage = .people
        w.role(other).wrappedValue = .withOthers
        await w.continueFromPeople()
        precondition(w.stage == .preview && w.policy.aliases["alex-2"] == "alex")
        // Without one, Rules has the question.
        w = try await look([mia, alex, taylor, other, robin], [new])
        w.role(robin).wrappedValue = .include
        await w.continueFromPeople()
        precondition(w.stage == .rules && w.undecided == [robin])
        // A pet and a group without a name are nobody new.
        w = try await look([mia, alex, taylor, other, Person(id: "dog", name: "Cloud", pet: true), Person(id: "group", name: "", unnamed: true)], [new])
        precondition(w.stage == .preview)

        // A card that is gone has to be settled first. The album is not even asked.
        w = try example.read([alex, taylor, other], [new])
        await w.goOnLooking { preconditionFailure("Asked before the cards are settled") }
        precondition(w.stage == .people && !w.issues.isEmpty)
        // Without the album nothing goes on by itself.
        w = try await look([mia, alex, taylor, other], [new], nil)
        precondition(w.stage == .rules)
        // An album that was set up anew has rules of its own.
        w = try example.read([mia, alex, taylor, other], [new])
        await w.goOnLooking {
            try! w.history.connect("http://127.0.0.1:8771/", album: JSONDecoder().decode(AlbumInfo.self, from: Data(#"{"contract":2,"members":[],"album":"Other","albumId":"two","generation":1}"#.utf8)))
            w.reviewDestination()
        }
        precondition(w.stage == .people && !w.reviewed && w.sendsFor == nil)

        try codes(example, album)
        try await refusals(example, album)
        print("A connected person: one button, People only for somebody new, one sentence when nothing is new")
    }

    /// Nothing was sent: which page, and that nobody sends without a name by accident.
    @MainActor private static func refusals(_ example: ConnectedExample, _ album: AlbumInfo) async throws {
        let mia = example.mia, alex = example.alex, taylor = example.taylor, other = Person(id: "alex-2", name: "Alex")
        let new = example.shot("new", ["mia"], "2025-12-05")
        let w = try example.read([mia, alex, taylor, other], [new])
        precondition(w.refusal(TransferError.connection) == .silent && w.refusal(ConnectProblem.ended) == .ended)
        precondition(w.refusal(TransferError.certificate) == nil && Wizard().refusal(TransferError.connection) == nil, "Without a code everything is as always")
        precondition(NotSentPage.needsCode(.ended) && NotSentPage.needsCode(.otherAlbum) && !NotSentPage.needsCode(.silent))

        // No album at this address. The real connection fails, and the page stays until something helps.
        w.address = "http://127.0.0.1:1/"
        await w.goOnLooking { await w.connectAlbum() }
        precondition(w.refused == .silent && w.message == nil && w.album == nil && w.stage == .rules)
        await w.tryAgain()
        precondition(w.refused == .silent && w.stage == .rules)
        // The album is back: the look goes on to the preview by itself.
        w.refused = nil
        w.album = album
        await w.goOnAfterRefusal()
        precondition(w.stage == .preview && w.newPhotos == [new])

        // Going on without a name asks once more, but only without HTTPS.
        w.refused = .silent
        var asked = 0
        await w.sendWithoutName { asked += 1; return false }
        precondition(asked == 1 && w.refused == .silent && w.message == nil && w.sendsFor != nil)
        w.address = "https://127.0.0.1:1/"
        await w.sendWithoutName { asked += 1; return false }
        precondition(asked == 1 && w.refused == .silent && w.message != nil, "It was tried without a question, and the album did not answer")
        w.reset()
        precondition(w.refused == nil)
    }

    /// Without a code the window is the one of always, and one line more when the album takes codes.
    @MainActor private static func codes(_ example: ConnectedExample, _ album: AlbumInfo) throws {
        let w = Wizard()
        w.source = SourceLibrary(package: example.package)
        w.store = try HistoryFile(package: example.package, root: example.base.appendingPathComponent("new computer"))
        w.history = try w.store!.load()
        w.address = "http://127.0.0.1:8770/"
        try w.history.connect(w.address, album: album)
        w.policy.media = .photos
        w.album = album
        precondition(!w.showsCodeLine && w.connectedPerson == nil, "The album takes no codes")
        w.code.offered = true
        precondition(w.showsCodeLine && !w.code.open && w.newcomers.isEmpty && !w.returning && !w.nothingNew)
        w.acceptScan(Catalog(people: [example.mia, example.taylor], shots: [example.shot("one", ["mia"], "2025-12-05")]))
        precondition(w.newcomers.isEmpty && w.shown.map(\.id) == ["mia", "taylor"], "Nobody is marked as new")
        w.role(example.mia).wrappedValue = .include
        w.leavePeople()
        precondition(w.stage == .rules)
        w.album = nil
        precondition(w.showsCodeLine, "A computer that the album does not know any more needs the line, too")
        w.address = "http://127.0.0.1:8771/"
        precondition(!w.showsCodeLine, "Nothing is known about another address")

        // A new computer. After the code the line is gone, and the question is asked once.
        let old = try ConnectedExample.library("2025-12-01")
        w.address = "http://127.0.0.1:8770/"
        w.album = album
        w.code.offered = true
        w.history.send(for: "mia", in: album)
        precondition(!w.showsCodeLine && w.connectedPerson?.name == "Mia")
        precondition(w.history.offers([old]) == [old])
        let before = w.history
        w.code.library = old
        w.answerLibrary(goOn: false)
        precondition(w.code.library == nil && w.history.offers([old]).isEmpty && w.policy.startDate == nil)
        let kept = try w.store!.load()
        precondition(kept.offers([old]).isEmpty, "Not asked again after the app was closed")
        w.history = before
        w.code.library = old
        w.answerLibrary(goOn: true)
        precondition(w.policy.startDate == LocalDay.date("2025-11-01") && w.policy.startDate == old.goesOnFrom && w.code.library == nil)
        w.policy.aliases = ["mia": "mia"]
        precondition(w.dateNotes.count == 1)
        w.policy.rules["taylor"] = .include
        w.policy.aliases["taylor"] = "taylor"
        precondition(w.dateNotes.count == 2, "The other computer left her out")
    }
}
#endif
#endif
