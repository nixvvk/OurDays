#if WIZARD_CHECKS
import AlbumCore
import Foundation

private actor Counter {
    var count = 0
    func add() { count += 1 }
}

/// An invented album that looks at copies. A copy is only a word here, and the album answers with it.
private final class LookingAlbum: @unchecked Sendable {
    private let lock = NSLock()
    private var knows = ["mia"], asked = 0, words = [String: String](), stops = Int.max, held = false
    private var holdAfter = Int.max
    func pause(after count: Int) { lock.withLock { holdAfter = count } }
    func set(knows: [String]? = nil, words: [String: String]? = nil, stopsAfter: Int? = nil, holds: Bool? = nil) {
        lock.withLock {
            self.knows = knows ?? self.knows
            self.words = words ?? self.words
            stops = stopsAfter ?? stops
            held = holds ?? held
        }
    }
    var questions: Int { lock.withLock { asked } }
    func word(_ id: String) -> String { lock.withLock { words[id] ?? "no" } }

    func client() throws -> AlbumClient {
        try AlbumClient(checking: "http://127.0.0.1:8770/", member: "mia", albumId: "one") { [self] request in
            precondition(request.url!.path == "/api/import/look", request.url!.path)
            if request.httpMethod != "POST" { return try (JSONSerialization.data(withJSONObject: ["members": lock.withLock { knows }, "left": 10_000]), 200) }
            let number = lock.withLock { asked += 1; return asked }
            while lock.withLock({ held || number > holdAfter }) { try await Task.sleep(for: .milliseconds(5)) }
            if number > lock.withLock({ stops }) { throw TransferError.connection }
            let body = request.httpBody!, line = body.firstIndex(of: 10)!
            let head = try JSONSerialization.jsonObject(with: body[..<line]) as! [String: Any]
            var at = body.index(after: line), answers = [String]()
            for picture in head["pictures"] as! [[String: Any]] {
                let end = at + (picture["bytes"] as! Int)
                answers.append(String(decoding: body[at..<end], as: UTF8.self))
                at = end
            }
            return try (JSONSerialization.data(withJSONObject: ["answers": answers, "left": 9000]), 200)
        }
    }
}

extension WizardChecks {
    /// The box "Also find my family in photos without names": when it is there, what it sends, and where the next search goes on.
    @MainActor static func checkSearch(_ root: URL) async throws {
        let looking = LookingAlbum(), album = try ConnectedExample.album(nameless: true)
        func example(_ name: String) throws -> ConnectedExample {
            let base = root.appendingPathComponent("search-" + name)
            try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
            return try ConnectedExample(base)
        }
        // Send refuses when the settings of the window are not the saved ones, so this holds in every state.
        var shown: Wizard?
        func saved(line: UInt = #line) throws {
            guard let shown else { return }
            let file = try shown.store!.load()
            precondition(shown.policy == shown.history.policy && shown.policy == file.policy, "Send would refuse, line \(line)")
        }
        func until(_ note: String, line: UInt = #line, _ done: () -> Bool) async throws {
            for _ in 0..<1000 {
                try saved(line: line)
                if done() { return }
                try await Task.sleep(for: .milliseconds(5))
            }
            preconditionFailure(note)
        }
        /// The preview of a later import, as after "Look for new photos".
        func open(_ example: ConnectedExample, _ shots: [Shot], line: UInt = #line, _ change: (Wizard) -> Void = { _ in }) async throws -> Wizard {
            let wizard = try example.read([example.mia, example.alex], shots)
            wizard.searching.open = { _, _ in try looking.client() }
            wizard.searching.read = { _, shot, _, cloud in
                precondition(shot.id != "omitted", "An unticked photo reached family search")
                let word = looking.word(shot.id)
                if word == "cloud", cloud != nil { return .copy(Data("unsure".utf8), guess: false) }
                return word == "cloud" ? .notHere : .copy(Data(word.utf8), guess: false)
            }
            change(wizard)
            shown = nil
            await wizard.goOnLooking { wizard.album = album }
            shown = wizard
            precondition(wizard.stage == .preview, "line \(line): \(wizard.stage) \(wizard.message ?? "-") allowed \(wizard.allowed) \(wizard.memberProblem ?? "-") \(wizard.issues.count)")
            try await until("The album was not asked") { wizard.search?.state != .checking }
            return wizard
        }
        func nameless(_ example: ConnectedExample, _ id: String, _ day: String) -> Shot {
            var shot = example.shot(id, [], day)
            shot.nameless = true
            return shot
        }

        // Turn off in the greeting, before any small copy can leave this Mac.
        let opt = try example("before-check")
        try opt.imported(on: "2025-12-01")
        let unlabelled = nameless(opt, "new", "2025-12-04")
        let priorOptOut = looking.questions
        let off = try opt.read([opt.mia, opt.alex], [unlabelled])
        var greeting = Returning(off.history)!
        precondition(greeting.searchOn == true)
        greeting.searchOn = false
        off.searching.open = { _, _ in try looking.client() }
        off.searching.read = { _, _, _, _ in preconditionFailure("An opted-out photo was read") }
        await off.goOnLooking(choice: greeting) { off.album = album }
        try await until("The opt-out was lost") { off.search?.state == .off }
        let stored = try opt.store.load()
        precondition(Returning(stored)?.searchOn == false && looking.questions == priorOptOut)
        off.stage = .rules
        off.setSearchBeforeCheck(true)
        precondition(off.maySearchDuringCheck)
        off.setSearchBeforeCheck(false)
        await off.checkSelection()
        try await until("Media lost the opt-out") { off.search?.state == .off }
        precondition(looking.questions == priorOptOut)
        off.stage = .rules
        off.album = try ConnectedExample.album(nameless: false)
        precondition(!off.offersSearchBeforeCheck && !off.maySearchDuringCheck)
        off.album = album
        off.policy.media = .videos
        precondition(!off.offersSearchBeforeCheck && !off.maySearchDuringCheck)
        print("Returning search defaults on, respects both opt-outs and skips unsupported albums and video-only imports")

        // A later import: on by itself. The title counts what is found, and only that is sent.
        // An omitted photo can lose its name on a later scan. Search
        // must not send a small copy of it, even in whole-library mode.
        let privateAlbum = try example("omitted")
        try privateAlbum.imported(on: "2025-12-01")
        let hidden = nameless(privateAlbum, "omitted", "2025-12-02")
        let visible = nameless(privateAlbum, "visible", "2025-12-03")
        let locallyOmitted = try privateAlbum.read([privateAlbum.mia, privateAlbum.alex], [hidden, visible])
        try locallyOmitted.loadReview()
        try locallyOmitted.reviewChoices!.set(.photo(hidden), included: false)
        let filtered = try await open(privateAlbum, [hidden, visible])
        try await until("Omitted photo check") { filtered.search?.state == .finished }
        precondition(filtered.search?.inDays == 1 && filtered.search?.inLibrary == 1)
        let month = try example("month")
        try month.imported(on: "2025-11-01")
        looking.set(words: ["whatsapp": "unsure"])
        let visit = try await open(month, [nameless(month, "whatsapp", "2025-12-01")])
        try await until("Month-later search") { visit.search?.state == .finished }
        precondition(visit.possibleMatchesOnly && !visit.hasTransfer && visit.newDetail.contains(previewText("Done", "Готово")))
        let match = visit.gridPhotos.first!
        precondition(match.id == "whatsapp" && !visit.reviewTick(match))
        visit.toggleReview(match)
        precondition(!visit.possibleMatchesOnly && visit.hasTransfer)
        _ = try visit.takeFound()
        precondition(visit.toSend.map(\.id) == ["whatsapp"])
        print("Month-later unnamed photo was offered for review before Send")
        let mixed = try example("combined-review")
        try mixed.imported(on: "2025-11-01")
        let named = mixed.shot("person", ["mia"], "2025-12-01")
        let sure = nameless(mixed, "sure", "2025-12-01")
        let unsure = nameless(mixed, "maybe", "2025-12-01")
        looking.set(words: ["sure": "family", "maybe": "unsure"])
        let grid = try await open(mixed, [named, sure, unsure])
        try await until("Combined grid") { grid.search?.state == .finished }
        let items = grid.gridPhotos
        precondition(items.map(\.id) == ["person", "sure", "maybe"])
        precondition(items.map(grid.reviewTick) == [true, true, false])
        grid.toggleReview(items[1])
        precondition(grid.search?.sends == 0 && grid.gridPhotos == items)
        grid.toggleReview(items[2])
        precondition(grid.search?.sends == 1 && items.map(grid.reviewTick) == [true, false, true])
        _ = try grid.takeFound()
        precondition(Set(grid.toSend.map(\.id)) == ["person", "maybe"])
        try grid.loadReview()
        precondition(!grid.included(items[1]))
        print("One review grid sent only the ticked named and possible matches")
        let one = try example("later")
        try one.imported(on: "2025-12-01")
        let shots = [one.shot("named", ["mia"], "2025-12-02"), nameless(one, "a", "2025-12-03"), nameless(one, "b", "2025-12-04"), nameless(one, "c", "2025-12-05"),
                     nameless(one, "far", "2025-12-06"), nameless(one, "old", "2024-05-01"), nameless(one, "stranger", "2025-12-07")]
        looking.set(words: ["a": "family", "b": "unsure", "c": "unsure", "far": "cloud", "old": "family"])
        var w = try await open(one, shots)
        precondition(w.search?.isOn == true && w.search?.inDays == 5 && w.search?.inLibrary == 6 && w.search?.replaces == false)
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.unsure == ["b", "c"] || w.search?.unsure == ["c", "b"], "\(w.search?.unsure ?? [])")
        precondition(w.search?.sends == 1 && w.search?.progress.notHere == 1 && w.newPhotos.count == 1 && w.newTitle.contains("2") && w.hasTransfer && !w.nothingNew)
        // Seen large, one after the other. A tick there counts at once, and a second one takes it back.
        let row = w.search!.unsure
        precondition(w.search?.beside(row[0], 1) == row[1] && w.search?.beside(row[1], -1) == row[0])
        precondition(w.search?.beside(row[0], -1) == nil && w.search?.beside(row[1], 1) == nil && w.search?.beside("gone", 1) == nil)
        w.search?.choose("b")
        w.search?.choose("c")
        w.search?.choose("b")
        precondition(w.search?.chosen == ["c"])
        precondition(w.newTitle.contains("3"))
        // Going to Rules and back keeps the ticks, and asks about nothing twice.
        let asked = looking.questions
        w.stage = .rules
        precondition(w.search == nil)
        await w.preview()
        try await until("Not again") { w.search?.state == .finished }
        precondition(looking.questions == asked && w.search?.sends == 2 && w.search?.chosen == ["c"])
        // So does Start over. The app reads the library again, and everything is as it was.
        w.reset()
        w = try await open(one, shots)
        try await until("Not after Start over") { w.search?.state == .finished }
        precondition(looking.questions == asked && w.search?.chosen == ["c"])
        var missed = try w.takeFound()
        precondition(missed.map(\.id) == ["far"] && w.search == nil && Set(w.plan.ready.map(\.id)) == ["named", "a", "c"] && w.policy == w.history.policy)
        precondition(Set(w.toSend.filter(w.policy.recognizeOnAlbum).map(\.id)) == ["a", "c"], "Only these go without a name")
        var kept = try one.store.load()
        precondition(kept.policy.found == ["a", "c"] && kept.search?.since == LocalDay.date("2025-12-06")!.addingTimeInterval(36_000) && kept.search?.whole == false)

        // Send stops before the first photo. The preview is one click away and still has everything.
        (w.stage, w.sending, w.sendStopped, w.readAgain) = (.result, TransferProgress(), true, true)
        w.backToPreview()
        precondition(w.stage == .preview && !w.sendStopped && !w.readAgain && w.sending == nil)
        precondition(Set(w.toSend.map(\.id)) == ["named", "a", "c"] && w.hasTransfer && w.policy == w.history.policy)
        // After Start over, too.
        w.reset()
        w = try await open(one, shots)
        precondition(Set(w.toSend.map(\.id)) == ["named", "a", "c"] && looking.questions == asked)
        kept = try one.store.load()

        // "a" was sent, "c" was not. The next import takes "c" without a question, and nothing of the rest.
        kept.record(shots[0], as: .confirmed)
        kept.record(shots[1], as: .confirmed)
        try one.store.save(kept)
        w = try await open(one, shots)
        precondition(w.policy.found == ["c"] && w.newPhotos.map(\.id) == ["c"])
        // Photos only in iCloud: nothing is loaded before the person ticks it. The tick stays, and so do those under "Perhaps".
        let sky = try example("sky")
        try sky.imported(on: "2025-12-01")
        let clouds = [nameless(sky, "here", "2025-12-03"), nameless(sky, "far", "2025-12-04"), nameless(sky, "older", "2024-05-01")]
        looking.set(words: ["here": "unsure", "far": "cloud", "older": "cloud"])
        w = try await open(sky, clouds)
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.fromCloud == false && w.search?.progress.notHere == 1 && w.search?.unsure == ["here"])
        w.search?.choose("here")
        w.searchCloud(true)
        try await until("It does not look at iCloud") { w.search?.state == .finished }
        precondition(w.search?.progress.notHere == 0 && Set(w.search?.unsure ?? []) == ["here", "far"] && w.search?.chosen == ["here"])
        kept = try sky.store.load()
        precondition(kept.search?.cloud == true)
        w = try await open(sky, clouds)
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.fromCloud == true && w.search?.whole == false && w.search?.chosen == ["here"])
        // The whole library can mean thousands of downloads, so it needs a tick of its own.
        w.searchWhole(true)
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.fromCloud == false && w.search?.progress.notHere == 1 && w.search?.chosen == ["here"])
        w.searchCloud(true)
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.progress.notHere == 0 && w.search?.unsure.contains("older") == true)
        w.searchCloud(false)
        precondition(w.search?.fromCloud == false)
        try await until("It does not end") { w.search?.state == .finished }

        // iCloud cannot be reached: after eight failures one after the other nobody waits for it any more. One success begins anew.
        let tries = Counter()
        let copies = CloudCopies { shot in
            await tries.add()
            return shot.id == "good" ? .copy(Data(), guess: false) : .notHere
        }
        for id in (0..<7).map({ "\($0)" }) + ["good"] + (0..<20).map({ "\($0)" }) { _ = try await copies.picture(nameless(sky, id, "2025-12-03")) }
        let count = await tries.count
        precondition(count == 16, "\(count)")

        // Off is off, also for what was left. The choice stays.
        looking.set(words: ["a": "family", "b": "unsure", "c": "unsure", "far": "cloud", "old": "family"])
        w = try await open(one, shots)
        w.searchFamily(false)
        precondition(w.search?.state == .off && w.newPhotos.isEmpty && w.nothingNew)
        try saved()
        w = try await open(one, shots)
        precondition(w.search?.state == .off && w.search?.sends == 0)

        // The whole library, never by itself. It breaks off, says so, and the next search goes on in the whole library.
        let two = try example("whole")
        try two.imported(on: "2025-12-01")
        var many = (0..<30).map { nameless(two, "p\($0)", String(format: "2024-06-%02d", $0 + 1)) }
        looking.set(words: ["p29": "family"])
        w = try await open(two, many)
        try await until("Nothing to look at") { w.search?.state == .finished }
        precondition(w.search?.inDays == 0 && w.search?.inLibrary == 30 && w.search?.whole == false && w.nothingNew)
        looking.set(stopsAfter: looking.questions + 1)
        w.searchWhole(true)
        try await until("It does not break off") { w.search?.state == .silent }
        precondition(w.search?.progress.done == 8 && w.search?.sends == 1 && w.newTitle.contains("1"))
        missed = try w.takeFound()
        try saved()
        kept = try two.store.load()
        precondition(missed.isEmpty && w.plan.ready.map(\.id) == ["p29"] && kept.search?.whole == true && kept.search?.since == nil)
        kept.record(many[29], as: .confirmed)
        try two.store.save(kept)
        looking.set(stopsAfter: .max)
        // A new photo came. The chosen days are still only the chosen days.
        many.append(nameless(two, "new", "2025-12-05"))
        w = try await open(two, many)
        precondition(w.search?.whole == true && w.search?.inDays == 1 && w.search?.inLibrary == 30)
        try await until("It does not go on") { w.search?.state == .finished }
        precondition(w.search?.progress.all == 30 && w.search?.sends == 0 && w.nothingNew)
        // Finished with nothing to send: the next time begins with the chosen days again.
        w = try await open(two, many)
        precondition(w.search?.whole == false && w.search?.inDays == 1)
        try await until("It does not end") { w.search?.state == .finished }

        // The whole library breaks off with nothing to send. The choice is written down without Send, and so is the way back.
        let five = try example("nothing")
        try five.imported(on: "2025-12-01")
        let none = (0..<20).map { nameless(five, "q\($0)", String(format: "2024-07-%02d", $0 + 1)) } + [nameless(five, "today", "2025-12-05")]
        w = try await open(five, none)
        try await until("It does not end") { w.search?.state == .finished }
        looking.set(stopsAfter: looking.questions + 1)
        w.searchWhole(true)
        try await until("It does not break off") { w.search?.state == .silent }
        precondition(w.search?.sends == 0 && w.nothingNew)
        w = try await open(five, none)
        precondition(w.search?.whole == true && w.search?.inDays == 1 && w.search?.inLibrary == 21)
        w.searchWhole(false)
        try await until("It does not end") { w.search?.state == .finished }
        looking.set(stopsAfter: .max)
        w = try await open(five, none)
        precondition(w.search?.whole == false && w.search?.inDays == 1)

        // Send in the middle of a question: what is known goes, the rest is remembered.
        let three = try example("middle")
        try three.imported(on: "2025-12-01")
        let twelve = (1...12).map { nameless(three, "m\($0)", String(format: "2025-12-%02d", $0 + 1)) } + [three.shot("named", ["mia"], "2025-12-02")]
        // Stop with eight saved answers and four still in flight. A fresh
        // check asks only one more batch and restores the earlier match.
        let interrupted = try example("guided-stop")
        try interrupted.imported(on: "2025-12-01")
        let priorQuestions = looking.questions
        looking.set(words: ["m12": "family"])
        looking.pause(after: priorQuestions + 1)
        w = try await open(interrupted, twelve)
        w.guidedCheck = true
        try await until("Second batch was not held") { looking.questions == priorQuestions + 2 && w.search?.progress.done == 8 }
        precondition(w.canReviewNow && w.search?.sends == 1)
        w.stopSelectionCheck()
        precondition(w.stage == .rules && w.search == nil)
        looking.pause(after: .max)
        looking.set(words: [:], holds: true)
        await w.checkSelection()
        try await until("Saved batch was not reused") { w.search?.progress.done == 8 && looking.questions == priorQuestions + 3 }
        w.reviewSelectionNow()
        precondition(w.stage == .preview && !w.showMediaCheck && w.search?.isRunning == true)
        looking.set(holds: false)
        try await until("Stopped check did not resume") { w.search?.state == .finished }
        precondition(looking.questions == priorQuestions + 3 && w.search?.progress.done == 12 && w.search?.sends == 1)

        looking.set(holds: true)
        w = try await open(three, twelve)
        w.guidedCheck = true
        precondition(w.canReviewNow)
        w.reviewSelectionNow()
        precondition(!w.showMediaCheck && w.stage == .preview && w.search?.isRunning == true)
        print("Review keeps the search running and Stop reuses eight saved answers")
        precondition(w.search?.isRunning == true && w.hasTransfer)
        _ = try w.takeFound()
        looking.set(holds: false)
        kept = try three.store.load()
        precondition(kept.search?.since == twelve[0].date && w.plan.ready.map(\.id) == ["named"])
        try await Task.sleep(for: .milliseconds(50))
        precondition(w.search == nil, "A late answer came through")

        // The album does not know the family yet: one sentence. The choice of before stays until it does, then the box takes its place.
        let four = try example("learning")
        try four.imported(on: "2025-12-01")
        looking.set(knows: ["zoe"], words: ["n": "family"])
        let some = [nameless(four, "n", "2025-12-03")]
        w = try await open(four, some)
        precondition(w.search == FamilySearch(state: .learning) && !w.hasTransfer)
        w = try await open(four, some) { $0.policy.includeUnlabelled = true }
        precondition(w.search == nil && w.sendsNameless && w.plan.ready.count == 1)
        looking.set(knows: ["mia"])
        w = try await open(four, some)
        precondition(w.search?.isOn == true && w.search?.replaces == true && !w.sendsNameless && w.policy.includeUnlabelled == nil)
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.sends == 1 && w.newPhotos.isEmpty)

        // The same with "At least two", where the settings also know whether the album applies that rule.
        let six = try example("two")
        try six.imported(on: "2025-12-01")
        w = try await open(six, [nameless(six, "n", "2025-12-03")]) {
            $0.policy.minimum = 2
            $0.policy.includeUnlabelled = true
        }
        precondition(w.search?.isOn == true && w.search?.replaces == true && !w.sendsNameless && w.policy.albumEnforcesMinimum == nil)
        try await until("It does not end") { w.search?.state == .finished }
        _ = try w.takeFound()
        try saved()
        precondition(w.policy.found == ["n"] && w.policy.albumEnforcesMinimum == true && w.plan.ready.map(\.id) == ["n"])

        // A later import with an unknown day, because one photo never got through: on by itself all the same.
        let seven = try example("unknown day")
        try seven.imported(on: "2025-12-01", stuck: true)
        let before = try seven.store.load()
        precondition(before.nextStart(for: .photos) == nil && before.sentPhotos)
        looking.set(words: ["n": "family"])
        w = try await open(seven, [nameless(seven, "n", "2025-12-03")])
        precondition(w.search?.isOn == true, "A later import does not look for the family by itself")
        try await until("It does not end") { w.search?.state == .finished }
        precondition(w.search?.sends == 1)

        // A first import: off, because the names come first. Without a code there is no box.
        let first = try example("first"), wizard = Wizard()
        var history = History()
        history.policy.media = .photos
        history.policy.rules = ["mia": .include]
        try history.connect("http://127.0.0.1:8770/", album: album)
        history.policy.aliases = ["mia": "mia"]
        history.send(for: "mia", in: album)
        func start(_ history: History) async throws {
            try first.store.save(history)
            (wizard.store, wizard.history, wizard.address, wizard.policy) = (first.store, history, history.address, history.policy)
            wizard.source = SourceLibrary(package: first.package)
            wizard.searching.open = { _, _ in try looking.client() }
            wizard.acceptScan(Catalog(people: [first.mia], shots: [first.shot("x", ["mia"], "2025-12-01"), nameless(first, "n", "2025-12-03")]))
            wizard.album = album
            wizard.reviewed = true
            wizard.stage = .rules
            shown = nil
            await wizard.preview()
            shown = wizard
            precondition(wizard.stage == .preview)
            try await until("The album was not asked") { wizard.search?.state != .checking }
        }
        try await start(history)
        precondition(wizard.search?.state == .off && wizard.search?.inLibrary == 1 && wizard.search?.sends == 0)
        precondition(!wizard.searchNeedsCode && !wizard.searchUnanswered)
        // No answer: the page says so, and a second question can bring the box.
        wizard.searching.open = { _, _ in throw TransferError.connection }
        wizard.prepareSearch()
        precondition(wizard.search?.state == .checking)
        try await until("It does not give up") { wizard.search == nil }
        precondition(wizard.searchUnanswered)
        wizard.searching.open = { _, _ in try looking.client() }
        wizard.prepareSearch()
        precondition(!wizard.searchUnanswered)
        try await until("Not asked again") { wizard.search?.state == .off }
        history.send(for: nil, in: album)
        wizard.code.offered = true
        try await start(history)
        precondition(wizard.search == nil && wizard.searchNeedsCode && !wizard.searchUnanswered)
        wizard.enterCode()
        precondition(wizard.stage == .rules && wizard.code.open)
        // An album that takes no codes: nothing that nobody can do.
        wizard.code.offered = false
        precondition(!wizard.searchNeedsCode)
        print("Photos without names: the box, what it sends, the whole library, and where the next search goes on")
    }
}
#endif
