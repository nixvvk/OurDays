import Foundation

public struct Person: Identifiable, Hashable, Sendable, Codable {
    public let id: String
    public let name: String
    public let pet: Bool
    public let unnamed: Bool
    public init(id: String, name: String, pet: Bool = false, unnamed: Bool = false) {
        self.unnamed = unnamed
        self.pet = pet
        self.id = id
        self.name = name
    }
}

public enum Rule: String, CaseIterable, Codable, Sendable {
    case include = "Include"
    case withOthers = "Only together"

    public var selected: Bool { self == .include || self == .withOthers }
    case neutral = "No rule"
    case exclude = "Keep out"
}

public struct Shot: Equatable, Sendable {
    public var id: String
    public var cards: Set<String>
    public var date: Date?
    public var revision: Date?
    public var petCards = Set<String>()
    public var animal: Bool?
    var googleLabels = false
    var fileSource = false
    var takeoutTimestamp: String?
    var guessedDate = false
    var fileTime: Date?
    public var location: Coordinates?
    public var width = 0
    public var height = 0
    public var unnamed = false
    /// From Apple Photos, and nobody in it has a name there.
    public var nameless = false
    public var hidden = false
    public var archived = false
    public var screenshot = false
    public var skippedAlbum = false
    public var rejected = false
    public var needsReview = false
    public var known = false
    public var favorite = false

    public init(id: String, cards: Set<String>) {
        self.id = id
        self.cards = cards
    }
}

public struct Catalog: Sendable {
    // Hints only for saved selections that lost all visible stills.
    public var unavailableNames = [String: String]()
    public var crops = FaceExamples()
    public var people: [Person]
    public var shots: [Shot]
    public var counts: [String: Int]
    public private(set) var pendingIndexCount = 0

    public init(people: [Person], indexedShots: [Shot], unmatched: Int) throws {
        // At most 1 missing per 100 visible stills means 99 matches per missing still.
        guard !indexedShots.isEmpty, unmatched >= 0, unmatched <= indexedShots.count / 99 else {
            throw ImportProblem.mismatch
        }
        self.init(people: people, shots: indexedShots)
        pendingIndexCount = unmatched
    }

    public init(people: [Person], shots: [Shot]) {
        self.people = people
        self.shots = shots
        var totals = [String: Int]()
        for shot in shots where !shot.hidden {
            for id in shot.cards { totals[id, default: 0] += 1 }
        }
        counts = totals
    }

    public static func example(refreshed: Bool = false) -> Catalog {
        let names = ["Mia", "Alex", "Sam", "Leo", "Jo", "Robin", "Pat", "Taylor"]
        let cards = names.enumerated().map { Person(id: "sample-\($0.offset)", name: $0.element) }
        var state: UInt64 = 1234
        func draw(_ outOf100: Int) -> Bool {
            state = state &* 6364136223846793005 &+ 1
            return Int(state >> 32) % 100 < outOf100
        }
        var shots = [Shot]()
        for i in 0..<18_632 {
            var ids = Set<String>()
            for (index, chance) in [15, 12, 10, 9, 4, 3, 3, 2].enumerated() where draw(chance) {
                ids.insert(cards[index].id)
            }
            let missing = !refreshed && ids.remove(cards[7].id) != nil
            var item = Shot(id: "demo-\(i)", cards: ids)
            item.unnamed = draw(16) || missing
            item.screenshot = draw(6)
            item.hidden = draw(2)
            item.favorite = draw(17)
            item.known = draw(7)
            item.needsReview = draw(2)
            shots.append(item)
        }
        return Catalog(people: Array(cards.prefix(refreshed ? 8 : 7)), shots: shots)
    }
}

public enum Outcome: String, CaseIterable, Sendable {
    case pause, hidden, blocked, onlyAlone, noMatch = "no_match", skip, hold = "hold_local"
    case known = "already_present", ready
}

public struct Policy: Codable, Sendable, Equatable {
    public var includePets = true
    // Older histories recorded only the named pet preference. Never infer
    // consent to read additional previews from that switch.
    public var scanForPets: Bool?
    public var scansPets: Bool { scanForPets == true }
    public var takeoutKinds: [String:Bool]?
    public func typed(_ catalog: Catalog) -> Catalog {
        guard let kinds = takeoutKinds, !kinds.isEmpty else { return catalog }
        let pets = Set(kinds.compactMap { $1 ? $0 : nil })
        var result = catalog
        result.people = catalog.people.map { card in
            pets.contains(card.id) ? Person(id:card.id, name:card.name, pet:true) : card
        }
        for i in result.shots.indices where result.shots[i].googleLabels {
            result.shots[i].petCards = result.shots[i].cards.intersection(pets)
        }
        return result
    }
    public var startDate: Date?
    public var endDate: Date?
    var ownDates: DateRange?                   // the person's own range while the app proposes one, see LastImport.swift
    public var media: MediaChoice?
    public var longVideos: Bool?
    public var leftOutApps: Set<String>?        // videos from these apps stay out; `VideoApp.unknown` for the ones without one
    public var peopleVideosOnly: Bool?          // Mac: send only videos in which Photos found at least one person; never sent to album
    public var rules = [String: Rule]() { didSet { pruneMemberChoices() } }
    public var aliases = [String: String]() { didSet { pruneMemberChoices() } }
    // Local to the saved policy for this album. A missing field in older
    // histories means undecided, never permission to create a member.
    private var requestedGroups: [String: String]?

    private mutating func pruneMemberChoices() {
        guard let groups = requestedGroups else { return }
        let kept = groups.filter { rules[$0.key]?.selected == true && aliases[$0.key] == nil }
        requestedGroups = kept.isEmpty ? nil : kept
    }

    public mutating func forgetMemberChoice(_ id: String) {
        requestedGroups?[id] = nil
        if requestedGroups?.isEmpty == true { requestedGroups = nil }
    }

    func canPropose(_ card: Person) -> Bool {
        !card.unnamed && rules[card.id]?.selected == true && aliases[card.id] == nil && (!card.pet || includePets)
    }

    public func requestedGroup(for card: Person) -> String? {
        guard canPropose(card), let group = requestedGroups?[card.id],
              card.pet ? group == "pets" : ["family", "relatives", "friends"].contains(group) else { return nil }
        return group
    }

    public mutating func requestMember(_ card: Person, group: String? = nil) {
        guard canPropose(card) else { return }
        let target = group ?? (card.pet ? "pets" : "family")
        guard card.pet ? target == "pets" : ["family", "relatives", "friends"].contains(target) else { return }
        if requestedGroups == nil { requestedGroups = [:] }
        requestedGroups?[card.id] = target
    }

    public mutating func requestAllUndecided(_ cards: [Person]) {
        for card in cards where requestedGroup(for: card) == nil { requestMember(card) }
    }

    public func memberRequests(for cards: [Person], library: String) throws -> [NewMember] {
        try cards.map { card in
            guard let group = requestedGroup(for: card) else { throw TransferError.disabled }
            return try NewMember(card: card, group: group, library: library)
        }
    }
    public var minimum = 1
    // Empty Include in a normal library still means nothing was selected.
    public var includeUnlabelled: Bool?
    /// Photos without names that go to the album in this import: it found the family on them, or the person chose them (FamilyLook.swift).
    /// They may be older than the chosen days.
    public var found: Set<String>?
    // Snapshot for rechecking a preview. Transfer also verifies the live album.
    public var albumEnforcesMinimum: Bool?
    public var allowsRecognition: Bool {
        includeUnlabelled == true && (minimum == 1 || (minimum == 2 && albumEnforcesMinimum == true))
    }
    public func isFound(_ shot: Shot) -> Bool {
        found?.contains(shot.id) == true && shot.nameless && selectedCards(in: shot).isEmpty && !hasPet(shot)
            && (minimum == 1 || minimum == 2 && albumEnforcesMinimum == true)
    }
    public func recognizeOnAlbum(_ shot: Shot) -> Bool {
        if isFound(shot) { return true }
        guard allowsRecognition else { return false }
        return namelessInDays(shot) || shot.fileSource && shot.cards.isEmpty && shot.petCards.isEmpty && !hasPet(shot)
    }
    public var indexAvailable = true
    public var favoritesOnly = false
    // A missing value is also how older histories stored the original default.
    public var skipArchived: Bool?
    public var includesArchived: Bool { skipArchived == false }
    public func permitsSource(_ shot: Shot) -> Bool {
        !shot.hidden && (!shot.archived || includesArchived)
    }
    public init() {}

    public var included: Set<String> { Set(rules.compactMap { $1.selected ? $0 : nil }) }
    public var blocked: Set<String> { Set(rules.compactMap { $1 == .exclude ? $0 : nil }) }

    public var conflicts: Set<String> {
        let linked = Dictionary(grouping: aliases.keys, by: { aliases[$0]! })
        return Set(linked.values.filter { Set($0.map { rules[$0] ?? .neutral }).count > 1 }.flatMap { $0 })
    }

    /// Keep a veto across aliases. The wizard also requires resolving differences before send.
    func effectiveRule(_ card: String) -> Rule {
        let own = rules[card] ?? .neutral
        guard let member = aliases[card] else { return own }
        let choices = Set(aliases.compactMap { $0.value == member ? rules[$0.key] ?? .neutral : nil })
        return [.exclude, .neutral, .withOthers, .include].first(where: choices.contains) ?? own
    }

    func hasPet(_ shot: Shot) -> Bool {
        if !shot.petCards.isEmpty {
            return includePets && shot.petCards.contains { effectiveRule($0).selected }
        }
        guard scansPets, shot.animal == true else { return false }
        // Google does not say whether a label represents the same pet Vision found.
        if shot.googleLabels && selectedCards(in: shot).contains(where: { takeoutKinds?[$0] == nil }) {
            return false
        }
        return true
    }

    public func selectedCards(in shot: Shot) -> Set<String> {
        shot.cards.filter { effectiveRule($0).selected && (includePets || !shot.petCards.contains($0)) }
    }

    public func viaPet(_ shot: Shot) -> Bool {
        hasPet(shot) && selectedCards(in: shot).subtracting(shot.petCards).isEmpty
    }

    public func needsPetCheck(_ item: Shot) -> Bool {
        guard scansPets, item.animal == nil, item.petCards.isEmpty, item.revision != nil else { return false }
        var candidate = item
        candidate.animal = true
        return evaluate(item) != .ready && evaluate(candidate) == .ready
    }

    // A detected animal can be the deciding second participant too.
    public func needsPetReview(_ item: Shot) -> Bool {
        guard scansPets, item.animal == true, item.petCards.isEmpty, evaluate(item) == .ready else { return false }
        var original = item
        original.animal = nil
        return evaluate(original) != .ready
    }

    public func evaluate(_ shot: Shot) -> Outcome {
        guard indexAvailable else { return .pause }
        if shot.hidden { return .hidden }
        var matches = Set<String>()
        var restricted = false
        for card in shot.cards {
            let rule = effectiveRule(card)
            if rule == .exclude { return .blocked }
            if rule.selected && !shot.petCards.contains(card) {
                matches.insert(aliases[card] ?? card)
                restricted = restricted || rule == .withOthers
            }
        }
        let count = matches.count + (hasPet(shot) ? 1 : 0)
        let alone = restricted && count == 1
        guard alone || count >= max(1, minimum) || recognizeOnAlbum(shot) else { return .noMatch }
        if !includesDate(shot.date) && !isFound(shot) { return .skip }
        if shot.rejected || shot.skippedAlbum || shot.screenshot || !permitsSource(shot)
            || (favoritesOnly && !shot.favorite) { return .skip }
        if shot.needsReview { return .hold }
        if alone { return .onlyAlone }
        return shot.known ? .known : .ready
    }

    public func plan(_ library: Catalog) -> Plan {
        var result = Plan()
        var checked = self
        let available = Set(library.people.map(\.id))
        checked.indexAvailable = indexAvailable && included.union(blocked).isSubset(of: available)
        result.paused = !checked.indexAvailable
        let unnamedCards = Set(library.people.filter(\.unnamed).map(\.id))
        for item in library.shots {
            let reason = checked.evaluate(item)
            if checked.scansPets && checked.needsPetCheck(item) { result.petCandidates += 1 }
            result.counts[reason, default: 0] += 1
            let left = reason == .noMatch && checked.passesButPeople(item)
            if left { result.dated.add(item, unnamed: unnamedCards) }
            if (left || reason == .ready) && checked.namelessInDays(item) { result.nameless.add(item) }
            if reason == .onlyAlone {
                let position = Int.random(in: 0..<result.counts[reason, default: 1])
                if result.alone.count < 12 { result.alone.append(item) }
                else if position < 12 { result.alone[position] = item }
            }
            if reason == .ready {
                result.ready.append(item)
                if checked.needsPetReview(item) { result.petReviews += 1 }
                else if checked.viaPet(item) { result.pets += 1 }
                if item.unnamed { result.unnamed += 1 }
            }
        }
        return result
    }
}

public struct Plan: Sendable {
    public var paused = false
    public var ready = [Shot]()
    public var alone = [Shot]()
    public var dated = DatedLeftOut()
    public var nameless = NamelessShots()
    public var pets = 0
    public var petReviews = 0
    public var petCandidates = 0
    public var unnamed = 0
    public var counts = [Outcome: Int]()
    public init() {}
    public subscript(_ outcome: Outcome) -> Int { counts[outcome, default: 0] }
}
