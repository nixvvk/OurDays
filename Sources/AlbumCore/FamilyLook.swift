import CoreGraphics
import Foundation

// Does a photo without a name show the family? This computer asks the album with a small copy and sends only those that do
// (docs/plans/preview-6-people-contract.md, section 10). LookList.swift keeps the answers.

public enum LookAnswer: String, Codable, Sendable {
    case family, unsure, no, refused
    /// From this Mac alone: no face, or a picture that cannot be opened. The album was not asked.
    case nobody
    /// The face reader failed while it had this copy.
    case failed
    /// No picture on this Mac when an import started. Asked about again every time.
    case away
}

/// For whom the album is asked. Codes of people in the album, no pets.
public struct LookFor: Codable, Equatable, Sendable {
    public let members, keepOut: [String]
    public let minimum: Int
    public init(members: [String], keepOut: [String], minimum: Int) {
        self.members = Set(members).sorted()
        self.keepOut = Set(keepOut).sorted()
        self.minimum = minimum
    }
}

extension Policy {
    /// What the album is asked for these rules. Somebody to keep out who is not in the album is unknown to it: such a photo then
    /// waits in Sort imports, as every photo with an unknown face.
    public func lookFor(in library: Catalog, album: AlbumInfo) -> LookFor {
        let people = Set(album.members.filter { $0.kind == "person" }.map(\.id)), cards = Dictionary(grouping: library.people, by: \.id)
        let out = blocked.compactMap { id in aliases[id] ?? cards[id]?.first.flatMap { album.match($0, previous: nil) } }
        return LookFor(members: chosenMembers.filter(people.contains), keepOut: out.filter(people.contains), minimum: minimum)
    }

    /// The photos of the chosen days in which nobody has a name, without everything that stays out anyway. `whole`: of all years.
    /// `since`: an earlier search did not get to all photos from this day on.
    public func lookable(_ shots: [Shot], whole: Bool = false, since: Date? = nil) -> [Shot] {
        var open = self
        open.includeUnlabelled = true
        open.minimum = 1                // the album counts the people itself
        open.found = nil
        open.startDate = min(open.startDate ?? .distantPast, since ?? .distantFuture)
        if whole { (open.startDate, open.endDate) = (.distantPast, nil) }
        return shots.filter { open.recognizeOnAlbum($0) && open.evaluate($0) == .ready }
    }
}

struct LookCopy: Sendable {
    let jpeg: Data
    let date: Date?
    let guess: Bool
}

enum LookReply: Equatable {
    case answers([LookAnswer], left: Int)
    case busy(Double), reader(Double), limit(Double), learning
}

extension AlbumClient {
    static let lookCopies = 8

    /// Whom the album can find on photos, about how many copies this computer may still ask today, and by which rule it is unsure.
    func findable() async throws -> (members: Set<String>, left: Int, rule: Int?) {
        struct Answer: Decodable { let members: [String]; let left: Int; let rule: Int? }
        guard member != nil else { return ([], 0, nil) }
        let answer = try decode(Answer.self, await request("import/look"))
        return (Set(answer.members), answer.left, answer.rule)
    }

    func look(at copies: [LookCopy], for people: LookFor, generation: Int, zone: TimeZone = .current) async throws -> LookReply {
        // Only with a key: an album without one must never see a copy.
        guard member != nil, let albumId, !copies.isEmpty, copies.count <= Self.lookCopies else { throw TransferError.contract }
        let head: [String: Any] = ["albumId": albumId, "generation": generation, "members": people.members, "keepOut": people.keepOut, "minimum": people.minimum,
                                   "pictures": copies.map { ["bytes": $0.jpeg.count, "date": $0.date.map { LocalDay.text($0, zone: zone) } ?? NSNull(), "guess": $0.guess] as [String: Any] }]
        var body = try JSONSerialization.data(withJSONObject: head)
        body.append(10)
        for copy in copies { body.append(copy.jpeg) }
        var request = URLRequest(url: address.url.appendingPathComponent("api/import/look"))
        request.httpMethod = "POST"
        request.httpBody = body
        request.timeoutInterval = 300   // a slow computer looks for a while before it says the first word
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        let (data, status) = try await exchange(request)
        struct Answer: Decodable { let answers: [LookAnswer]?; let left: Int?; let code: String?; let wait: Double? }
        let answer = try? JSONDecoder().decode(Answer.self, from: data)
        let wait = min(max(answer?.wait ?? 10, 1), 90_000)
        switch (status, answer?.code) {
        case (200, _):
            guard let answers = answer?.answers, answers.count == copies.count, let left = answer?.left,
                  !answers.contains(where: [.nobody, .failed, .away].contains) else { throw TransferError.contract }
            return .answers(answers, left: left)
        case (409, "learning"): return .learning
        case (409, _): throw TransferError.changed
        case (503, "busy"): return .busy(wait)
        case (503, "reader"): return .reader(wait)
        case (429, "limit"): return .limit(wait)
        case (408, _), (502, _), (503, _), (504, _): throw TransferError.connection
        default: throw TransferError.contract
        }
    }
}

/// One pass over the photos without names. It can be stopped at any moment and goes on where it was: every answer is written down at once.
public struct FamilyLook: Sendable {
    /// What this Mac found when it read a photo.
    public enum Picture: Sendable {
        case copy(Data, guess: Bool)
        /// No face, or no picture.
        case nobody
        /// Only in iCloud, and Photos has no small version here. It is loaded only when the person ticked that.
        case notHere
        /// Changed since this Mac read the photos, or not readable at this moment. The next pass tries again.
        case later

        /// `image`: upright. `guess`: its date may only be the day when somebody saved it.
        public init(_ image: CGImage, guess: Bool) {
            // When Apple's search for faces fails, the album looks.
            guard (try? SmallCopy.showsFace(image)) ?? true, let copy = SmallCopy.jpeg(image) else { self = .nobody; return }
            self = .copy(copy, guess: guess)
        }

        public init(file: Data) {
            guard let image = SmallCopy.image(from: file) else { self = .nobody; return }
            self.init(image, guess: !SmallCopy.hasDate(file))
        }
    }

    public enum End: Equatable, Sendable {
        case finished
        /// The album does not know anybody of this import well enough.
        case learning
        /// Enough for today. The pass goes on at this moment.
        case tomorrow(Date)
        /// The face reader of the album failed three times in a row.
        case broken
    }

    public struct Progress: Equatable, Sendable {
        public internal(set) var all = 0, done = 0, family = 0, unsure = 0, notHere = 0
        /// The album reads new photos first.
        public internal(set) var waits = false
        public init(all: Int = 0, done: Int = 0, family: Int = 0, unsure: Int = 0, notHere: Int = 0) {
            (self.all, self.done, self.family, self.unsure, self.notHere) = (all, done, family, unsure, notHere)
        }
    }

    public struct Result: Sendable {
        public let end: End
        /// Their ids. `unanswered`: not asked yet, or without an answer.
        public let family, unsure, unanswered: Set<String>
        public let progress: Progress
        /// Why the pass broke off. What was found before it is in here.
        public let error: Error?
    }

    let client: AlbumClient, generation: Int, people: LookFor, list: LookList
    let read: @Sendable (Shot) async throws -> Picture
    let update: @Sendable (Progress) -> Void
    /// Answers as they come, those of earlier passes first.
    public var noted: @Sendable ([String: LookAnswer]) -> Void = { _ in }
    /// Photos of which this Mac has no picture now, and how many imports missed them before.
    public var missed: @Sendable (String, Int) -> Void = { _, _ in }
    /// How many photos are read at the same time. More than one helps when they come from iCloud.
    public var readers = 1
    package var sleep: @Sendable (Double) async throws -> Void = { try await Task.sleep(for: .seconds($0)) }
    package var now: @Sendable () -> Date = { Date() }

    /// `album`: what the connected client said about itself. nil without a code: then nobody is asked.
    public init?(client: AlbumClient, album: AlbumInfo, people: LookFor, list: LookList,
                 read: @escaping @Sendable (Shot) async throws -> Picture, update: @escaping @Sendable (Progress) -> Void) {
        guard client.member != nil, let generation = album.generation, album.albumId == client.albumId else { return nil }
        (self.client, self.generation, self.people, self.list, self.read, self.update) = (client, generation, people, list, read, update)
    }

    /// Whether the album knows anybody of this import well enough to look for them.
    public func learned() async throws -> Bool { !(try await client.findable().members).isDisjoint(with: people.members) }

    public func run(_ shots: [Shot]) async throws -> Result {
        let result = try await pass(shots)
        if let error = result.error { throw error }
        return result
    }

    /// In the order of `shots`.
    private func pictures(_ shots: [Shot]) async throws -> [Picture] {
        if shots.count == 1 { return [try await read(shots[0])] }
        return try await withThrowingTaskGroup(of: (Int, Picture).self) { group in
            for (i, shot) in shots.enumerated() { group.addTask { (i, try await read(shot)) } }
            var found = [Int: Picture]()
            for try await (i, picture) in group { found[i] = picture }
            return shots.indices.compactMap { found[$0] }
        }
    }

    /// Like `run`, and a pass that breaks off still says what it found.
    public func pass(_ shots: [Shot]) async throws -> Result {
        var progress = Progress(), end = End.finished
        progress.all = shots.count
        var (known, left, rule) = try await client.findable()
        guard let albumId = client.albumId, !known.isDisjoint(with: people.members) else {
            return Result(end: .learning, family: [], unsure: [], unanswered: Set(shots.map(\.id)), progress: progress, error: nil)
        }
        let scope = LookScope(album: albumId, people: people, known: known, rule: rule)
        var answers = try list.load(), open = [Shot](), again = [Shot]()
        func count(_ answer: LookAnswer) {
            progress.done += 1
            if answer == .family { progress.family += 1 }
            if answer == .unsure { progress.unsure += 1 }
        }
        var before = [String: LookAnswer]()
        // Newest first: those are the photos that somebody waits for.
        for shot in shots.sorted(by: { ($0.date ?? .distantPast, $0.id) > ($1.date ?? .distantPast, $1.id) }) {
            if let answer = answers.answer(shot, scope) { count(answer); before[shot.id] = answer }
            else if answers.tries(shot) > 0 { again.append(shot) } else { open.append(shot) }
        }
        noted(before)
        update(progress)
        func note(_ found: [(Shot, LookAnswer)]) throws {
            try list.add(found, scope, to: &answers)
            for (_, answer) in found { count(answer) }
            noted(Dictionary(found.map { ($0.0.id, $0.1) }, uniquingKeysWith: { $1 }))
        }

        var failures = 0, answered = false, waiting = [(Shot, LookCopy)](), doubtful = [Shot]()
        // A copy that was there when the reader failed goes alone, after the others: only one of the eight may be broken.
        var queue = open.map { ($0, false) } + again.map { ($0, true) }
        queue.reverse()
        var error: Error?
        do {
            asking: while !queue.isEmpty || !waiting.isEmpty {
                let asksAgain = !waiting.isEmpty        // the same copies, after the album was busy
                let alone = queue.last?.1 == true, size = alone ? 1 : max(1, min(AlbumClient.lookCopies, left))
                while !asksAgain, waiting.count < size, queue.last?.1 == alone {
                    try Task.checkCancellation()
                    var next = [Shot]()
                    while next.count < min(max(1, readers), size - waiting.count), let (shot, single) = queue.last, single == alone {
                        next.append(shot)
                        queue.removeLast()
                    }
                    for (shot, picture) in zip(next, try await pictures(next)) {
                        switch picture {
                        case let .copy(jpeg, guess): waiting.append((shot, LookCopy(jpeg: jpeg, date: shot.date, guess: guess)))
                        case .nobody: try note([(shot, .nobody)])
                        case .notHere: progress.notHere += 1; missed(shot.id, answers.misses(shot))
                        case .later: missed(shot.id, answers.misses(shot))
                        }
                    }
                    update(progress)
                }
                guard !waiting.isEmpty else { continue }
                try Task.checkCancellation()
                switch try await client.look(at: waiting.map(\.1), for: people, generation: generation) {
                case let .answers(found, rest):
                    try note(doubtful.map { ($0, .failed) } + Array(zip(waiting.map(\.0), found)))
                    doubtful = []
                    (failures, answered, left, waiting) = (0, true, rest, [])
                case .reader:
                    // The second time is the last one for a photo, so it counts only when the reader works for others.
                    if alone { doubtful.append(waiting[0].0) } else { try note(waiting.map { ($0.0, .failed) }) }
                    waiting = []
                    failures += 1
                    if failures == 3 { end = .broken; break asking }
                case let .busy(seconds):
                    progress.waits = true
                    update(progress)
                    try await sleep(seconds)
                    progress.waits = false
                case let .limit(seconds):
                    // Fewer may still fit into this day.
                    if waiting.count > 1 {
                        let now = try await client.findable().left
                        if (1..<waiting.count).contains(now) {
                            queue += waiting[now...].reversed().map { ($0.0, false) }
                            waiting = Array(waiting[..<now])
                            continue
                        }
                    }
                    end = .tomorrow(now().addingTimeInterval(seconds))
                    break asking
                case .learning:
                    end = .learning
                    break asking
                }
                update(progress)
            }
            // Without any answer in this pass the reader itself may be broken, also when there were only one or two photos.
            if end == .finished, answered { try note(doubtful.map { ($0, .failed) }) }
        } catch let problem { error = problem }
        progress.waits = false
        var found = [LookAnswer: Set<String>](), unanswered = Set<String>()
        for shot in shots {
            if let answer = answers.answer(shot, scope), answer != .failed { found[answer, default: []].insert(shot.id) } else { unanswered.insert(shot.id) }
        }
        return Result(end: end, family: found[.family] ?? [], unsure: found[.unsure] ?? [], unanswered: unanswered, progress: progress, error: error)
    }
}
