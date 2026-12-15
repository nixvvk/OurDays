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
    print("Shared selection cases passed at both minimums")
}
