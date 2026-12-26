import AlbumCore
import Foundation

/// An album that looks at small copies. A copy here is only a word, and the album answers by it.
private final class LookAlbum: @unchecked Sendable {
    struct Question { let head: [String: Any]; let words: [String] }
    let album = CodeAlbum(), keys = MemoryKeys(), lock = NSLock()
    var members = ["anna"], left = 10_000
    /// Not every album says it.
    var rule: Int?
    var questions = [Question](), reads = [String](), sleeps = [Double](), seen = [FamilyLook.Progress]()
    /// Refusals for the next questions, first one first.
    var refusals = [(Int, [String: Any])]()
    var stopsAfter = Int.max
    /// The reader fails when it sees this word.
    var poison: String?

    init() {
        album.raw = { [unowned self] request in
            guard request.url!.path == "/api/import/look" else { return nil }
            func json(_ value: [String: Any], _ status: Int = 200) throws -> (Data, Int) { (try JSONSerialization.data(withJSONObject: value), status) }
            precondition(request.url!.scheme == "https" && request.url!.port == 8780 && request.value(forHTTPHeaderField: "Authorization") != nil)
            guard request.httpMethod == "POST" else { return try json(["members": self.members, "left": self.left].merging(self.rule.map { ["rule": $0] } ?? [:]) { $1 }) }
            precondition(request.value(forHTTPHeaderField: "Content-Type") == "application/octet-stream" && request.timeoutInterval == 300)
            let body = request.httpBody!, line = body.firstIndex(of: 10)!
            let head = try JSONSerialization.jsonObject(with: body[..<line]) as! [String: Any]
            var at = body.index(after: line), words = [String]()
            for picture in head["pictures"] as! [[String: Any]] {
                let end = at + (picture["bytes"] as! Int)
                words.append(String(decoding: body[at..<end], as: UTF8.self))
                at = end
            }
            precondition(at == body.endIndex && line < 16_384 && (1...8).contains(words.count))
            self.questions.append(Question(head: head, words: words))
            if self.questions.count > self.stopsAfter { throw TransferError.connection }
            if !self.refusals.isEmpty {
                let (status, value) = self.refusals.removeFirst()
                self.left = value["leaves"] as? Int ?? self.left
                return try json(value, status)
            }
            if let poison = self.poison, words.contains(poison) { return try json(["code": "reader", "wait": 60], 503) }
            if words.count > self.left { return try json(["code": "limit", "wait": 3600], 429) }
            self.left -= words.count
            return try json(["answers": words.map { ["family", "unsure", "no", "refused"].contains($0) ? $0 : "no" }, "left": self.left])
        }
    }

    func pass(_ shots: [Shot], _ list: LookList, people: LookFor = LookFor(members: ["anna", "ben"], keepOut: ["zoe"], minimum: 1),
              words: [String: String] = [:], notes: Notes = Notes(), whole: Bool = false, readers: Int = 1) async throws -> FamilyLook.Result {
        (questions, reads, sleeps, seen) = ([], [], [], [])
        album.usedBy = nil
        let open = try album.open()
        let (client, info) = try await open.connect(code: album.code, computer: "", info: try await open.info(), keys: keys, wire: album.wire)
        var look = FamilyLook(client: client, album: info, people: people, list: list, read: { [self] shot in
            lock.withLock { reads.append(shot.id) }
            // With several readers the first ones are the slowest, so that a wrong order shows.
            if readers > 1 { try await Task.sleep(for: .milliseconds([15, 10, 5, 0][lock.withLock { reads.count } % 4])) }
            switch words[shot.id] ?? "no" {
            case "nobody": return .nobody
            case "cloud": return .notHere
            case "changed": return .later
            case let word: return .copy(Data(word.utf8), guess: word == "unsure")
            }
        }, update: { [self] in seen.append($0) })!
        look.readers = readers
        look.sleep = { [self] in sleeps.append($0) }
        look.now = { Date(timeIntervalSince1970: 1_000_000) }
        look.noted = { notes.answers.merge($0) { $1 } }
        look.missed = { id, before in notes.missed.append("\(id) \(before)") }
        return whole ? try await look.pass(shots) : try await look.run(shots)
    }
}

/// What a window hears while a pass runs.
private final class Notes: @unchecked Sendable { var answers = [String: LookAnswer](), missed = [String]() }

private func shot(_ number: Int, revision: Double = 5) -> Shot {
    var shot = Shot(id: String(format: "photo/%03d", number), cards: [])
    shot.date = LocalDay.date("2024-05-01")!.addingTimeInterval(Double(number) * 86_400 + 43_200)
    shot.revision = Date(timeIntervalSince1970: revision)
    return shot
}

private func holds(_ fact: Bool, _ note: String = "", line: UInt = #line) { precondition(fact, "line \(line) \(note)") }

/// Photos that the search found go through the usual rules: nothing else gets in with them.
private func checkFound() {
    var policy = Policy()
    policy.rules = ["a": .include]
    policy.startDate = LocalDay.date("2024-05-05")
    var old = shot(0), hidden = shot(1), named = shot(2), other = shot(3)
    old.nameless = true
    (hidden.nameless, hidden.hidden) = (true, true)
    named = Shot(id: named.id, cards: ["b"])
    other.nameless = true
    holds(policy.evaluate(old) == .noMatch && !policy.recognizeOnAlbum(old))
    policy.found = [old.id, hidden.id, named.id]
    holds(policy.evaluate(old) == .ready && policy.recognizeOnAlbum(old), "older than the chosen days")
    holds(policy.evaluate(hidden) != .ready && policy.evaluate(named) != .ready && policy.evaluate(other) != .ready)
    policy.minimum = 2
    holds(policy.evaluate(old) != .ready, "the album has to know the rule about two people")
    policy.albumEnforcesMinimum = true
    holds(policy.evaluate(old) == .ready)
    let days = policy.lookable([old, hidden, named, other]).map(\.id), since = policy.lookable([old, other], since: old.date).map(\.id)
    holds(days.isEmpty && since == [old.id, other.id] && policy.lookable([old, hidden, other], whole: true).count == 2)
    policy.startDate = nil
    holds(policy.lookable([old, other]).count == 2, "all dates")
}

func checkFamilyLook() async throws {
    checkFound()
    let base = FileManager.default.temporaryDirectory.appendingPathComponent("family-look-" + UUID().uuidString)
    try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: base) }
    /// Each name is a photo library of its own.
    func list(_ name: String) throws -> (LookList, URL) {
        let library = base.appendingPathComponent(name)
        try FileManager.default.createDirectory(at: library, withIntermediateDirectories: true)
        let store = try HistoryFile(package: library, root: base)
        return (store.looks, store.looks.file)
    }
    let ten = (0..<10).map { shot($0) }, id = ten.map(\.id)

    // Newest first, eight at a time. A photo without a face and one that is only in iCloud are not sent.
    do {
        let album = LookAlbum(), (answers, file) = try list("order")
        let words = [id[9]: "family", id[8]: "nobody", id[7]: "cloud", id[6]: "unsure", id[5]: "refused", id[0]: "changed"]
        let result = try await album.pass(ten.shuffled(), answers, words: words)
        holds(album.questions.map(\.words) == [["family", "unsure", "refused", "no", "no", "no", "no"]], "\(album.questions.map(\.words))")
        let head = album.questions[0].head, pictures = head["pictures"] as! [[String: Any]]
        holds(Set(head.keys) == ["albumId", "generation", "members", "keepOut", "minimum", "pictures"] && Set(pictures[0].keys) == ["bytes", "date", "guess"])
        holds(head["members"] as? [String] == ["anna", "ben"] && head["keepOut"] as? [String] == ["zoe"] && head["generation"] as? Int == 3)
        holds(pictures[0]["date"] as? String == "2024-05-10" && pictures[0]["guess"] as? Bool == false && pictures[1]["guess"] as? Bool == true)
        holds(result.end == .finished && result.family == [id[9]] && result.unsure == [id[6]] && result.unanswered == [id[7], id[0]])
        let last = album.seen.last!
        holds(last == result.progress && last.all == 10 && last.done == 8 && last.family == 1 && last.unsure == 1 && last.notHere == 1)

        // The list: only for this user, and with nothing of the picture.
        holds(try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? Int == 0o600)
        holds(try String(contentsOf: file, encoding: .utf8).split(separator: "\n").count == 9)
        // Again: only those that could not be read. After a change, that photo as well.
        var again = try await album.pass(ten, answers, words: words)
        holds(album.reads == [id[7], id[0]] && album.questions.isEmpty && again.family == [id[9]] && again.progress.done == 8)
        var changed = ten
        changed[9] = shot(9, revision: 6)
        again = try await album.pass(changed, answers, words: [id[7]: "cloud", id[9]: "no"])
        holds(album.reads == [id[9], id[7], id[0]] && again.family.isEmpty)
    }

    // Without a code nobody is asked.
    do {
        let album = LookAlbum(), open = try album.album.open(), info = try await open.info()
        holds(FamilyLook(client: open, album: info, people: LookFor(members: ["anna"], keepOut: [], minimum: 1), list: try list("open").0,
                         read: { _ in preconditionFailure() }, update: { _ in }) == nil)
    }

    // Somebody new whom the album can find: "no" and "unsure" are asked again. Other rules: everything.
    do {
        let album = LookAlbum(), (answers, _) = try list("known"), three = Array(ten[..<3])
        let words = [id[0]: "family", id[1]: "unsure", id[2]: "no"]
        _ = try await album.pass(three, answers, words: words)
        album.members = ["anna", "ben"]
        _ = try await album.pass(three, answers, words: words)
        holds(album.reads == [id[2], id[1]])
        album.members = ["anna", "ben", "zoe"]
        _ = try await album.pass(three, answers, words: words)
        holds(album.reads.count == 3)
        album.members = ["anna", "ben", "zoe", "stranger"]
        _ = try await album.pass(three, answers, words: words)
        holds(album.reads.isEmpty)
        // The album is unsure by another rule than before: only those photos are asked about again, and once.
        album.rule = 2
        _ = try await album.pass(three, answers, words: words)
        holds(album.reads == [id[1]])
        _ = try await album.pass(three, answers, words: words)
        holds(album.reads.isEmpty)
        _ = try await album.pass(three, answers, people: LookFor(members: ["anna", "ben"], keepOut: ["zoe"], minimum: 2), words: words)
        holds(album.reads.count == 3)
        // Nobody of this import is known well enough: no photo is even read.
        album.members = ["stranger"]
        let none = try await album.pass(three, answers, words: words)
        holds(none.end == .learning && album.reads.isEmpty && none.unanswered.count == 3 && none.family.isEmpty)
    }

    // A connection that breaks: what was answered stays, and the next pass goes on after it. So does a line that was cut off.
    do {
        let album = LookAlbum(), (answers, file) = try list("stop"), twenty = (0..<20).map { shot($0) }
        album.stopsAfter = 1
        do { _ = try await album.pass(twenty, answers); preconditionFailure("It should have stopped") } catch TransferError.connection {}
        album.stopsAfter = .max
        var data = try Data(contentsOf: file)
        data.removeLast(5)
        try data.write(to: file)
        let result = try await album.pass(twenty, answers)
        holds(album.reads.count == 13 && album.reads.first == twenty[12].id && result.end == .finished && result.unanswered.isEmpty, "\(album.reads)")
        holds(try String(contentsOf: file, encoding: .utf8).split(separator: "\n").count == 21)
        holds(try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? Int == 0o600)
    }

    // A pass that breaks off says what it found until then. Stopping is such a case.
    do {
        let album = LookAlbum(), twenty = (0..<20).map { shot($0) }, seen = Notes()
        album.stopsAfter = 1
        let result = try await album.pass(twenty, try list("part").0, words: [twenty[18].id: "family", twenty[19].id: "cloud"], notes: seen, whole: true)
        guard case TransferError.connection? = result.error else { preconditionFailure("\(String(describing: result.error))") }
        holds(result.family == [twenty[18].id] && result.unanswered.count == 12)
        holds(seen.answers.count == 8 && seen.answers[twenty[18].id] == .family && seen.missed == [twenty[19].id + " 0"])

        album.stopsAfter = .max
        // What the history remembers: the oldest photo without an answer. One that three imports did not find on this Mac no longer counts.
        let (answers, _) = try list("away"), two = [shot(0), shot(1)], away = [two[0].id: "cloud"]
        var memory = SearchMemory()
        memory.began(whole: false, open: twenty, days: Set(twenty.map(\.id)), missed: [:])
        holds(memory.since == twenty[0].date && !memory.whole)
        // After the whole library only the chosen days decide about the day.
        memory.began(whole: true, open: twenty, days: [twenty[18].id, twenty[19].id], missed: [:])
        holds(memory.since == twenty[18].date && memory.whole)
        memory.began(whole: true, open: twenty, days: [], missed: [:])
        holds(memory.since == nil && memory.whole)
        for before in 0..<4 {
            let notes = Notes()
            _ = try await album.pass(two, answers, words: away, notes: notes)
            holds(notes.missed == ["\(two[0].id) \(before)"], "\(notes.missed)")
            try answers.missed([two[0]])
            memory.began(whole: true, open: [two[0]], days: [two[0].id], missed: [two[0].id: before])
            holds((memory.since == two[0].date) == (before < 2) && memory.whole == (before < 2))
        }
        // As soon as it is here, it is looked at like any other.
        holds(try await album.pass(two, answers, words: [two[0].id: "family"]).family == [two[0].id])
    }

    // Four at a time: every answer belongs to its photo, and the album still gets eight at a time.
    do {
        let album = LookAlbum(), twenty = (0..<20).map { shot($0) }, notes = Notes()
        let words = [twenty[19].id: "cloud", twenty[17].id: "family", twenty[16].id: "nobody", twenty[9].id: "unsure", twenty[2].id: "family", twenty[0].id: "changed"]
        let result = try await album.pass(twenty, try list("four").0, words: words, notes: notes, readers: 4)
        holds(result.family == [twenty[17].id, twenty[2].id] && result.unsure == [twenty[9].id] && result.unanswered == [twenty[19].id, twenty[0].id])
        holds(album.reads.count == 20 && album.questions.map(\.words.count) == [8, 8, 1] && result.progress.notHere == 1, "\(album.questions.map(\.words.count))")
        holds(notes.missed == [twenty[19].id + " 0", twenty[0].id + " 0"], "\(notes.missed)")
    }

    // Busy: the same copies once more, after the time the album asked for. They are not read again.
    do {
        let album = LookAlbum()
        album.refusals = [(503, ["code": "busy", "wait": 7]), (503, ["code": "busy", "wait": 20])]
        let result = try await album.pass(ten, list("busy").0)
        holds(album.sleeps == [7, 20] && album.questions.map(\.words.count) == [8, 8, 8, 2] && album.reads.count == 10 && result.end == .finished)
        holds(album.seen.contains { $0.waits } && !result.progress.waits)
        // The family changed meanwhile: stop, as an import does.
        album.refusals = [(409, ["code": "refresh"])]
        do { _ = try await album.pass(ten, list("refresh").0); preconditionFailure("It should have stopped") } catch TransferError.changed {}
        album.refusals = [(409, ["code": "learning"])]
        holds(try await album.pass(ten, list("learning").0).end == .learning)
        // Too few answers are none.
        album.refusals = [(200, ["answers": ["family"], "left": 5])]
        do { _ = try await album.pass(ten, list("few").0); preconditionFailure("It should have stopped") } catch TransferError.contract {}
    }

    // The limit of a day: as many as still fit, then the moment when it goes on.
    do {
        let album = LookAlbum(), (answers, _) = try list("limit")
        album.left = 3
        var result = try await album.pass(ten, answers)
        holds(result.end == .tomorrow(Date(timeIntervalSince1970: 1_003_600)) && result.unanswered.count == 7, "\(result.end)")
        album.left = 100
        result = try await album.pass(ten, answers)
        holds(result.end == .finished && album.reads.count == 7)
        // Another program with the same key took some of them in between.
        let two = LookAlbum()
        two.refusals = [(429, ["code": "limit", "wait": 60, "leaves": 5])]
        result = try await two.pass(ten, list("shared").0)
        holds(two.questions.map(\.words.count) == [8, 5, 1], "\(two.questions.map(\.words.count))")
        holds(result.unanswered.count == 5)
    }

    // One broken picture: its seven neighbours get their answers one by one at the next import, and it never comes back until it changes.
    do {
        let album = LookAlbum(), (answers, _) = try list("broken"), words = [id[4]: "poison"]
        album.poison = "poison"
        var result = try await album.pass(ten, answers, words: words)
        holds(result.end == .finished && result.unanswered.count == 8 && album.questions.map(\.words.count) == [8, 2])
        // Alone with a reader that says nothing at all: no second try is counted, however often.
        for _ in 0..<3 {
            result = try await album.pass([ten[4]], answers, words: words)
            holds(album.questions.count == 1 && result.end == .finished && result.unanswered == [id[4]])
        }
        result = try await album.pass(ten, answers, words: words)
        holds(album.questions.allSatisfy { $0.words.count == 1 } && album.questions.count == 8 && result.unanswered == [id[4]] && result.end == .finished)
        result = try await album.pass(ten, answers, words: words)
        holds(album.reads.isEmpty && result.unanswered == [id[4]])
        var changed = ten
        changed[4] = shot(4, revision: 9)
        result = try await album.pass(changed, answers)
        holds(album.reads == [id[4]] && result.unanswered.isEmpty)
    }

    // A reader that is broken for everything: stop after three, and no photo is given up for it.
    do {
        let album = LookAlbum(), (answers, _) = try list("reader"), many = (0..<40).map { shot($0) }
        album.poison = "no"
        for _ in 0..<4 {
            let result = try await album.pass(many, answers)
            holds(result.end == .broken && album.questions.count == 3 && result.unanswered.count == 40)
        }
        album.poison = nil
        let result = try await album.pass(many, answers)
        holds(result.end == .finished && result.unanswered.isEmpty && album.reads.count == 40)
    }
    print("Photos without names: asked with the key only, answers kept, and a stopped pass goes on")
}
