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
    public var location: Coordinates?
    public var width = 0
    public var height = 0
    public var unnamed = false
    public var hidden = false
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
    case pause, hidden, blocked, noMatch = "no_match", skip, hold = "hold_local"
    case known = "already_present", ready
}

public struct Policy: Codable, Sendable, Equatable {
    public var includePets = false
    public var startDate: Date?
    public var rules = [String: Rule]()
    public var aliases = [String: String]()
    public var minimum = 1
    public var indexAvailable = true
    public var favoritesOnly = false
    public init() {}

    public var included: Set<String> { Set(rules.compactMap { $1 == .include ? $0 : nil }) }
    public var blocked: Set<String> { Set(rules.compactMap { $1 == .exclude ? $0 : nil }) }
    public func viaPet(_ shot: Shot) -> Bool {
        includePets && shot.animal == true && shot.cards.subtracting(shot.petCards).isDisjoint(with: included)
    }

    public func needsPetCheck(_ item: Shot) -> Bool {
        guard includePets, item.animal == nil, !item.screenshot, item.revision != nil else { return false }
        var candidate = item
        candidate.animal = true
        return viaPet(candidate) && evaluate(candidate) == .ready
    }

    public func evaluate(_ shot: Shot) -> Outcome {
        guard indexAvailable else { return .pause }
        if shot.hidden { return .hidden }
        var matches = Set<String>()
        for card in shot.cards {
            switch rules[card] {
            case .exclude: return .blocked
            case .include: if !shot.petCards.contains(card) { matches.insert(aliases[card] ?? card) }
            default: break
            }
        }
        guard matches.count >= max(1, minimum) || viaPet(shot) else { return .noMatch }
        if !includesDate(shot.date) { return .skip }
        if shot.rejected || shot.skippedAlbum || shot.screenshot
            || (favoritesOnly && !shot.favorite) { return .skip }
        if shot.needsReview { return .hold }
        return shot.known ? .known : .ready
    }

    public func plan(_ library: Catalog) -> Plan {
        var result = Plan()
        var checked = self
        let available = Set(library.people.map(\.id))
        checked.indexAvailable = indexAvailable && included.union(blocked).isSubset(of: available)
        result.paused = !checked.indexAvailable
        for item in library.shots {
            let reason = checked.evaluate(item)
            result.counts[reason, default: 0] += 1
            if reason == .ready {
                result.ready.append(item)
                if checked.viaPet(item) { result.pets += 1 }
                if item.unnamed { result.unnamed += 1 }
            }
        }
        return result
    }
}

public struct Plan: Sendable {
    public var paused = false
    public var ready = [Shot]()
    public var pets = 0
    public var unnamed = 0
    public var counts = [Outcome: Int]()
    public init() {}
    public subscript(_ outcome: Outcome) -> Int { counts[outcome, default: 0] }
}
