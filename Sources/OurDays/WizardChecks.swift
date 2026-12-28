#if WIZARD_CHECKS
import Foundation
import AlbumCore

// swift run -Xswiftc -DWIZARD_CHECKS OurDays
// Run the actual wizard without launching the window, PhotoKit or a network client.
@main
struct WizardChecks {
    @MainActor static func main() async throws {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let input = base.appendingPathComponent("Google Photos")
        try FileManager.default.createDirectory(at: input, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: base) }
        try await checkLibraryWait()
        try await checkImportEntry(base)
        try await checkFamilyPage(base)
        try checkReview(base)
        checkImportOutcome()
        try await checkVideoChoice(base)
        try firstImport(base)
        let suggested = try JSONDecoder().decode(AlbumInfo.self, from: Data(
            #"{"contract":2,"album":"Example","members":[],"albumId":"one","generation":2,"suggestMembers":true}"#.utf8))
        let local = try AlbumClient("http://127.0.0.1") { request in
            precondition(request.url?.path == "/api/import/suggestions" && request.httpMethod == "POST")
            let body = try JSONSerialization.jsonObject(with: request.httpBody!) as! [String:Any]
            precondition(Set(body.keys) == ["albumId","generation","entries"])
            let entries = body["entries"] as! [[String:String]]
            precondition(entries == [["name":"Sky","kind":"person","group":"family"]])
            return (Data(#"{"ok":true}"#.utf8),200)
        }
        let proposal = try NewMember(card: Person(id:"s",name:"Sky"),group:"family",library:"demo")
        try await local.suggest([proposal], to: suggested)
        try Wizard.checkImportDates(base)
        try checkUnlabelled(base)
        try await checkNamelessChoice(base)
        await checkPeopleReview(base)
        try await checkReturning(base)
        try await checkSearch(base)
        let store = try HistoryFile(package: input, root: base, takeout: true)
        let history = try store.load()
        let wizard = Wizard()
        wizard.store = store
        wizard.history = history
        wizard.reviewed = true
        // A stale selection must fail before asking PhotoKit, even if it is a favourite.
        let apple = SourceLibrary(package: base.appendingPathComponent("Example.photoslibrary"))
        var hidden = Shot(id: "sample", cards: ["a"])
        hidden.hidden = true
        hidden.favorite = true
        hidden.revision = Date()
        var policy = Policy()
        policy.rules["a"] = .include
        policy.includePets = true
        let catalog = Catalog(people: [Person(id: "a", name: "Example")], shots: [hidden])
        let plan = policy.plan(catalog)
        precondition(plan[.hidden] == 1 && plan.ready.isEmpty && plan.alone.isEmpty)
        precondition(!policy.needsPetCheck(hidden) && catalog.counts.isEmpty)
        do {
            try apple.verify(selection: [hidden], people: catalog.people, policy: policy, history: history)
            preconditionFailure("Accepted a hidden selection")
        } catch ImportProblem.changed {}
        do {
            _ = try apple.image(hidden, network: true)
            preconditionFailure("Read a hidden asset")
        } catch ImportProblem.changed {}
        print("Hidden fixture excluded before preview, verification and file reads")
        let photo = input.appendingPathComponent("first.jpg")
        let copy = input.appendingPathComponent("second.jpg")
        try Data([42]).write(to: photo)
        try Data([42]).write(to: copy)
        let tags = photo.appendingPathExtension("json")
        try Data(#"{"people":[{"name":"Cloud"}]}"#.utf8).write(to: tags)
        try Data(#"{"archived":true}"#.utf8).write(to: copy.appendingPathExtension("json"))
        func scan() throws -> TakeoutLibrary { try TakeoutLibrary.read(.folder(input), history: history) }
        let both = try scan()
        precondition(both.totals.archived == 1 && both.copies == 1)
        await checkPetPreview(SourceLibrary(package: input, takeout: both))
        let card = both.catalog.people[0].id
        wizard.source = SourceLibrary(package: input, takeout: both)
        wizard.library = both.catalog
        wizard.policy.rules = [card:.include]
        wizard.policy.takeoutKinds = [card:false]
        wizard.stage = .preview
        precondition(wizard.plan.ready.isEmpty && wizard.showArchiveChoice)
        await wizard.includeArchived(true)
        precondition(wizard.plan.ready.count == 1 && wizard.showArchiveChoice)
        await wizard.includeArchived(false)
        let saved = try store.load()
        precondition(wizard.stage == .preview && wizard.plan.ready.isEmpty && saved.policy.skipArchived == true)
        try Data().write(to: copy)
        let partial = try scan()
        precondition(partial.totals.archived == 0)
        wizard.source = SourceLibrary(package: input, takeout: partial)
        wizard.library = partial.catalog
        wizard.policy = saved.policy
        precondition(!wizard.allowed)
        precondition(wizard.showArchiveChoice, "Saved exclusion hid its own recovery switch")
        await wizard.includeArchived(true)
        precondition(wizard.allowed && wizard.plan.ready.count == 1 && wizard.stage == .preview)
        try Data([42]).write(to: copy)
        try Data(#"{"trashed":true}"#.utf8).write(to: tags)
        let trashed = try scan()
        precondition(trashed.totals.trashed == 1 && trashed.totals.archived == 0)
        print("Wizard archive recovery, merged copies and Trash precedence passed")
        try await interruptedSend(base)
    }

    @MainActor static func checkVideoChoice(_ base: URL) async throws {
        struct Resource: VideoResourceWriter {
            let originalFilename = "example.MP4"
            let bytes = Data(0..<128)
            func writeVideo(to file: URL, network: Bool, progress: @escaping @Sendable (Double) -> Void) async throws {
                precondition(network)
                try bytes.write(to: file)
                progress(1)
            }
        }
        let resource = Resource()
        let destination = base.appendingPathComponent("original.mp4")
        precondition(AppleVideos.format(resource) == "mp4")
        try await AppleVideos.write(resource, to: destination, network: true) { _ in }
        let written = try Data(contentsOf: destination)
        precondition(written == resource.bytes)
        let wizard = Wizard()
        // This package has no photo index. Videos only must bypass the photo scan.
        wizard.source = SourceLibrary(package: base.appendingPathComponent("Example.photoslibrary"))
        wizard.policy.media = .videos
        wizard.choosingMedia = true
        wizard.stage = .rules
        await wizard.chooseMedia()
        precondition(wizard.videoOnly && !wizard.choosingMedia && wizard.library.shots.isEmpty)
        precondition(wizard.message == nil && wizard.stage == .rules && wizard.reviewed)
        let old = Data(#"{"contract":2,"members":[],"album":"Example"}"#.utf8)
        // Each state says what is missing, beside the button that it keeps grey.
        func says(_ step: VideoStep) -> Bool { wizard.videoHint == step && wizard.canAdvance == (step == .ready) }
        precondition(says(.address))
        wizard.address = "http://127.0.0.1:8770"
        precondition(says(.connect))
        wizard.album = try JSONDecoder().decode(AlbumInfo.self, from: old)
        precondition(!wizard.allowed && !wizard.videoEnabled && !wizard.hasTransfer)
        precondition(says(.oldAlbum) && wizard.videoStep.note.contains("Preview 5"))
        let oldAlbum = wizard.album
        precondition(wizard.setMedia(.photos))
        _ = wizard.setMedia(.videos)
        precondition(wizard.album == oldAlbum && says(.oldAlbum))
        let without = Data(#"{"contract":2,"members":[],"album":"Example","videoUnavailable":"This album needs FFmpeg."}"#.utf8)
        wizard.album = try JSONDecoder().decode(AlbumInfo.self, from: without)
        precondition(says(.refused("This album needs FFmpeg.")) && wizard.videoStep.note == "This album needs FFmpeg.")
        let steps: [VideoStep] = [.address, .connect, .oldAlbum, .mismatch, .refused("x"), .twoPeople, .ready]
        precondition(Set(steps.map(\.hint)).count == steps.count)
        let new = Data(#"{"contract":2,"members":[],"album":"Example","video":{"version":1,"formats":["mov"],"maxBytes":1024,"maxBatch":1,"chunkBytes":8,"freeBytes":1024}}"#.utf8)
        wizard.album = try JSONDecoder().decode(AlbumInfo.self, from: new)
        let checkedAlbum = wizard.album
        precondition(wizard.setMedia(.both))
        _ = wizard.setMedia(.videos)
        precondition(wizard.album == checkedAlbum && says(.ready))
        print("Media changes retain the checked album and video capability")
        precondition(wizard.videoEnabled && wizard.allowed && says(.ready), "An album that takes videos is all that Preview needs")
        precondition(!wizard.hasTransfer, "Nothing can be sent before the preview has counted the videos")
        wizard.policy.minimum = 2
        precondition(!wizard.allowed && says(.twoPeople))
        wizard.policy.minimum = 1
        await wizard.checkSelection()
        precondition(wizard.showMediaCheck && wizard.videoOnly)
        wizard.stopSelectionCheck()
        precondition(wizard.stage == .rules && wizard.reviewed && wizard.videoScan == nil)
        await wizard.checkSelection()
        precondition(wizard.showMediaCheck)
        wizard.stopSelectionCheck()
        wizard.policy.media = .both
        precondition(wizard.videoHint == nil)
        wizard.stage = .preview
        precondition(wizard.videoHint == nil)
        // The videos are looked at while the preview is open. Start waits, and leaving them for later frees it.
        wizard.checkVideos()
        precondition(wizard.checksVideos && wizard.videoCheck == VideoCheck() && !wizard.busy && !wizard.nothingNew)
        wizard.stopVideoCheck(byPerson: true)
        precondition(!wizard.checksVideos && wizard.videoCheck?.failed == true && wizard.videos == nil && wizard.message == nil)
        wizard.checkVideos()
        wizard.guidedCheck = true
        wizard.videoCheck = VideoCheck(done: 3, all: 8)
        wizard.search = FamilySearch(state: .waiting, progress: .init(all: 12, done: 5))
        wizard.reviewSelectionNow()
        precondition(!wizard.canReviewNow && wizard.showMediaCheck && wizard.checkProgress == VideoCheck(done: 3, all: 8))
        wizard.stopVideoCheck()
        precondition(wizard.canReviewNow && wizard.checkProgress == VideoCheck(done: 5, all: 12))
        wizard.stopSelectionCheck()
        precondition(wizard.stage == .rules && wizard.search == nil && !wizard.guidedCheck)
        print("Guided check passed video restart, mixed progress and slow album cancellation")
        precondition(wizard.videoCheck == nil && wizard.videoScan == nil, "Nothing goes on after the preview was left")
        wizard.stage = .preview
        try await Wizard.checkVideoApps(wizard, album: new, at: base)
        wizard.reset()
        precondition(!wizard.videoOnly && wizard.videos == nil)
        // Somebody who sent photos before has saved rules for people. Videos only reads no people, so those cards are missing
        // here. They must stop neither Connect nor sending: an address that cannot be right has to be refused aloud.
        wizard.source = SourceLibrary(package: base.appendingPathComponent("Example.photoslibrary"))
        wizard.policy.rules = ["first": .include, "second": .exclude]
        wizard.policy.aliases = ["first": "member"]
        wizard.policy.media = .videos
        wizard.choosingMedia = true
        await wizard.chooseMedia()
        precondition(wizard.stage == .rules && wizard.plan.paused && wizard.issues.isEmpty)
        wizard.address = "not an address"
        await wizard.connectAlbum()
        precondition(wizard.message != nil && !wizard.connecting, "Connect did nothing and said nothing")
        wizard.message = nil
        wizard.album = try JSONDecoder().decode(AlbumInfo.self, from: new)
        precondition(wizard.canAdvance && wizard.mapped)
        precondition(wizard.policy.rules == ["first": .include, "second": .exclude])
        // For photos the same missing cards still stop everything.
        wizard.policy.media = .photos
        wizard.album = nil
        await wizard.connectAlbum()
        precondition(wizard.message == nil && !wizard.canAdvance)
        wizard.reset()
        try await checkMediaChoice(base)
        print("Videos only bypasses the photo index and requires album support and confirmation")
    }

    /// Nothing asks about people without names any more. What that question protected still holds.
    @MainActor static func checkPeopleReview(_ base: URL) async {
        let mia = Person(id: "mia", name: "Mia"), alex = Person(id: "alex", name: "Alex"), taylor = Person(id: "taylor", name: "Taylor")
        let both = Shot(id: "both", cards: ["mia", "taylor"]), one = Shot(id: "one", cards: ["mia"])
        let wizard = Wizard()
        wizard.source = SourceLibrary(package: base.appendingPathComponent("People.photoslibrary"))
        wizard.acceptScan(Catalog(people: [mia, alex], shots: [one, Shot(id: "both", cards: ["mia"])]))
        precondition(wizard.stage == .people && !wizard.canAdvance && !wizard.reviewed)
        wizard.leavePeople()
        precondition(wizard.stage == .people, "Nobody is chosen yet")
        wizard.role(mia).wrappedValue = .include
        wizard.role(alex).wrappedValue = .exclude
        wizard.leavePeople()
        precondition(wizard.stage == .rules && wizard.reviewed && wizard.canAdvance && wizard.plan.ready.count == 2)

        // Somebody got a name in Photos. The new card leads back to People, and nothing goes on past it.
        wizard.acceptScan(Catalog(people: [mia, alex, taylor], shots: [one, both]))
        precondition(wizard.stage == .people && !wizard.reviewed && wizard.refreshed)
        wizard.stage = .rules
        precondition(!wizard.canAdvance)
        await wizard.preview()
        precondition(wizard.stage == .rules, "A new list was not looked at")
        wizard.stage = .people
        wizard.role(taylor).wrappedValue = .exclude
        wizard.leavePeople()
        precondition(wizard.stage == .rules && wizard.plan.ready == [one], "Keep out goes before everything else")

        // A card that was kept out is gone. It has to be settled before People can be left.
        wizard.acceptScan(Catalog(people: [mia, taylor], shots: [one, both]))
        wizard.leavePeople()
        precondition(wizard.issues.count == 1 && wizard.stage == .people && !wizard.reviewed)
        wizard.resolve(wizard.issues[0], using: nil, confirmedRemoval: true)
        precondition(wizard.issues.isEmpty && !wizard.reviewed)
        wizard.leavePeople()
        precondition(wizard.stage == .rules && wizard.reviewed)
        wizard.reviewDestination()
        precondition(wizard.stage == .people && !wizard.reviewed, "Another album has rules of its own")
        wizard.reset()
        precondition(!wizard.reviewed)
        print("People leads to Rules. New, missing and kept-out people stop there, also without a question")
    }

    @MainActor static func checkUnlabelled(_ base: URL) throws {
        let folder = base.appendingPathComponent("Loose/Google Photos")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let png = Data(base64Encoded: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")!
        try png.write(to: folder.appendingPathComponent("sample.png"))
        try Data(#"{"title":"sample.png"}"#.utf8).write(to: folder.appendingPathComponent("sample.png.json"))
        for plain in [true, false] {
            let wizard = Wizard()
            let file = try HistoryFile(package: folder, root: base, takeout: true, photoFolder: plain)
            wizard.history = try file.load()
            let export = try TakeoutLibrary.read(plain ? .photos(folder) : .folder(folder), history: wizard.history)
            wizard.source = SourceLibrary(package: folder, takeout: export)
            wizard.library = export.catalog
            wizard.stage = .people
            precondition(wizard.plainFolder == plain && wizard.library.people.isEmpty && !wizard.canAdvance)
            wizard.includeUnlabelled.wrappedValue = true
            precondition(wizard.canAdvance && wizard.plan.ready.count == 1)
            // A folder has no people to look at. The tick in Rules answers for it, and the line beside Preview asks for it.
            wizard.leavePeople()
            precondition(wizard.stage == .rules && wizard.reviewed == !plain && wizard.canAdvance == !plain)
            precondition(wizard.videoHint == (plain ? .folder : nil))
            wizard.reviewed = true
            precondition(wizard.canAdvance && wizard.videoHint == nil)
            wizard.stage = .preview
            precondition(wizard.allowed && wizard.selectedCards.isEmpty)
            let legacy = Data(#"{"contract":2,"members":[],"album":"Example","unlabelledImport":true}"#.utf8)
            wizard.album = try JSONDecoder().decode(AlbumInfo.self, from: legacy)
            wizard.policy.minimum = 2
            precondition(!wizard.allowed && wizard.plan.ready.isEmpty)
            let capable = Data(#"{"contract":2,"members":[],"album":"Example","unlabelledImport":true,"minimumMembers":true}"#.utf8)
            wizard.album = try JSONDecoder().decode(AlbumInfo.self, from: capable)
            precondition(wizard.allowed && wizard.plan.ready.count == 1, "Use recognition when the album enforces two")
            wizard.album = nil
            precondition(!wizard.allowed && wizard.plan.ready.isEmpty)
            wizard.stage = .people
            precondition(wizard.canAdvance, "A saved minimum of two must not strand a folder before Rules")
            wizard.includeUnlabelled.wrappedValue = false
            precondition(!wizard.canAdvance && wizard.policy.minimum == 2)
            wizard.includeUnlabelled.wrappedValue = true
            wizard.leavePeople()
            precondition(wizard.stage == .rules && wizard.policy.minimum == 2)
            wizard.history.policy = wizard.policy
            try file.save(wizard.history)
            let restored = try file.load()
            precondition(restored.policy.minimum == 2 && restored.policy.includeUnlabelled == true)
        }
    }

    @MainActor static func checkPetPreview(_ source: SourceLibrary) async {
        let w = Wizard()
        w.source = source
        let pip = Person(id: "pip", name: "Pip", pet: true)
        var named = Shot(id: "named", cards: ["pip"])
        named.petCards = ["pip"]
        named.revision = Date()
        var other = Shot(id: "unknown", cards: [])
        other.revision = named.revision
        w.library = Catalog(people: [pip], shots: [named,other])
        w.policy.rules["pip"] = .include
        w.reviewed = true
        w.stage = .rules
        await w.preview()
        precondition(w.stage == .preview && w.plan.ready == [named] && !w.scanningPets)
        w.stage = .rules
        w.policy.scanForPets = true
        precondition(w.plan.petCandidates == 1)
        await w.preview()
        precondition(w.stage == .preview && !w.busy && w.scanningPets && w.plan.ready == [named])
        w.skipPetSearch()
        await Task.yield()
        precondition(w.allowed && w.plan.ready == [named] && !w.scanningPets && !w.policy.scansPets)
        precondition(w.policy == w.history.policy)
        w.stage = .rules
        w.policy.scanForPets = true
        await w.preview()
        w.stage = .rules
        precondition(!w.scanningPets && w.plan.ready == [named])
        print("Named pets skip Vision, optional search shows Preview immediately and can be cancelled")
    }

    @MainActor static func firstImport(_ base: URL) throws {
        let w = Wizard(), root = base.appendingPathComponent("first")
        let store = try HistoryFile(package: base, root: root, takeout: true)
        let card = Person(id:"s",name:"Sky"), veto = Person(id:"v",name:"Maple")
        var shot = Shot(id:"a",cards:["s"])
        shot.date = Date()
        shot.revision = shot.date
        w.library = Catalog(people:[card,veto],shots:[shot])
        let empty = #"{"contract":2,"album":"Example","members":[],"albumId":"one","generation":2,"catalogRevision":8,"pageSize":2000,"updateModes":["names"],"update":1,"createMembers":true}"#
        let before = try JSONDecoder().decode(AlbumInfo.self,from:Data(empty.utf8))
        let filled = empty.replacingOccurrences(of:"[]",with:#"[{"name":"Sky","kind":"person","group":"family","id":"member","aliases":[]}]"#)
        let after = try JSONDecoder().decode(AlbumInfo.self,from:Data(filled.utf8))
        w.album = before
        w.policy.rules = ["s":.withOthers,"v":.exclude]
        let unknown = Person(id:"group-12345",name:"",unnamed:true)
        let named = w.library
        w.library = Catalog(people:[unknown],shots:[])
        w.policy.rules[unknown.id] = .include
        precondition(w.memberProblem?.contains("12345") == true)
        w.chooseMember("#skip",for:unknown)
        precondition(w.memberProblem == nil)
        w.library = named
        w.address = "http://127.0.0.1"
        precondition(w.undecided == [card] && w.requested.isEmpty && w.mappingCards == [card])
        precondition(w.memberProblem?.contains(card.name) == true)
        w.policy.requestMember(card)
        precondition(w.memberProblem?.contains("HTTPS") == true)
        w.chooseMember("#skip",for:card)
        precondition(w.unlinked.isEmpty && w.policy.rules["v"] == .exclude)
        w.chooseMember("#choose",for:card)
        precondition(w.policy.rules["s"] == .withOthers && w.requested.isEmpty)
        w.address = "https://album.invalid"
        w.policy.rules["s"] = .include
        w.reviewed = true
        w.store = store
        var saved = try store.load()
        try saved.connect(w.address,album:before)
        saved.policy = w.policy
        try store.save(saved)
        w.history = saved
        w.stage = .preview
        let uk = Locale.preferredLanguages.first?.hasPrefix("uk") == true
        let expected = uk ? "Виберіть дію для цих карток — Sky" : "Choose what to do with these cards — Sky"
        precondition(w.memberProblem == expected && w.undecided == [card])
        w.beginApprovedSend(unchecked:false)
        precondition(!w.memberLogin && !w.exporting && w.requested.isEmpty)
        // Neither the response handler nor a stale preview can write a link.
        do {
            try w.applyMembers(after.members,cards:[card],previous:before,latest:after)
            preconditionFailure("An unchecked card cannot be created")
        } catch TransferError.changed {}
        w.requestAllMembers()
        let proposed = try store.load()
        precondition(proposed.policy.requestedGroup(for: card) == "family" && proposed.policy.aliases.isEmpty)
        var switched = proposed
        let separate = try JSONDecoder().decode(AlbumInfo.self,from:Data(empty.replacingOccurrences(of:"one",with:"two").utf8))
        try switched.connect("https://other.invalid",album:separate)
        switched.policy.rules[card.id] = .include
        precondition(switched.policy.requestedGroup(for:card) == nil)
        try switched.connect(w.address,album:before)
        precondition(switched.policy.requestedGroup(for:card) == "family")
        precondition(!w.mapped && w.requested == [card] && w.undecided.isEmpty && w.memberProblem == nil)
        precondition(!w.memberLogin && !w.exporting && w.policy.blocked == ["v"])
        w.beginApprovedSend(unchecked:false)
        precondition(w.memberLogin)
        w.cancelMemberLogin()
        precondition(w.memberLoginCancelled && w.unlinked == [card] && !w.memberLogin)
        try w.applyMembers(after.members,cards:[card],previous:before,latest:after)
        let check = try store.load()
        precondition(check.policy.aliases["s"] == "member" && w.mapped && w.toSend == [shot])
        precondition(check.policy.requestedGroup(for: card) == nil && w.requested.isEmpty && w.undecided.isEmpty)
        precondition(after.match(card, previous:check.policy.aliases["s"]) == "member")
        w.chooseMember("#choose",for:card)
        precondition(w.undecided == [card])
        w.policy.requestMember(card,group:"friends")
        w.chooseMember("member",for:card)
        w.chooseMember("#choose",for:card)
        precondition(w.requested.isEmpty && w.undecided == [card])
        print("First import explicit choices, local approval, cancel and repeat passed", uk ? "uk" : "en")
    }

    @MainActor static func interruptedSend(_ base: URL) async throws {
        let input = base.appendingPathComponent("Repeat")
        try FileManager.default.createDirectory(at: input, withIntermediateDirectories: true)
        let store = try HistoryFile(package: input, root: base, takeout: true)
        var history = try store.load()
        let album = try JSONDecoder().decode(AlbumInfo.self, from: Data(
            #"{"contract":2,"members":[{"id":"cloud","kind":"person","name":"Cloud","aliases":[]}],"album":"Example","albumId":"sample","update":1,"updateModes":["names","exact"],"catalogRevision":8,"pageSize":2000,"generation":1}"#.utf8))
        try history.connect("https://album.invalid", album: album)
        try history.selectTakeoutZone(.current)
        for index in 0..<32 {
            let item = input.appendingPathComponent("photo-\(index).jpg")
            try Data([UInt8(index)]).write(to: item)
            try Data(#"{"people":[{"name":"Cloud"}]}"#.utf8).write(to: item.appendingPathExtension("json"))
        }
        let export = try TakeoutLibrary.read(.folder(input), history: history)
        let card = export.catalog.people[0].id
        history.policy.rules = [card:.include]
        history.policy.takeoutKinds = [card:false]
        history.policy.aliases = [card:"cloud"]
        try store.save(history)
        let wizard = Wizard()
        wizard.source = SourceLibrary(package: input, takeout: export)
        wizard.library = export.catalog
        wizard.policy = history.policy
        wizard.store = store
        wizard.history = history
        wizard.reviewed = true
        wizard.address = history.address
        wizard.album = album
        wizard.stage = .preview
        let shots = wizard.plan.ready
        precondition(shots.count == 32 && wizard.mapped && wizard.allowed)
        let rows: [[String:Any]] = shots.indices.map { index in
            ["index": index, "status": index == 31 ? "unverified" : index == 30 ? "review" : "unchanged"]
        }
        let data = try JSONSerialization.data(withJSONObject: ["results": rows, "token":"fictional"])
        let page = try JSONDecoder().decode(NameReview.Page.self, from: data)
        try wizard.repeatCheck.record(shots, page: page)
        precondition(wizard.toSend == [shots[31]])
        wizard.address = "https://other.invalid"
        precondition(wizard.repeatCheck.checked.isEmpty)
        wizard.address = history.address
        try wizard.repeatCheck.record(shots, page: page)
        wizard.album = nil
        precondition(wizard.repeatCheck.checked.isEmpty)
        wizard.album = album
        try wizard.repeatCheck.record(shots, page: page)
        wizard.stage = .rules
        wizard.stage = .preview
        precondition(wizard.uncheckedFiles == 32)
        // Make verification fail before any connection could be made.
        try FileManager.default.removeItem(at: input.appendingPathComponent("photo-0.jpg"))
        wizard.send()
        precondition(!wizard.exporting && !wizard.history.unfinished)
        let partial = try JSONSerialization.data(withJSONObject: ["results": Array(rows.prefix(31)), "token":"part"])
        try wizard.repeatCheck.record(Array(shots.prefix(31)), page: JSONDecoder().decode(NameReview.Page.self, from: partial))
        precondition(wizard.uncheckedFiles == 1 && wizard.toSend == [shots[31]])
        wizard.send()
        precondition(!wizard.exporting && !wizard.history.unfinished)
        try wizard.repeatCheck.record(shots, page: page)
        for attempt in 0...1 {
            wizard.send()
            if attempt == 0 { wizard.stop() }
            let checkpoint = try store.load()
            precondition(checkpoint.takeoutSelection == [shots[31].id], "Send lost the selection before verification")
            precondition(checkpoint.importRun != nil, "Send did not keep what this import covers")
            while wizard.exporting { try await Task.sleep(nanoseconds: 1_000_000) }
            precondition(wizard.sendStopped && wizard.toSend == [shots[31]])
            precondition(checkpoint.resumable(shots) == [shots[31]])
            do {
                _ = try store.beginTakeout(shots, expected: history, album: album)
                preconditionFailure("An outdated preview replaced the checkpoint")
            } catch TransferError.changed {}
            wizard.repeatCheck = TakeoutRepeat() // No memory of the comparison after relaunch.
        }
        wizard.history = try store.setAside(wizard.history)
        try wizard.repeatCheck.record(Array(shots.prefix(31)), page: JSONDecoder().decode(NameReview.Page.self, from: partial))
        wizard.send(allowUnchecked: true)
        let permitted = try store.load()
        precondition(permitted.takeoutSelection == [shots[31].id])
        while wizard.exporting { try await Task.sleep(nanoseconds: 1_000_000) }
        print("Wizard Send, immediate Stop, failed verification and restricted Resume passed")
    }
}
#endif
