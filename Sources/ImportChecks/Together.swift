import AlbumCore
import Foundation

private struct Together: Decodable {
    struct Card: Decodable {
        let id, member, rule: String
        let pet: Bool?
    }
    struct Example: Decodable {
        let id, one, two: String
        let cards: [String]
        let pet, includePets: Bool
    }
    let cards: [Card]
    let cases: [Example]
}

func checkTogether(_ root: URL) throws {
    let file = root.appendingPathComponent("Fixtures/OnlyTogether.json")
    let table = try JSONDecoder().decode(Together.self, from: Data(contentsOf: file))
    var policy = Policy()
    let rules: [String: Rule] = ["include": .include, "neutral": .neutral, "exclude": .exclude,
                                  "withOthers": .withOthers]
    for card in table.cards {
        policy.rules[card.id] = rules[card.rule]!
        policy.aliases[card.id] = card.member
    }
    let pets = Set(table.cards.filter { $0.pet == true }.map(\.id))
    let outcomes: [String: Outcome] = ["ready": .ready, "noMatch": .noMatch,
                                        "onlyAlone": .onlyAlone, "blocked": .blocked]
    precondition(table.cases.count >= 20)
    for row in table.cases {
        var shot = Shot(id: row.id, cards: Set(row.cards))
        shot.petCards = shot.cards.intersection(pets)
        shot.animal = row.pet
        policy.includePets = row.includePets
        for (minimum, expected) in [(1,row.one), (2,row.two)] {
            policy.minimum = minimum
            shot.known = false
            let result = outcomes[expected]!
            precondition(policy.evaluate(shot) == result, "\(row.id), minimum \(minimum)")
            shot.known = true
            precondition(policy.evaluate(shot) == (result == .ready ? .known : result))
        }
    }
    var item = Shot(id: "sample", cards: ["a"])
    item.revision = Date()
    policy.includePets = true
    precondition(policy.needsPetCheck(item))
    item.cards.insert("c")
    precondition(!policy.needsPetCheck(item))
    item.cards = ["a"]
    policy.rules["a"] = .include
    policy.minimum = 1
    precondition(policy.conflicts == ["a", "a2"] && policy.evaluate(item) == .onlyAlone)
    policy.rules["a2"] = .exclude
    precondition(policy.evaluate(item) == .blocked && !policy.needsPetCheck(item))
    policy.rules["a2"] = .withOthers
    policy.rules["a"] = .withOthers
    let people = table.cards.map { Person(id: $0.id, name: $0.member) }
    var samples = (0..<30).map { Shot(id: "sample-\($0)", cards: ["a"]) }
    samples[0].hidden = true
    samples[1].screenshot = true
    samples[2].cards.insert("d")
    let plan = policy.plan(Catalog(people: people, shots: samples))
    precondition(plan[.onlyAlone] == 27 && plan.ready.isEmpty && plan.alone.count == 12)
    precondition(plan.alone.allSatisfy { policy.evaluate($0) == .onlyAlone })
    print("Shared selection cases passed at both minimums")
}
