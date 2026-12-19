import AlbumCore
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers
import zlib

func sampleZip(_ path: String, _ plain: Data, deflate: Bool = false, large: Bool = false, link: Bool = false) -> Data {
    var file = Data()
    func put(_ x: Int, _ count: Int = 2) {
        for n in 0..<count { file.append(UInt8(truncatingIfNeeded: x >> (n * 8))) }
    }
    let crc = plain.withUnsafeBytes { crc32(0, $0.bindMemory(to: Bytef.self).baseAddress, uInt($0.count)) }
    let content = deflate ? Data([99, 100, 98, 6, 0]) : plain
    let size = path.utf8.count, marker = 0xffffffff
    func common() {
        put(large ? 45 : 20); put(2048); put(deflate ? 8 : 0); put(0,4)
        put(Int(crc),4); put(large ? marker : content.count,4); put(large ? marker : plain.count,4)
        put(size); put(large ? 20 : 0)
    }
    func name() {
        file.append(contentsOf: path.utf8)
        if large { put(1); put(16); put(plain.count,8); put(content.count,8) }
    }
    put(0x04034b50,4); common(); name(); file.append(content)
    let offset = file.count
    put(0x02014b50,4); put(link ? 0x0314 : 45); common(); put(0,8); put(link ? 0o120777 : 0); put(0,4); name()
    let end = file.count
    if large {
        put(0x06064b50,4); put(44,8); put(45); put(45); put(0,8); put(1,8); put(1,8)
        put(end-offset,8); put(offset,8)
        put(0x07064b50,4); put(0,4); put(end,8); put(1,4)
    }
    put(0x06054b50,4); put(0,4); put(large ? 65535 : 1); put(large ? 65535 : 1)
    put(large ? marker : end-offset,4); put(large ? marker : offset,4); put(0)
    return file
}

func checkTakeoutZip() throws {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: dir) }
    let urls = (1...3).map { dir.appendingPathComponent("takeout-example-00\($0).zip") }
    let name = "Summer/Été.jpg"
    let one = sampleZip(name, Data([1,2,3]), deflate: true, large: true)
    try one.write(to: urls[0])
    try sampleZip(name+".json", Data(#"{"people":[{"name":"Sky"}],"favorited":true,"archived":true,"photoTakenTime":{"timestamp":"1704151800"}}"#.utf8)).write(to: urls[1])
    try sampleZip("Other/Été.jpg", Data([4,5,6])).write(to: urls[2])
    let history = try HistoryFile(package: urls[0], root: dir, takeout: true).load()
    func read(_ parts: [URL]) throws -> TakeoutLibrary {
        try TakeoutLibrary.read(.archives(parts), history: history, zone: .init(identifier:"Europe/Helsinki")!)
    }
    func refused(_ parts: [URL]) {
        do { _ = try read(parts); preconditionFailure("Incomplete or corrupt archive accepted") } catch {}
    }
    refused([urls[2],urls[0]])
    refused([urls[1]])
    let export = try read(urls.reversed())
    precondition(export.catalog.shots.count == 2 && export.archived.count == 1)
    let cached = try export.checkedCatalog(history:history)
    precondition(cached.shots == export.catalog.shots)
    let other = try HistoryFile(package:urls[2],root:dir,takeout:true).load()
    do { _ = try export.checkedCatalog(history:other); preconditionFailure("Reused across libraries") }
    catch ImportProblem.changed {}
    let previous = try FileManager.default.attributesOfItem(atPath:urls[1].path)[.modificationDate] as! Date
    let original = try Data(contentsOf: urls[1])
    let revised = sampleZip(name+".json", Data(#"{"people":[{"name":"Sun"}],"favorited":true,"archived":true,"photoTakenTime":{"timestamp":"1704151800"}}"#.utf8))
    precondition(original.count == revised.count)
    try revised.write(to: urls[1])
    try FileManager.default.setAttributes([.modificationDate:previous], ofItemAtPath:urls[1].path)
    do { _ = try export.checkedCatalog(history:history); preconditionFailure("Changed sidecar in another part accepted") }
    catch ImportProblem.changed {}

    let first = export.catalog.shots.first { $0.favorite }!
    precondition(!first.cards.isEmpty && export.catalog.shots.filter { $0.cards.isEmpty }.count == 1)
    precondition(Calendar.current.component(.day, from: first.date!) == 2)
    let originalLabels = try Data(contentsOf: urls[2])
    try sampleZip("Other/Été.jpg", Data([8,9,10])).write(to: urls[2], options:.atomic)
    do {
        _ = try export.checkedCatalog(history:history)
        preconditionFailure("Replaced companion ZIP went unnoticed")
    } catch ImportProblem.changed {}
    try originalLabels.write(to: urls[2], options:.atomic)
    var policy = Policy()
    policy.rules[first.cards.first!] = .include
    policy.favoritesOnly = true
    precondition(policy.plan(export.catalog).ready.isEmpty)
    do { _ = try export.image(first); preconditionFailure("Archive bytes exposed before opt-in") }
    catch ImportProblem.changed {}
    policy.skipArchived = false
    precondition(policy.plan(export.catalog).ready == [first])
    policy.skipArchived = true
    precondition(policy.plan(export.catalog).ready.isEmpty)
    let stored = try JSONEncoder().encode(policy)
    let loaded = try JSONDecoder().decode(Policy.self, from: stored)
    precondition(loaded.evaluate(first) == .skip)
    policy.skipArchived = nil
    let old = try JSONDecoder().decode(Policy.self, from: JSONEncoder().encode(policy))
    precondition(old.evaluate(first) == .skip)
    try sampleZip(name+".json", Data(#"{"people":[{"name":"Sky"}],"favorited":true,"trashed":true}"#.utf8)).write(to: urls[1])
    let trashed = try read(urls)
    precondition(trashed.catalog.shots.contains { $0.hidden } && old.plan(trashed.catalog).ready.isEmpty)
    do { _ = try trashed.thumbnail(first.id, size: 32, includingArchived: true); preconditionFailure("Trash preview") }
    catch ImportProblem.changed {}
    do { _ = try trashed.image(first, includingArchived: true); preconditionFailure("Trash bytes") }
    catch ImportProblem.changed {}
    var broken = one
    broken[30 + 20 + name.utf8.count + 1] ^= 16
    try broken.write(to: urls[0], options: .atomic)
    refused(urls)
    do { _ = try export.image(first, includingArchived: true); preconditionFailure("Replaced part accepted") }
    catch ImportProblem.changed {} catch { preconditionFailure("Wrong change warning") }
    try sampleZip("../escape.jpg", Data([0])).write(to: urls[0])
    refused(urls)
    try Data(one.dropLast()).write(to: urls[0])
    refused(urls)
    // A mixed export can contain unrelated photos and JSON from other products.
    let scope = "Takeout/Google Photos/"
    try sampleZip(scope+name, Data([1,2,3])).write(to: urls[0])
    try sampleZip(scope+name+".json", Data(#"{"people":[{"name":"Sky"}]}"#.utf8)).write(to: urls[1])
    try sampleZip("Takeout/Drive/Other.jpg", Data([5,6])).write(to: urls[2])
    let photos = try read(urls)
    precondition(photos.catalog.shots.count == 1 && photos.totals.unreadable == 0)
    try sampleZip("Takeout/Drive/Google Photos/private.jpg", Data([5,6])).write(to: urls[2])
    let clean = try read(urls)
    precondition(clean.catalog.shots.count == 1 && clean.totals.unreadable == 0)
    try sampleZip("Other/Takeout/Google Photos/other.jpg", Data([8])).write(to: urls[2])
    let rooted = try read(urls)
    precondition(rooted.catalog.shots.count == 1 && rooted.totals.unreadable == 0)
    try sampleZip("Google Photos/only.jpg", Data([12])).write(to: urls[0])
    try sampleZip("Drive/Google Photos/extra.jpg", Data([13])).write(to: urls[1])
    let bare = try read(Array(urls.prefix(2)))
    precondition(bare.catalog.shots.count == 1 && bare.totals.unreadable == 1)
    try sampleZip(scope+name, Data([1,2,3])).write(to: urls[0])
    try sampleZip(scope+name+".json", Data(#"{"people":[{"name":"Sky"}]}"#.utf8)).write(to: urls[1])
    try sampleZip(scope+"link.jpg", Data([42]), link:true).write(to: urls[2])
    let links = try read(urls)
    precondition(links.totals.unreadable == 0 && links.catalog.shots.count == 1)
    try sampleZip(scope+name+".json", Data(#"{"people":[{"name":"Cloud"}]}"#.utf8)).write(to:urls[2])
    do { _ = try read(urls); preconditionFailure("Conflicting labels were silently dropped") }
    catch TakeoutArchiveIssue.conflict {}
    // An overly large companion must leave the image unselectable and other images usable.
    let extra = dir.appendingPathComponent("takeout-example-004.zip")
    let repeated = sampleZip(scope+"metadata.json", Data(#"{"title":"Holiday"}"#.utf8))
    try repeated.write(to: urls[2])
    try repeated.write(to: extra)
    let album = try read(urls + [extra])
    precondition(album.catalog.shots.count == 1)
    try sampleZip(scope+"Second.jpg", Data([9,8,7])).write(to: urls[2])
    let oversized = Data(repeating:32, count:2_097_153)
    try sampleZip(scope+"Second.jpg.json", oversized).write(to:extra)
    let mixed = try read(urls + [extra])
    precondition(mixed.totals.invalidJSON == 1 && mixed.totals.unreadable == 1)
    precondition(mixed.catalog.shots.filter(\.needsReview).count == 1)
    precondition(mixed.catalog.shots.filter { !$0.needsReview && !$0.cards.isEmpty }.count == 1)
    try sampleZip("Unrelated/example.jpg", Data([3,5])).write(to: urls[0])
    refused([urls[0]])
    try checkStreamingParallelZip(in: dir)
    print("Takeout split ZIP, ZIP64, CRC, day boundary, Unicode and changed-part checks passed")
}

private func rawDeflate(_ plain: Data) -> Data {
    if plain.isEmpty { return Data([0x03, 0x00]) }
    var stream = z_stream()
    let initStatus = deflateInit2_(&stream, Z_BEST_SPEED, Z_DEFLATED, -MAX_WBITS, 8,
                                   Z_DEFAULT_STRATEGY, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size))
    precondition(initStatus == Z_OK)
    defer { deflateEnd(&stream) }
    let bound = Int(deflateBound(&stream, uLong(plain.count))) + 64
    var out = Data(count: bound)
    let produced = plain.withUnsafeBytes { input in
        out.withUnsafeMutableBytes { dest in
            stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: Bytef.self).baseAddress)
            stream.avail_in = uInt(plain.count)
            stream.next_out = dest.bindMemory(to: Bytef.self).baseAddress
            stream.avail_out = uInt(bound)
            let code = deflate(&stream, Z_FINISH)
            precondition(code == Z_STREAM_END)
            return bound - Int(stream.avail_out)
        }
    }
    out.removeSubrange(produced..<out.count)
    return out
}

private struct ZipEntrySpec {
    let path: String
    let plain: Data
    let deflate: Bool
    var corruptBodyOffset: Int? = nil
}

private func multiEntryZip(_ specs: [ZipEntrySpec]) -> Data {
    var archive = Data()
    func put(_ target: inout Data, _ x: Int, _ count: Int = 2) {
        for n in 0..<count { target.append(UInt8(truncatingIfNeeded: x >> (n * 8))) }
    }
    var central = Data()
    for spec in specs {
        let crc = spec.plain.withUnsafeBytes {
            crc32(0, $0.bindMemory(to: Bytef.self).baseAddress, uInt($0.count))
        }
        var body = spec.deflate ? rawDeflate(spec.plain) : spec.plain
        if let corruptAt = spec.corruptBodyOffset {
            body[corruptAt] ^= 0x01
        }
        let localOffset = archive.count
        let nameBytes = Data(spec.path.utf8)
        let method = spec.deflate ? 8 : 0

        put(&archive, 0x04034b50, 4)
        put(&archive, 20)
        put(&archive, 2048)
        put(&archive, method)
        put(&archive, 0, 4)
        put(&archive, Int(crc), 4)
        put(&archive, body.count, 4)
        put(&archive, spec.plain.count, 4)
        put(&archive, nameBytes.count)
        put(&archive, 0)
        archive.append(nameBytes)
        archive.append(body)

        put(&central, 0x02014b50, 4)
        put(&central, 45)
        put(&central, 20)
        put(&central, 2048)
        put(&central, method)
        put(&central, 0, 4)
        put(&central, Int(crc), 4)
        put(&central, body.count, 4)
        put(&central, spec.plain.count, 4)
        put(&central, nameBytes.count)
        put(&central, 0)
        put(&central, 0)
        put(&central, 0)
        put(&central, 0)
        put(&central, 0, 4)
        put(&central, localOffset, 4)
        central.append(nameBytes)
    }
    let cdOffset = archive.count
    archive.append(central)
    put(&archive, 0x06054b50, 4)
    put(&archive, 0, 4)
    put(&archive, specs.count)
    put(&archive, specs.count)
    put(&archive, central.count, 4)
    put(&archive, cdOffset, 4)
    put(&archive, 0)
    return archive
}

func syntheticNoisyJPEG(width: Int, height: Int, seed startSeed: UInt64, exifDate: String?) -> Data {
    var pixels = [UInt8](repeating: 0, count: width * height * 4)
    var state = startSeed
    for i in 0..<pixels.count {
        state = state &* 6364136223846793005 &+ 1442695040888963407
        pixels[i] = UInt8(truncatingIfNeeded: state >> 56)
    }
    let ctx = pixels.withUnsafeMutableBytes { buf in
        CGContext(data: buf.baseAddress, width: width, height: height, bitsPerComponent: 8,
                  bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
                  bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    }
    let out = NSMutableData()
    let dst = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil)!
    var props: [CFString: Any] = [kCGImageDestinationLossyCompressionQuality: 0.96]
    if let exifDate {
        props[kCGImagePropertyExifDictionary] = [kCGImagePropertyExifDateTimeOriginal: exifDate]
    }
    CGImageDestinationAddImage(dst, ctx.makeImage()!, props as CFDictionary)
    precondition(CGImageDestinationFinalize(dst))
    return out as Data
}

private func checkStreamingParallelZip(in root: URL) throws {
    let fm = FileManager.default
    let dir = root.appendingPathComponent("streaming")
    let extracted = dir.appendingPathComponent("extracted")
    try fm.createDirectory(at: extracted, withIntermediateDirectories: true)
    let part1 = dir.appendingPathComponent("stream-export-001.zip")
    let part2 = dir.appendingPathComponent("stream-export-002.zip")

    // >512 KB noisy JPEG whose EXIF DateTimeOriginal sits in the first 64 KB.
    let largeHeaderPhoto = syntheticNoisyJPEG(width: 960, height: 720, seed: 17, exifDate: "2025:06:15 14:22:10")
    precondition(largeHeaderPhoto.count > 550_000)

    // >512 KB JPEG whose APP1 EXIF block is pushed past 512 KB by preceding COM markers.
    let smallWithExif = syntheticNoisyJPEG(width: 64, height: 48, seed: 91, exifDate: "2023:08:15 10:20:30")
    var lateExifPhoto = Data([0xFF, 0xD8])
    let commentPayload = Data(repeating: 0x20, count: 60_000)
    let segLen = commentPayload.count + 2
    for _ in 0..<9 {
        lateExifPhoto.append(contentsOf: [0xFF, 0xFE, UInt8(segLen >> 8), UInt8(segLen & 0xFF)])
        lateExifPhoto.append(commentPayload)
    }
    lateExifPhoto.append(smallWithExif.dropFirst(2))
    precondition(lateExifPhoto.count > 540_000)

    // Photo without EXIF appearing in two albums with conflicting JSON timestamps.
    let noExifConflict = syntheticNoisyJPEG(width: 48, height: 36, seed: 77, exifDate: nil)

    let base = "Takeout/Google Photos/"
    var specs1 = [ZipEntrySpec]()
    var specs2 = [ZipEntrySpec]()

    specs1.append(.init(path: base + "Photos from 2025/cliff.jpg", plain: largeHeaderPhoto, deflate: true))
    specs1.append(.init(path: base + "Photos from 2025/cliff.jpg.json",
                        plain: Data(#"{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1700000000"}}"#.utf8),
                        deflate: true))
    // Duplicate copy in a second album with an additional person label.
    specs2.append(.init(path: base + "Summer Trip/cliff.jpg", plain: largeHeaderPhoto, deflate: true))
    specs2.append(.init(path: base + "Summer Trip/cliff.jpg.json",
                        plain: Data(#"{"people":[{"name":"Fern"}]}"#.utf8),
                        deflate: false))

    specs1.append(.init(path: base + "Photos from 2023/harbor.jpg", plain: lateExifPhoto, deflate: true))
    specs2.append(.init(path: base + "Photos from 2023/harbor.jpg.json",
                        plain: Data(#"{"people":[{"name":"Cloud"}]}"#.utf8),
                        deflate: true))

    specs1.append(.init(path: base + "Photos from 2024/note.jpg", plain: noExifConflict, deflate: true))
    specs1.append(.init(path: base + "Photos from 2024/note.jpg.json",
                        plain: Data(#"{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1710000000"}}"#.utf8),
                        deflate: true))
    specs2.append(.init(path: base + "Shared/note.jpg", plain: noExifConflict, deflate: true))
    specs2.append(.init(path: base + "Shared/note.jpg.json",
                        plain: Data(#"{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1710086400"}}"#.utf8),
                        deflate: true))

    for i in 0..<20 {
        let img = syntheticNoisyJPEG(width: 120, height: 90, seed: UInt64(200 + i),
                                     exifDate: String(format: "2024:05:%02d 09:15:00", (i % 28) + 1))
        let p = base + "Photos from 2024/item-\(String(format: "%02d", i)).jpg"
        let j = Data(#"{"people":[{"name":"Sky"}]}"#.utf8)
        if i.isMultiple(of: 2) {
            specs1.append(.init(path: p, plain: img, deflate: true))
            specs2.append(.init(path: p + ".json", plain: j, deflate: true))
        } else {
            specs2.append(.init(path: p, plain: img, deflate: i % 3 == 0))
            specs1.append(.init(path: p + ".json", plain: j, deflate: false))
        }
    }

    for spec in specs1 + specs2 {
        let dst = extracted.appendingPathComponent(spec.path)
        try fm.createDirectory(at: dst.deletingLastPathComponent(), withIntermediateDirectories: true)
        try spec.plain.write(to: dst)
    }

    try multiEntryZip(specs1).write(to: part1)
    try multiEntryZip(specs2).write(to: part2)
    let history = try HistoryFile(package: part1, root: dir, takeout: true).load()

    final class ProgressRecorder: @unchecked Sendable {
        let lock = NSLock()
        var updates = [(Int, Int)]()
        func record(_ done: Int, _ total: Int) {
            lock.lock()
            updates.append((done, total))
            lock.unlock()
        }
    }
    let recorder = ProgressRecorder()
    let scanned = try TakeoutLibrary.read(.archives([part2, part1]), history: history,
                                          zone: TimeZone(secondsFromGMT: 0)!,
                                          progress: { done, total in recorder.record(done, total) })
    let folderScanned = try TakeoutLibrary.read(.folder(extracted), history: history,
                                                zone: TimeZone(secondsFromGMT: 0)!)
    precondition(scanned.catalog.shots == folderScanned.catalog.shots)
    precondition(scanned.catalog.people == folderScanned.catalog.people)
    precondition(scanned.catalog.shots.count == 23)
    precondition(scanned.copies == 2 && scanned.conflicts == 1)
    precondition(recorder.updates.first?.0 == 0 && recorder.updates.last?.0 == 25 && recorder.updates.last?.1 == 25)
    precondition(recorder.updates.contains { $0.0 == 10 } && recorder.updates.contains { $0.0 == 20 })

    let headerShot = scanned.catalog.shots.first { $0.cards.count == 2 }!
    let headerParts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: headerShot.date!)
    precondition(headerParts.year == 2025 && headerParts.month == 6 && headerParts.day == 15 && headerParts.hour == 14 && headerParts.minute == 22 && headerParts.second == 10)
    precondition(!headerShot.needsReview)
    let loadedHeaderBytes = try scanned.image(headerShot).bytes
    precondition(loadedHeaderBytes == largeHeaderPhoto)

    let cloudID = scanned.catalog.people.first { $0.name == "Cloud" }!.id
    let lateShot = scanned.catalog.shots.first { $0.cards == [cloudID] }!
    let lateParts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: lateShot.date!)
    precondition(lateParts.year == 2023 && lateParts.month == 8 && lateParts.day == 15 && lateParts.hour == 10 && lateParts.minute == 20 && lateParts.second == 30)
    let loadedLateBytes = try scanned.image(lateShot).bytes
    precondition(loadedLateBytes == lateExifPhoto)

    let conflictShots = scanned.catalog.shots.filter(\.needsReview)
    precondition(conflictShots.count == 1)
    let loadedConflictBytes = try scanned.image(conflictShots[0]).bytes
    precondition(loadedConflictBytes == noExifConflict)

    // Corrupted byte past 512 KB must fail streaming CRC verification, even on a duplicate album copy.
    let singleCorrupt = dir.appendingPathComponent("corrupt-late.zip")
    try multiEntryZip([
        .init(path: base + "Photos from 2025/cliff.jpg", plain: largeHeaderPhoto, deflate: false, corruptBodyOffset: 530_000),
        .init(path: base + "Photos from 2025/cliff.jpg.json", plain: Data(#"{"people":[{"name":"Sky"}]}"#.utf8), deflate: false)
    ]).write(to: singleCorrupt)
    do {
        _ = try TakeoutLibrary.read(.archives([singleCorrupt]), history: history)
        preconditionFailure("Accepted corrupt byte after 512 KB prefix")
    } catch TakeoutArchiveIssue.damaged {}

    let dupCorrupt = dir.appendingPathComponent("corrupt-dup.zip")
    try multiEntryZip([
        .init(path: base + "Photos from 2025/cliff.jpg", plain: largeHeaderPhoto, deflate: false),
        .init(path: base + "Photos from 2025/cliff.jpg.json", plain: Data(#"{"people":[{"name":"Sky"}]}"#.utf8), deflate: false),
        .init(path: base + "Summer Trip/cliff.jpg", plain: largeHeaderPhoto, deflate: false, corruptBodyOffset: 530_000),
        .init(path: base + "Summer Trip/cliff.jpg.json", plain: Data(#"{"people":[{"name":"Fern"}]}"#.utf8), deflate: false)
    ]).write(to: dupCorrupt)
    do {
        _ = try TakeoutLibrary.read(.archives([dupCorrupt]), history: history)
        preconditionFailure("Accepted corrupt duplicate copy after CRC hint hit")
    } catch TakeoutArchiveIssue.damaged {}
}
