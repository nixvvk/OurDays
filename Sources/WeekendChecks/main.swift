import AlbumCore
import Foundation

// Only the accompanying test servers on loopback. Never ask for Photos access.
struct Weekend: Decodable {
    struct Frame: Decodable {
        let id, camera, takenAt: String
        let members: [String]
        let latitude, longitude: Double
        let pet, late: Bool
    }
    let photos: [Frame]
}

guard (3...4).contains(CommandLine.arguments.count), let port = UInt16(CommandLine.arguments[1]), port > 1024
else { fatalError("Run bash scripts/check-weekend.sh") }
enum Phase: String { case fixture, initial, late, replay }
let phase = Phase(rawValue: CommandLine.arguments.dropFirst(3).first ?? "fixture")!
let folder = URL(fileURLWithPath: CommandLine.arguments[2])
let albumClient = try AlbumClient("http://127.0.0.1:\(port)")
let album = try await albumClient.info()
let fixture = try JSONDecoder().decode(Weekend.self, from: Data(contentsOf: folder.appendingPathComponent("weekend.json")))
let people = album.members.map { Person(id: $0.id, name: $0.name, pet: $0.kind == "pet") }
let pets = Set(people.filter(\.pet).map(\.id))
let parser = ISO8601DateFormatter()
var sources = Set<String>()

for (camera, late) in [("a", false), ("b", false), ("b", true)] {
    if (phase == .initial && late) || (phase == .late && !late) { continue }
    let package = folder.appendingPathComponent(camera)
    try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
    let storage = try HistoryFile(package: package, root: folder)
    var state = try storage.load()
    state.connect(albumClient.address.url.absoluteString)
    for card in people {
        state.policy.rules[card.id] = .include
        state.policy.aliases[card.id] = album.match(card, previous: nil)
    }
    state.policy.includePets = true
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
    precondition(!plan.paused && plan[.blocked] == 1)
    try storage.save(state)
    sources.insert(state.library)
    var transfer = Transfer(client: albumClient, store: storage, history: state, read: { item in
        precondition(phase != .replay, "The service should recognize a finished revision before reading the file")
        guard let n = (0..<9).first(where: { item.id == "frame-\($0)/L0/001" }) else { fatalError("unexpected source") }
        let bytes = try Data(contentsOf: folder.appendingPathComponent("frame-\(n).png"))
        return try CurrentFile(bytes: bytes, type: "public.png")
    }, update: { _ in })
    if phase == .replay {
        precondition(plan.ready.isEmpty)
        // Bypass only the local receipt shortcut so the real /known route must
        // recognize every finished revision, including the one held for review.
        let result = try await transfer.run(shots, expected: album)
        precondition(result.already == shots.count && result.received == 0)
    } else {
        precondition(plan.ready.count == shots.count)
        let result = try await transfer.run(plan.ready, expected: album)
        print("Camera \(camera): \(result.added) added, \(result.already) known, \(result.waiting) waiting, \(result.failed) failed")
        precondition(result.added + result.already + result.waiting == shots.count && result.failed == 0)
        let expectedHeld = phase == .initial && camera == "b" ? 1 : 0
        precondition(result.waiting == expectedHeld && result.added == shots.count - expectedHeld)
    }
    let again = try storage.load()
    precondition(again.policy.plan(again.applying(to: catalog)).ready.isEmpty)
    if phase != .replay {
        for shot in shots {
            let held = phase == .initial && shot.id == "frame-5/L0/001"
            precondition(again.receipts[shot.id]?.result == (held ? .waiting : .confirmed))
        }
    }
}
precondition(sources.count == (phase == .late ? 1 : 2))
print("Swift \(phase.rawValue) checks passed")
