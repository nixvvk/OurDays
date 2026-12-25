import AlbumCore
import CoreGraphics
import Foundation
import ImageIO

private func syntheticJPEG(exifDate: String? = nil, digitized: String? = nil, seed: UInt8 = 0) -> Data {
    let width = 16, height = 12
    let page = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                         space: CGColorSpaceCreateDeviceRGB(),
                         bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    page.setFillColor(CGColor(srgbRed: Double(seed % 5) / 5.0, green: 0.4, blue: 0.7, alpha: 1))
    page.fill(CGRect(x: 0, y: 0, width: width, height: height))
    let data = NSMutableData()
    let target = CGImageDestinationCreateWithData(data, "public.jpeg" as CFString, 1, nil)!
    var exif: [CFString: Any] = [:]
    if let exifDate { exif[kCGImagePropertyExifDateTimeOriginal] = exifDate }
    if let digitized { exif[kCGImagePropertyExifDateTimeDigitized] = digitized }
    let props: [CFString: Any] = exif.isEmpty ? [:] : [kCGImagePropertyExifDictionary: exif]
    CGImageDestinationAddImage(target, page.makeImage()!, props as CFDictionary)
    precondition(CGImageDestinationFinalize(target))
    return data as Data
}

private actor GuessedDateAlbum {
    struct Headers {
        let takenAt: String?
        let fileTime: String?
    }
    let advertisesFileTime: Bool
    private var captured = [String: Headers]()
    private var finished = false

    init(fileTime: Bool) { self.advertisesFileTime = fileTime }

    func exchange(_ request: URLRequest) throws -> (Data, Int) {
        let path = request.url!.path
        if path == "/api/import/info" {
            let extra = advertisesFileTime ? #","fileTime":true"# : ""
            let text = #"{"contract":2,"members":[{"id":"sky","name":"Sky","aliases":[],"kind":"person"}],"album":"Example","unlabelledImport":true\#(extra)}"#
            return (Data(text.utf8), 200)
        }
        if path == "/api/uploads/status" {
            let text = #"{"enabled":true,"indexReady":true,"keepsOriginals":true,"maxFileBytes":40000000,"maxBatch":100,"formats":["jpeg"],"error":""}"#
            return (Data(text.utf8), 200)
        }
        if path.hasSuffix("/files") {
            let id = request.value(forHTTPHeaderField: "X-Upload-Id")!
            captured[id] = Headers(
                takenAt: request.value(forHTTPHeaderField: "X-Taken-At"),
                fileTime: request.value(forHTTPHeaderField: "X-File-Time")
            )
            return (Data("{}".utf8), 202)
        }
        let body = (request.httpBody ?? Data()).isEmpty ? [:] : try JSONSerialization.jsonObject(with: request.httpBody!) as! Dict
        switch path {
        case "/api/import/known":
            return (Data(#"{"known":[]}"#.utf8), 200)
        case "/api/import/batches":
            return (Data(#"{"id":"0123456789abcdef0123456789abcdef"}"#.utf8), 201)
        case let p where p.hasSuffix("/finish"):
            let rows = body["photos"] as! [Dict]
            finished = true
            return (try JSONSerialization.data(withJSONObject: ["added": 0, "waiting": rows.count, "alreadyInAlbum": 0, "failed": 0]), 200)
        default:
            let rows = captured.keys.sorted().map { ["id": $0, "status": finished ? "similar" : "ready"] }
            return (try JSONSerialization.data(withJSONObject: ["files": rows]), 200)
        }
    }

    func headers(for id: String) -> Headers? { captured[id] }
}

func checkGuessedDates() async throws {
    let fm = FileManager.default
    let base = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try fm.createDirectory(at: base, withIntermediateDirectories: true)
    defer { try? fm.removeItem(at: base) }
    let dst = "https://example.invalid"

    let noExif = syntheticJPEG(seed: 1)
    let withExif = syntheticJPEG(exifDate: "2026:05:03 10:00:00", seed: 2)
    let withDigitized = syntheticJPEG(digitized: "2026:05:03 10:00:00", seed: 3)
    precondition(!SmallCopy.hasDate(noExif) && SmallCopy.hasDate(withExif) && SmallCopy.hasDate(withDigitized))

    // 1. Apple Photos: nameless dateless photo uses X-File-Time on a capable album, never on an old album,
    //    never when EXIF is present, and never when the photo already has a library name.
    do {
        let pkg = base.appendingPathComponent("Apple.photoslibrary")
        try fm.createDirectory(at: pkg, withIntermediateDirectories: true)
        let savedAt = Date(timeIntervalSince1970: 1_777_800_000)

        func makeAppleShot(_ id: String, cards: Set<String>, nameless: Bool) -> Shot {
            var s = Shot(id: id, cards: cards)
            s.date = savedAt
            s.revision = savedAt
            s.nameless = nameless
            return s
        }

        let namelessNoExif = makeAppleShot("a-guess/L0/001", cards: [], nameless: true)
        let namelessExif = makeAppleShot("a-exif/L0/001", cards: [], nameless: true)
        let namelessDig = makeAppleShot("a-dig/L0/001", cards: [], nameless: true)
        let namedNoExif = makeAppleShot("a-named/L0/001", cards: ["card-sky"], nameless: false)
        let bytesById = [
            namelessNoExif.id: noExif,
            namelessExif.id: withExif,
            namelessDig.id: withDigitized,
            namedNoExif.id: noExif
        ]

        func runApple(fileTime: Bool) async throws -> GuessedDateAlbum {
            let runDir = base.appendingPathComponent("apple-\(fileTime)")
            try fm.createDirectory(at: runDir, withIntermediateDirectories: true)
            let store = try HistoryFile(package: pkg, root: runDir)
            var history = try store.load()
            let album = GuessedDateAlbum(fileTime: fileTime)
            let client = try AlbumClient(dst) { try await album.exchange($0) }
            let info = try await client.info()
            try history.connect(dst, album: info)
            history.policy.startDate = savedAt.addingTimeInterval(-60)
            history.policy.includeUnlabelled = true
            history.policy.rules["card-sky"] = .include
            history.policy.aliases["card-sky"] = "sky"
            try store.save(history)
            let catalog = Catalog(people: [Person(id: "card-sky", name: "Sky")],
                                  shots: [namelessNoExif, namelessExif, namelessDig, namedNoExif])
            let ready = history.policy.plan(catalog).ready
            precondition(ready.count == 4)
            var sender = Transfer(client: client, store: store, history: history,
                                  read: { shot in try CurrentFile(bytes: bytesById[shot.id]!, type: "public.jpeg") },
                                  update: { _ in })
            _ = try await sender.run(ready, expected: info)
            return album
        }

        let modern = try await runApple(fileTime: true)
        let g = await modern.headers(for: "a-guess")!
        precondition(g.fileTime == namelessNoExif.captureTimestamp && g.takenAt == nil, "Nameless dateless Apple photo must send X-File-Time only")
        let e = await modern.headers(for: "a-exif")!
        precondition(e.takenAt == namelessExif.captureTimestamp && e.fileTime == nil, "EXIF photo must send X-Taken-At")
        let d = await modern.headers(for: "a-dig")!
        precondition(d.takenAt == namelessDig.captureTimestamp && d.fileTime == nil, "Digitized EXIF photo must send X-Taken-At")
        let n = await modern.headers(for: "a-named")!
        precondition(n.takenAt == namedNoExif.captureTimestamp && n.fileTime == nil, "Library-named photo must stay on X-Taken-At")

        let legacy = try await runApple(fileTime: false)
        let lg = await legacy.headers(for: "a-guess")!
        precondition(lg.takenAt == namelessNoExif.captureTimestamp && lg.fileTime == nil, "Old album must receive X-Taken-At")
    }

    // 2. Google Takeout: photoTakenTime == creationTime + no EXIF + nameless -> X-File-Time;
    //    different times, EXIF present, library-named, or old album -> X-Taken-At.
    do {
        let same = Takeout.Sidecar(path: "a.jpg.json", bytes: Data(#"{"photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}"#.utf8))
        let diff = Takeout.Sidecar(path: "b.jpg.json", bytes: Data(#"{"photoTakenTime":{"timestamp":"1700000000"},"creationTime":{"timestamp":"1777800000"}}"#.utf8))
        let noCreation = Takeout.Sidecar(path: "c.jpg.json", bytes: Data(#"{"photoTakenTime":{"timestamp":"1777800000"}}"#.utf8))
        let idx = Takeout(paths: ["a.jpg", "b.jpg", "c.jpg"], sidecars: [same, diff, noCreation])
        precondition(idx.match("a.jpg").guessedDate)
        precondition(!idx.match("b.jpg").guessedDate)
        precondition(!idx.match("c.jpg").guessedDate)

        let export = base.appendingPathComponent("Google Photos")
        try fm.createDirectory(at: export, withIntermediateDirectories: true)
        let tGuess = syntheticJPEG(seed: 10)
        let tReal = syntheticJPEG(seed: 11)
        let tExif = syntheticJPEG(exifDate: "2026:05:03 12:00:00", seed: 12)
        let tNamed = syntheticJPEG(seed: 13)
        try tGuess.write(to: export.appendingPathComponent("guess.jpg"))
        try Data(#"{"photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}"#.utf8)
            .write(to: export.appendingPathComponent("guess.jpg.json"))
        try tReal.write(to: export.appendingPathComponent("real.jpg"))
        try Data(#"{"photoTakenTime":{"timestamp":"1704151800"},"creationTime":{"timestamp":"1777800000"}}"#.utf8)
            .write(to: export.appendingPathComponent("real.jpg.json"))
        try tExif.write(to: export.appendingPathComponent("exif.jpg"))
        try Data(#"{"photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}"#.utf8)
            .write(to: export.appendingPathComponent("exif.jpg.json"))
        try tNamed.write(to: export.appendingPathComponent("named.jpg"))
        try Data(#"{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}"#.utf8)
            .write(to: export.appendingPathComponent("named.jpg.json"))

        func runTakeout(fileTime: Bool) async throws -> (GuessedDateAlbum, [String: Shot]) {
            let runDir = base.appendingPathComponent("takeout-\(fileTime)")
            try fm.createDirectory(at: runDir, withIntermediateDirectories: true)
            let store = try HistoryFile(package: export, root: runDir, takeout: true)
            var history = try store.load()
            let zone = TimeZone(identifier: "Europe/Helsinki")!
            try history.selectTakeoutZone(zone)
            let lib = try TakeoutLibrary.read(.folder(export), history: history, zone: zone)
            let album = GuessedDateAlbum(fileTime: fileTime)
            let client = try AlbumClient(dst) { try await album.exchange($0) }
            let info = try await client.info()
            try history.connect(dst, album: info)
            history.policy.includeUnlabelled = true
            let skyCard = lib.catalog.people.first { $0.name == "Sky" }!.id
            history.policy.rules[skyCard] = .include
            history.policy.aliases[skyCard] = "sky"
            try store.save(history)
            let ready = history.policy.plan(lib.catalog).ready
            precondition(ready.count == 4)
            var sender = Transfer(client: client, store: store, history: history,
                                  read: { try lib.image($0) }, update: { _ in })
            _ = try await sender.run(ready, expected: info)
            var byKind = [String: Shot]()
            for shot in ready {
                let bytes = try lib.image(shot).bytes
                if bytes == tGuess { byKind["guess"] = shot }
                else if bytes == tReal { byKind["real"] = shot }
                else if bytes == tExif { byKind["exif"] = shot }
                else if bytes == tNamed { byKind["named"] = shot }
            }
            return (album, byKind)
        }

        let (modern, shots) = try await runTakeout(fileTime: true)
        let tg = await modern.headers(for: shots["guess"]!.id)!
        precondition(tg.fileTime == shots["guess"]!.captureTimestamp && tg.fileTime?.hasSuffix("+03:00") == true && tg.takenAt == nil,
                     "Takeout guessed date must send X-File-Time with export zone")
        let tr = await modern.headers(for: shots["real"]!.id)!
        precondition(tr.takenAt == shots["real"]!.captureTimestamp && tr.fileTime == nil, "Takeout edited date must send X-Taken-At")
        let te = await modern.headers(for: shots["exif"]!.id)!
        precondition(te.takenAt != nil && te.fileTime == nil, "Takeout EXIF photo must send X-Taken-At")
        let tn = await modern.headers(for: shots["named"]!.id)!
        precondition(tn.takenAt == shots["named"]!.captureTimestamp && tn.fileTime == nil, "Takeout named photo must stay on X-Taken-At")

        let (legacy, oldShots) = try await runTakeout(fileTime: false)
        let ltg = await legacy.headers(for: oldShots["guess"]!.id)!
        precondition(ltg.takenAt == oldShots["guess"]!.captureTimestamp && ltg.fileTime == nil, "Old album must receive X-Taken-At")
    }

    // 3. Photo folder: no EXIF uses file modification time as X-File-Time on a capable album,
    //    and sends neither date header on an old album; EXIF photo still sends X-Taken-At.
    do {
        let folder = base.appendingPathComponent("LoosePhotos")
        try fm.createDirectory(at: folder, withIntermediateDirectories: true)
        let fGuess = syntheticJPEG(seed: 20)
        let fExif = syntheticJPEG(exifDate: "2025:08:10 09:30:00", seed: 21)
        let guessURL = folder.appendingPathComponent("messenger.jpg")
        try fGuess.write(to: guessURL)
        let mtime = Date(timeIntervalSince1970: 1_777_800_000)
        try fm.setAttributes([.modificationDate: mtime], ofItemAtPath: guessURL.path)
        try fExif.write(to: folder.appendingPathComponent("camera.jpg"))

        let expectedMtime = ISO8601DateFormatter()
        expectedMtime.timeZone = .current
        let expectedText = expectedMtime.string(from: mtime)

        func runFolder(fileTime: Bool) async throws -> (GuessedDateAlbum, [String: Shot]) {
            let runDir = base.appendingPathComponent("folder-\(fileTime)")
            try fm.createDirectory(at: runDir, withIntermediateDirectories: true)
            let store = try HistoryFile(package: folder, root: runDir, photoFolder: true)
            var history = try store.load()
            try history.selectTakeoutZone(.current)
            let lib = try TakeoutLibrary.read(.photos(folder), history: history)
            let album = GuessedDateAlbum(fileTime: fileTime)
            let client = try AlbumClient(dst) { try await album.exchange($0) }
            let info = try await client.info()
            try history.connect(dst, album: info)
            history.policy.includeUnlabelled = true
            try store.save(history)
            let ready = history.policy.plan(lib.catalog).ready
            precondition(ready.count == 2)
            var sender = Transfer(client: client, store: store, history: history,
                                  read: { try lib.image($0) }, update: { _ in })
            _ = try await sender.run(ready, expected: info)
            var byKind = [String: Shot]()
            for shot in ready {
                let bytes = try lib.image(shot).bytes
                if bytes == fGuess { byKind["guess"] = shot }
                else if bytes == fExif { byKind["exif"] = shot }
            }
            return (album, byKind)
        }

        let (modern, shots) = try await runFolder(fileTime: true)
        precondition(shots["guess"]!.date == nil, "Photo folder mtime must not masquerade as capture date")
        let fg = await modern.headers(for: shots["guess"]!.id)!
        precondition(fg.fileTime == expectedText && fg.takenAt == nil, "Photo folder dateless image must send mtime as X-File-Time")
        let fe = await modern.headers(for: shots["exif"]!.id)!
        precondition(fe.takenAt != nil && fe.fileTime == nil, "Photo folder EXIF image must send X-Taken-At")

        let (legacy, oldShots) = try await runFolder(fileTime: false)
        let lfg = await legacy.headers(for: oldShots["guess"]!.id)!
        precondition(lfg.fileTime == nil && lfg.takenAt == nil, "Old album must not receive X-File-Time or invented X-Taken-At")
    }

    print("Guessed-date X-File-Time checks passed for Apple Photos, Google Takeout, photo folders and old albums")
}
