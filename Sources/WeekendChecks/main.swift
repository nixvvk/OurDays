import AlbumCore
import Foundation

// Only the accompanying test server on loopback. Never ask for Photos access.
struct Weekend: Decodable {
    struct Frame: Decodable {
        let id, camera, takenAt: String
        let members: [String]
        let latitude, longitude: Double
        let pet, late: Bool
    }
    let photos: [Frame]
}

guard CommandLine.arguments.count == 3, let port = UInt16(CommandLine.arguments[1]), port > 1024
else { fatalError("Run bash scripts/check-weekend.sh") }
let folder = URL(fileURLWithPath: CommandLine.arguments[2])
let albumClient = try AlbumClient("http://127.0.0.1:\(port)")
let album = try await albumClient.info()
let fixture = try JSONDecoder().decode(Weekend.self, from: Data(contentsOf: folder.appendingPathComponent("weekend.json")))
let people = album.members.map { Person(id: $0.id, name: $0.name, pet: $0.kind == "pet") }
let pets = Set(people.filter(\.pet).map(\.id))
let parser = ISO8601DateFormatter()
var sources = Set<String>()

for (camera, late) in [("a", false), ("b", false), ("b", true)] {
    let package = folder.appendingPathComponent(camera)
    try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
    let storage = try HistoryFile(package: package, root: folder)
    var state = try storage.load()
    state.connect(albumClient.address.url.absoluteString)
    for card in people {
        state.policy.rules[card.id] = .include
        state.policy.aliases[card.id] = album.match(card, previous: nil)
    }
    state.policy.rules["excluded"] = .exclude
    let frames = fixture.photos.filter { $0.camera == camera && $0.late == late }
    let shots = frames.map { frame -> Shot in
        var item = Shot(id: frame.id + "/L0/001", cards: Set(frame.members))
        item.date = parser.date(from: frame.takenAt)!
        item.revision = item.date
        item.location = Coordinates(latitude: frame.latitude, longitude: frame.longitude)
        item.animal = frame.pet
        item.petCards = item.cards.intersection(pets)
        return item
    }
    var blocked = shots[0]
    blocked.id = "private/L0/001"
    blocked.cards.insert("excluded")
    let catalog = Catalog(people: people + [Person(id: "excluded", name: "Excluded")], shots: shots + [blocked])
    let plan = state.policy.plan(state.applying(to: catalog))
    precondition(!plan.paused && plan[.blocked] == 1 && plan.ready.count == shots.count)
    try storage.save(state)
    sources.insert(state.library)
    var transfer = Transfer(client: albumClient, store: storage, history: state, read: { item in
        guard let n = (0..<9).first(where: { item.id == "frame-\($0)/L0/001" }) else { fatalError("unexpected source") }
        let bytes = try Data(contentsOf: folder.appendingPathComponent("frame-\(n).png"))
        return try CurrentFile(bytes: bytes, type: "public.png")
    }, update: { _ in })
    let result = try await transfer.run(plan.ready, expected: album)
    precondition(result.added == shots.count && result.failed == 0 && result.waiting == 0)
    let again = try storage.load()
    precondition(again.policy.plan(again.applying(to: catalog)).ready.isEmpty)
}
precondition(sources.count == 2)
print("Two source libraries, private veto, late contribution and repeat runs passed")
