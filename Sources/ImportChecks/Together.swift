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
        let selectedPetsOnly: String?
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
    precondition(table.cases.count >= 21)
    for row in table.cases {
        var shot = Shot(id: row.id, cards: Set(row.cards))
        shot.petCards = shot.cards.intersection(pets)
        shot.animal = row.pet
        policy.includePets = row.includePets
        // Detection fixtures explicitly simulate a search. Real Windows imports use labels only.
        policy.scanForPets = row.pet && row.includePets
        for (minimum, expected) in [(1,row.one), (2,row.two)] {
            policy.minimum = minimum
            shot.known = false
            // Windows retains its legacy automatic companion for unruled labels.
            let result = outcomes[row.selectedPetsOnly ?? expected]!
            var labelsOnly = shot
            labelsOnly.animal = nil
            let needsReview = result == .ready && policy.evaluate(labelsOnly) != .ready
            precondition(policy.needsPetReview(shot) == needsReview)
            for include in [false, true, false] {
                policy.includeUnlabelled = include
                precondition(policy.minimum == minimum)
                precondition(policy.evaluate(shot) == result, "\(row.id), minimum \(minimum)")
            }
            shot.known = true
            precondition(policy.evaluate(shot) == (result == .ready ? .known : result))
        }
    }
    var item = Shot(id: "sample", cards: ["a"])
    item.revision = Date()
    policy.includePets = true
    policy.scanForPets = true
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

// Exercise the real wire encoder with made-up detections. No images are scanned.
func checkPetTransfer(store: HistoryFile, file: CurrentFile, limits: Data) async throws {
    let discovery = Data(#"{"contract":2,"album":"Example","petScanReview":true,"members":[{"id":"a","kind":"person","name":"Sky","aliases":[]}]}"#.utf8)
    let client = try AlbumClient("https://album.invalid") { request in
        switch request.url!.path {
        case "/api/import/info": return (discovery, 200)
        case "/api/uploads/status": return (limits, 200)
        case "/api/import/known": return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches": return (Data(#"{"id":"11111111111111111111111111111111"}"#.utf8), 201)
        case let path where path.hasSuffix("/files"):
            precondition(request.value(forHTTPHeaderField: "X-Pet-Found") == "1")
            return (Data(), 202)
        case let path where path.hasSuffix("/finish"):
            let envelope = try JSONSerialization.jsonObject(with: request.httpBody!) as! [String:[[String:Any]]]
            let rows = envelope["photos"]!
            precondition(rows.count == 2 && rows.allSatisfy { $0["petFound"] as? Bool == true })
            precondition(rows[0]["members"] as? [String] == [] && rows[0]["pet"] as? Bool == true)
            precondition(rows[1]["members"] as? [String] == ["a"] && rows[1]["pet"] as? Bool == false)
            return (Data(#"{"added":0,"waiting":2,"alreadyInAlbum":0,"failed":0}"#.utf8), 200)
        default:
            return (Data(#"{"files":[{"id":"extra","status":"similar"},{"id":"together","status":"similar"}]}"#.utf8), 200)
        }
    }
    var history = History()
    history.connect("https://album.invalid")
    history.policy.rules["sky"] = .withOthers
    history.policy.aliases["sky"] = "a"
    history.policy.scanForPets = true
    var extra = Shot(id:"extra",cards:[])
    extra.revision = Date()
    extra.animal = true
    var companion = extra
    companion.id = "together"
    companion.cards = ["sky"]
    var transfer = Transfer(client:client,store:store,history:history,read:{ _ in file },update:{ _ in })
    let result = try await transfer.run([extra,companion],expected:client.info())
    let saved = try store.load()
    precondition(result.waiting == 2 && result.added == 0 && saved.receipts.count == 2)
    precondition(saved.receipts.values.allSatisfy { $0.result == .waiting })
    print("Private pet review passed for animal-only and Only together uploads")
}
