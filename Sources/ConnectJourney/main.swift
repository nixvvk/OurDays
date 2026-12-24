import AlbumCore
import Foundation
import Security

// The steps of a computer with a code, each in a process of its own, for scripts/check-connect.py. Made-up photos and an album on
// this computer. No Photos access.
let args = CommandLine.arguments

if args.count == 3, args[1] == "keychain" {
    // An entry of its own, removed at the end. Never ask: on a computer that runs checks nobody answers.
    SecKeychainSetUserInteractionAllowed(false)
    let keys = KeychainKeys(service: "OurDays check"), id = args[2]
    var kept: SecKeychain?
    guard SecKeychainCopyDefault(&kept) == errSecSuccess else {
        guard try keys.read(id) == nil else { fatalError("An entry without a Keychain") }
        do { try keys.write(AlbumKey.sample, for: id); fatalError("Kept without a Keychain") } catch ConnectProblem.keychain {}
        print("no keychain")
        exit(0)
    }
    guard try keys.read(id) == nil else { fatalError("Left from an earlier run") }
    do { try keys.write(AlbumKey.sample, for: id) } catch ConnectProblem.keychain { print("locked"); exit(0) }
    guard try keys.read(id) == AlbumKey.sample, try keys.read(id + "0") == nil else { fatalError("Not kept") }
    try keys.write(AlbumKey.other, for: id)
    guard try keys.read(id) == AlbumKey.other, try keys.addresses()[id] == AlbumKey.other.places else { fatalError("Not replaced") }
    try keys.write(nil, for: id)
    try keys.write(nil, for: id)
    guard try keys.read(id) == nil else { fatalError("Not removed") }
    print("kept")
    exit(0)
}

/// Stands in for the Keychain, so that these steps run everywhere.
struct FileKeys: AlbumKeys {
    let file: URL
    private func all() -> [String: AlbumKey] {
        (try? Data(contentsOf: file)).flatMap { try? JSONDecoder().decode([String: AlbumKey].self, from: $0) } ?? [:]
    }
    func read(_ albumId: String) -> AlbumKey? { all()[albumId] }
    func write(_ value: AlbumKey?, for albumId: String) throws {
        var kept = all()
        kept[albumId] = value
        try JSONEncoder().encode(kept).write(to: file, options: .atomic)
    }
    func addresses() -> [String: [String]] { all().mapValues(\.places) }
}

guard args.count == 7, let port = UInt16(args[1]), port > 1024 else { fatalError("Run python3 scripts/check-connect.py") }
let folder = URL(fileURLWithPath: args[2], isDirectory: true), state = URL(fileURLWithPath: args[3], isDirectory: true)
let keys = FileKeys(file: URL(fileURLWithPath: args[4]))
let step = args[5], extra = args[6]

func run() async throws {
    let open = try AlbumClient("http://127.0.0.1:\(port)")
    if step == "connect" {
        let done = try await open.connect(code: extra, computer: "Family\tMac ", info: try await open.info(), keys: keys)
        print("connected", done.client.member ?? "")
        return
    }
    let store = try HistoryFile(package: folder, root: state)
    var history = try store.load()
    if history.address.isEmpty {
        let (client, album) = try await open.opened(try await open.info(), keys: keys)
        let member = album.members.first { $0.kind == "person" }!
        try history.connect(client.address.url.absoluteString, album: album)
        history.policy.rules[member.id] = .include
        history.policy.aliases[member.id] = member.id
        history.chooseSender(member.id, for: album)
        try store.save(history)
        print("chosen")
        return
    }
    let person = history.policy.included.first!
    let first = Int(extra)!
    let client = try await AlbumClient.saved(history, keys: keys)
    if step == "look" {
        // Photos without names. The copies are real ones; whether they show a face is not asked here, because these are drawings.
        let shots = (0..<first).map { n -> Shot in
            var shot = Shot(id: "sample-\(n)", cards: [])
            shot.date = Date(timeIntervalSince1970: 1_700_000_000 + Double(n * 1800))
            return shot
        }
        let album = try await client.info(), people = history.policy.lookFor(in: Catalog(people: [], shots: []), album: album)
        let look = FamilyLook(client: client, album: album, people: people, list: store.looks, read: { shot in
            let file = try Data(contentsOf: folder.appendingPathComponent(shot.id + ".png"))
            return .copy(SmallCopy.jpeg(SmallCopy.image(from: file)!)!, guess: !SmallCopy.hasDate(file))
        }, update: { _ in })!
        let result = try await look.run(shots)
        print(result.end, result.family.count, result.unsure.count, result.unanswered.count)
        return
    }
    if step == "goon" {
        // A new computer of the same person: "Is this the same library?" Yes.
        let known = history.offers(try await client.libraries())
        guard known.count == 1 else { fatalError("\(known.count) libraries to go on with") }
        history.goOn(from: known[0])
        try store.save(history)
    }
    let start = history.nextStart(for: .photos).map { LocalDay.text($0) }
    history = try store.begin(ImportRun(read: "2023-11-\(15 + first / 4)", start: start, media: .photos), expected: history)
    let shots = (first..<first + 4).map { n -> Shot in
        var shot = Shot(id: "sample-\(n)/L0/001", cards: [person])
        shot.date = Date(timeIntervalSince1970: 1_700_000_000 + Double(n * 1800))
        shot.revision = shot.date
        return shot
    }
    var transfer = Transfer(client: client, store: store, history: history, read: { shot in
        let name = String(shot.id.prefix(while: { $0 != "/" })) + ".png"
        return try CurrentFile(bytes: try Data(contentsOf: folder.appendingPathComponent(name)), type: "public.png")
    }, update: { progress in
        // The person closes the app as soon as it says that this is possible.
        if step == "leave" && progress.handedOff { _exit(73) }
    })
    transfer.allowBackground = true
    let result = try await transfer.run(shots, expected: try await client.info())
    try store.finish(result)
    await AlbumClient.deliverReports(store, keys: keys)
    print("sent", result.added, "from", start ?? "the beginning")
}

do { try await run() } catch let problem as ConnectProblem {
    print("stopped", problem, problem.localizedDescription)
    exit(3)
}
