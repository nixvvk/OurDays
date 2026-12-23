import Darwin
import Foundation
import zlib

public enum TakeoutArchiveIssue: LocalizedError {
    case parts, damaged, large, conflict, unavailable
    public var errorDescription: String? {
        let uk = Locale.preferredLanguages.first?.hasPrefix("uk") == true
        switch self {
        case .parts:
            return uk ? "Виберіть разом усі ZIP-файли одного експорту, починаючи з 001."
                : "Select all ZIP parts of one export together, starting with 001."
        case .conflict:
            return uk ? "ZIP-файли містять різні версії одного файлу. Виберіть частини лише одного експорту або перевірте розпаковані папки."
                : "Two ZIP entries have the same path. Choose parts from one export or check the extracted folders."
        case .unavailable:
            return uk ? "Не вдалося відкрити ZIP. Перевірте доступ і збережіть усі частини на цьому Mac."
                : "A ZIP could not be opened. Check access and make every part available on this Mac."
        case .damaged:
            return uk ? "Не вдалося перевірити ZIP. Завантажте його ще раз або виберіть розпаковану папку."
                : "This ZIP could not be verified. Download it again or choose an extracted folder."
        case .large:
            return uk ? "Завеликий файл або каталог ZIP. Виберіть менший експорт."
                : "A file or the ZIP directory is too large. Choose a smaller export."
        }
    }
}

private extension Data {
    func field(_ start: Int, _ bytes: Int = 2) throws -> Int {
        guard start >= 0, bytes <= count, start <= count - bytes else { throw TakeoutArchiveIssue.damaged }
        var x = 0
        for i in (0..<bytes).reversed() { x = (x << 8) | Int(self[start+i]) }
        guard x >= 0 else { throw TakeoutArchiveIssue.damaged }
        return x
    }
}

/// Bounded read-only descriptor pool using pread so concurrent workers share open ZIP parts
/// during Step 1 without hitting macOS file-descriptor limits or racing on file seek offsets.
final class ZipHandlePool: @unchecked Sendable {
    private struct Slot {
        let fd: Int32
        let identity: TakeoutFolder.Stamp
        var inUse: Int
        var tick: UInt64
    }

    private let lock = NSLock()
    private let maxOpen: Int
    private var sessionActive = true
    private var clock: UInt64 = 0
    private var slots = [String: Slot]()

    init(maxOpen: Int = 16) {
        self.maxOpen = maxOpen
    }

    deinit {
        for slot in slots.values { Darwin.close(slot.fd) }
    }

    func endSession() {
        var toClose = [Int32]()
        lock.lock()
        sessionActive = false
        for (key, slot) in slots where slot.inUse == 0 {
            toClose.append(slot.fd)
            slots.removeValue(forKey: key)
        }
        lock.unlock()
        for fd in toClose { Darwin.close(fd) }
    }

    func withDescriptor<T>(for zip: TakeoutZip, checkCancel: () throws -> Void,
                           _ body: (Int32) throws -> T) throws -> T {
        try checkCancel()
        let key = zip.url.path
        lock.lock()
        if !sessionActive {
            lock.unlock()
            return try runTransient(for: zip, checkCancel: checkCancel, body)
        }
        if var existing = slots[key], existing.identity == zip.identity {
            clock += 1
            existing.inUse += 1
            existing.tick = clock
            let fd = existing.fd
            slots[key] = existing
            lock.unlock()
            defer { release(key: key) }
            try zip.verifyUnchanged(fd)
            let result = try body(fd)
            try checkCancel()
            try zip.verifyUnchanged(fd)
            return result
        }
        lock.unlock()

        guard try TakeoutZip.fileInfo(zip.url).0 == zip.identity else { throw ImportProblem.changed }
        let opened = try zip.openDescriptor()

        var duplicateToClose: Int32?
        var evictedToClose: Int32?
        var activeFD = opened
        var pooled = false

        lock.lock()
        if !sessionActive {
            lock.unlock()
        } else if var existing = slots[key], existing.identity == zip.identity {
            clock += 1
            existing.inUse += 1
            existing.tick = clock
            activeFD = existing.fd
            slots[key] = existing
            duplicateToClose = opened
            pooled = true
            lock.unlock()
        } else {
            if slots.count >= maxOpen,
               let victim = slots.filter({ $0.value.inUse == 0 }).min(by: { $0.value.tick < $1.value.tick }) {
                evictedToClose = victim.value.fd
                slots.removeValue(forKey: victim.key)
            }
            if slots.count < maxOpen {
                clock += 1
                slots[key] = Slot(fd: opened, identity: zip.identity, inUse: 1, tick: clock)
                pooled = true
            }
            lock.unlock()
        }

        if let dup = duplicateToClose { Darwin.close(dup) }
        if let old = evictedToClose { Darwin.close(old) }

        if pooled {
            defer { release(key: key) }
            try zip.verifyUnchanged(activeFD)
            let result = try body(activeFD)
            try checkCancel()
            try zip.verifyUnchanged(activeFD)
            return result
        } else {
            defer { Darwin.close(opened) }
            try zip.verifyUnchanged(opened)
            let result = try body(opened)
            try checkCancel()
            guard try TakeoutZip.fileInfo(zip.url).0 == zip.identity else { throw ImportProblem.changed }
            return result
        }
    }

    private func runTransient<T>(for zip: TakeoutZip, checkCancel: () throws -> Void,
                                 _ body: (Int32) throws -> T) throws -> T {
        guard try TakeoutZip.fileInfo(zip.url).0 == zip.identity else { throw ImportProblem.changed }
        let fd = try zip.openDescriptor()
        defer { Darwin.close(fd) }
        let result = try body(fd)
        try checkCancel()
        guard try TakeoutZip.fileInfo(zip.url).0 == zip.identity else { throw ImportProblem.changed }
        return result
    }

    private func release(key: String) {
        var fdToClose: Int32?
        lock.lock()
        if var slot = slots[key] {
            slot.inUse -= 1
            if !sessionActive && slot.inUse == 0 {
                fdToClose = slot.fd
                slots.removeValue(forKey: key)
            } else {
                slots[key] = slot
            }
        }
        lock.unlock()
        if let fd = fdToClose { Darwin.close(fd) }
    }
}

/// Read the directory once. Stream or reopen just the chosen member, with its original file identity and CRC.
struct TakeoutZip: Sendable {
    let url: URL
    let size: Int
    let identity: TakeoutFolder.Stamp
    let pool: ZipHandlePool
    typealias Issue = TakeoutArchiveIssue
    static let max32 = 0xffffffff

    static func entries(_ parts: [URL], pool: ZipHandlePool? = nil, videos: Set<String>? = nil) throws -> [TakeoutSource.Entry] {
        guard !parts.isEmpty, parts.count <= 1000 else { throw Issue.parts }
        let sorted = parts.sorted { $0.lastPathComponent < $1.lastPathComponent }
        let first = sorted[0].deletingPathExtension().lastPathComponent
        if sorted.count > 1 || first.range(of: #"-[0-9]{3}$"#, options: .regularExpression) != nil {
            guard first.hasSuffix("-001") else { throw Issue.parts }
            for (i, url) in sorted.enumerated() {
                guard url.deletingPathExtension().lastPathComponent == first.dropLast(3)+String(format: "%03d",i+1)
                    else { throw Issue.parts }
            }
        }
        let sharedPool = pool ?? ZipHandlePool()
        defer { if pool == nil { sharedPool.endSession() } }
        var entries = [TakeoutSource.Entry]()
        for url in sorted {
            try Task.checkCancellation()
            let (identity, size) = try fileInfo(url)
            let zip = Self(url: url, size: size, identity: identity, pool: sharedPool)
            try zip.scan(videos: videos) { path, hint, stream in
                guard entries.count < 500_000 else { throw Issue.large }
                entries.append(.init(path: path, hint: hint, stream: stream))
            }
        }
        // Whole-account exports may also contain unrelated pictures and metadata.
        // Narrow the input before loading any member, across all parts together.
        let photos = entries.filter { TakeoutFolder.inPhotos($0.path, archive: true) }
        var unique = [String:TakeoutSource.Entry]()
        var result = [TakeoutSource.Entry]()
        for entry in photos.isEmpty ? entries : photos {
            try Task.checkCancellation()
            if let prior = unique[entry.path] {
                let ext = (entry.path as NSString).pathExtension.lowercased()
                if TakeoutSource.otherVideoFormats.contains(ext), videos?.contains(ext) != true { continue }
                // Repeated album metadata is common. Matching paths alone
                // never prove that the contents or exclusion labels agree.
                guard entry.path.lowercased().hasSuffix(".json") else { throw Issue.conflict }
                let bytes = try prior.load()
                guard !bytes.isEmpty, try entry.load() == bytes else { throw Issue.conflict }
            } else {
                unique[entry.path] = entry
                result.append(entry)
            }
        }
        return result
    }

    static func fileInfo(_ url: URL) throws -> (TakeoutFolder.Stamp, Int) {
        let identity = try TakeoutFolder.zipStamp(url)
        guard identity.size >= 22, identity.size < 1<<50 else { throw Issue.damaged }
        return (identity, Int(identity.size))
    }

    func openDescriptor() throws -> Int32 {
        let fd = Darwin.open(url.path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
        guard fd >= 0 else { throw Issue.unavailable }
        var actual = stat()
        guard fstat(fd, &actual) == 0, TakeoutFolder.Stamp(actual) == identity else {
            Darwin.close(fd)
            throw ImportProblem.changed
        }
        return fd
    }

    func verifyUnchanged(_ fd: Int32) throws {
        var openStat = stat(), pathStat = stat()
        guard fstat(fd, &openStat) == 0, TakeoutFolder.Stamp(openStat) == identity,
              lstat(url.path, &pathStat) == 0 else { throw ImportProblem.changed }
        guard pathStat.st_flags & UInt32(SF_DATALESS) == 0 else { throw TakeoutIssue.offline }
        guard pathStat.st_mode & S_IFMT == S_IFREG, TakeoutFolder.Stamp(pathStat) == identity else {
            throw ImportProblem.changed
        }
    }

    func preadExact(_ fd: Int32, into base: UnsafeMutableRawPointer, count: Int, offset: Int) throws {
        guard offset >= 0, count >= 0, offset <= size - count else { throw Issue.damaged }
        var done = 0
        while done < count {
            let got = Darwin.pread(fd, base.advanced(by: done), count - done, off_t(offset + done))
            if got > 0 {
                done += got
            } else if got == 0 {
                throw Issue.damaged
            } else if errno != EINTR {
                throw Issue.unavailable
            }
        }
    }

    func read(_ fd: Int32, _ offset: Int, _ n: Int) throws -> Data {
        guard offset >= 0, n >= 0, offset <= size - n else { throw Issue.damaged }
        if n == 0 { return Data() }
        var data = Data(count: n)
        try data.withUnsafeMutableBytes { buf in
            if let base = buf.baseAddress {
                try preadExact(fd, into: base, count: n, offset: offset)
            }
        }
        return data
    }

    private static func le(_ base: UnsafeRawPointer, _ start: Int, _ bytes: Int = 2) -> Int {
        var x = 0
        for i in (0..<bytes).reversed() {
            x = (x << 8) | Int(base.load(fromByteOffset: start + i, as: UInt8.self))
        }
        return x
    }

    func directory(_ fd: Int32) throws -> (Int, Int, Int) {
        let n = min(size, 65557)
        let tail = try read(fd, size-n, n)
        for i in stride(from: n-22, through: 0, by: -1) where tail[i] == 80 {
            guard try tail.field(i,4) == 0x06054b50, try tail.field(i+20) == n-i-22 else { continue }
            guard try tail.field(i+4,4) == 0, try tail.field(i+8) == tail.field(i+10) else { throw Issue.parts }
            let count = try tail.field(i+10), length = try tail.field(i+12,4), offset = try tail.field(i+16,4)
            if count != 65535, length != Self.max32, offset != Self.max32 { return (count,length,offset) }
            let locator = try read(fd,size-n+i-20,20)
            guard try locator.field(0,4) == 0x07064b50, try locator.field(4,4) == 0,
                  try locator.field(16,4) == 1 else { throw Issue.parts }
            let record = try read(fd,locator.field(8,8),56)
            guard try record.field(0,4) == 0x06064b50, try record.field(4,8) >= 44,
                  try record.field(16,8) == 0, try record.field(24,8) == record.field(32,8) else { throw Issue.damaged }
            return try (record.field(32,8), record.field(40,8), record.field(48,8))
        }
        throw Issue.damaged
    }

    func scan(videos: Set<String>?, _ add: (String, TakeoutSource.Hint?,
                      @escaping @Sendable (inout TakeoutSource.StreamBuffers, () throws -> Void, TakeoutSource.ChunkConsumer) throws -> Bool) throws -> Void) throws {
        let (count, length, offset, data) = try pool.withDescriptor(for: self, checkCancel: { try Task.checkCancellation() }) { fd in
            let (count, length, offset) = try directory(fd)
            guard count <= 500_000, length <= 128<<20 else { throw Issue.large }
            return (count, length, offset, try read(fd, offset, length))
        }
        var at = 0
        for _ in 0..<count {
            try Task.checkCancellation()
            let p = at
            guard try data.field(p,4) == 0x02014b50, try data.field(p+34) == 0 else { throw Issue.damaged }
            let flags = try data.field(p+8), method = try data.field(p+10), crc = try data.field(p+16,4)
            let nameEnd = try p+46+data.field(p+28), extraEnd = try nameEnd+data.field(p+30)
            at = try extraEnd+data.field(p+32)
            guard at <= length, nameEnd-p <= 4142, let path = String(bytes:data[p+46..<nameEnd], encoding:.utf8),
                  !path.hasPrefix("/"), !path.contains("\\"), !path.contains("\0"),
                  !path.split(separator:"/").contains(where: { $0 == ".." || $0 == "." }) else { throw Issue.damaged }
            let mode = try data.field(p+40) & 0o170000
            if mode == 0o120000 { continue } // Never interpret link text as a photo or label.
            let ext = (path as NSString).pathExtension.lowercased()
            if let videos, !path.hasSuffix("/"), TakeoutSource.otherVideoFormats.contains(ext), !videos.contains(ext) {
                // Only counted, so nothing about it can stop the import.
                try add(path, .init(crc: crc, size: data.field(p+24,4))) { _, _, _ in false }
                continue
            }
            if path.hasSuffix("/") || !(TakeoutSource.formats.contains(ext) || ext == "json" || videos?.contains(ext) == true) { continue }
            guard flags & 0x41 == 0, [0,8].contains(method) else { throw Issue.damaged }
            var fields = try [data.field(p+24,4), data.field(p+20,4), data.field(p+42,4)]
            var i = nameEnd
            while fields.contains(Self.max32) && i < extraEnd {
                let tag = try data.field(i), end = try i+4+data.field(i+2)
                guard end <= extraEnd else { throw Issue.damaged }
                if tag == 1 {
                    var q = i+4
                    for k in fields.indices where fields[k] == Self.max32 {
                        guard q+8 <= end else { throw Issue.damaged }
                        fields[k] = try data.field(q,8)
                        q += 8
                    }
                    break
                }
                i = end
            }
            let unpacked = fields[0], packed = fields[1], location = fields[2]
            guard location < offset, packed <= offset-location, !fields.contains(Self.max32)
            else { throw Issue.damaged }
            if unpacked > TakeoutSource.limit(ext) || packed > TakeoutSource.limit(ext)+65536 {
                // Keep invalid companions in the index so their photos still require review.
                try add(path, videos?.contains(ext) == true ? .init(crc: crc, size: unpacked) : nil) { _, _, _ in false }
                continue
            }
            let nameBytes = Array(path.utf8)
            let hint: TakeoutSource.Hint? = (ext != "json" && unpacked > 0) ? .init(crc: crc, size: unpacked) : nil
            let part = self
            try add(path, hint) { buffers, checkCancel, consume in
                try part.pool.withDescriptor(for: part, checkCancel: checkCancel) { fd in
                    let headerLen = 30 + nameBytes.count
                    let start: Int = try buffers.raw.withUnsafeMutableBytes { rawBuf in
                        guard headerLen <= rawBuf.count else { throw Issue.damaged }
                        let base = rawBuf.baseAddress!
                        try part.preadExact(fd, into: base, count: headerLen, offset: location)
                        let ptr = UnsafeRawPointer(base)
                        guard Self.le(ptr, 0, 4) == 0x04034b50,
                              Self.le(ptr, 6) == flags,
                              Self.le(ptr, 8) == method,
                              Self.le(ptr, 26) == nameBytes.count else { throw Issue.damaged }
                        let matchesName = nameBytes.withUnsafeBytes { expected in
                            expected.count == 0 || memcmp(ptr.advanced(by: 30), expected.baseAddress!, expected.count) == 0
                        }
                        guard matchesName else { throw Issue.damaged }
                        return location + headerLen + Self.le(ptr, 28)
                    }
                    guard start <= offset - packed else { throw Issue.damaged }
                    if method == 0 {
                        guard packed == unpacked else { throw Issue.damaged }
                        var runningCRC: uLong = 0
                        var remaining = packed
                        var pos = start
                        try buffers.raw.withUnsafeMutableBytes { rawBuf in
                            let base = rawBuf.baseAddress!
                            let bytePtr = base.assumingMemoryBound(to: Bytef.self)
                            while remaining > 0 {
                                try checkCancel()
                                let step = min(rawBuf.count, remaining)
                                try part.preadExact(fd, into: base, count: step, offset: pos)
                                runningCRC = crc32(runningCRC, bytePtr, uInt(step))
                                consume(unpacked, UnsafeRawBufferPointer(start: base, count: step))
                                pos += step
                                remaining -= step
                            }
                        }
                        guard runningCRC == uLong(crc) else { throw Issue.damaged }
                    } else {
                        var stream = z_stream()
                        guard inflateInit2_(&stream, -MAX_WBITS, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size)) == Z_OK
                            else { throw Issue.damaged }
                        defer { inflateEnd(&stream) }
                        var runningCRC: uLong = 0
                        var remainingIn = packed
                        var pos = start
                        var totalOut = 0
                        var finished = false
                        try buffers.raw.withUnsafeMutableBytes { rawBuf in
                            try buffers.out.withUnsafeMutableBytes { outBuf in
                                let inBase = rawBuf.baseAddress!
                                let outBase = outBuf.baseAddress!
                                let outBytes = outBase.assumingMemoryBound(to: Bytef.self)
                                while !finished {
                                    try checkCancel()
                                    if stream.avail_in == 0 && remainingIn > 0 {
                                        let step = min(rawBuf.count, remainingIn)
                                        try part.preadExact(fd, into: inBase, count: step, offset: pos)
                                        pos += step
                                        remainingIn -= step
                                        stream.next_in = inBase.assumingMemoryBound(to: Bytef.self)
                                        stream.avail_in = uInt(step)
                                    }
                                    let beforeIn = Int(stream.avail_in)
                                    stream.next_out = outBytes
                                    stream.avail_out = uInt(outBuf.count)
                                    let status = inflate(&stream, Z_NO_FLUSH)
                                    let produced = outBuf.count - Int(stream.avail_out)
                                    let consumed = beforeIn - Int(stream.avail_in)
                                    if produced > 0 {
                                        totalOut += produced
                                        guard totalOut <= unpacked else { throw Issue.damaged }
                                        runningCRC = crc32(runningCRC, outBytes, uInt(produced))
                                        consume(unpacked, UnsafeRawBufferPointer(start: outBase, count: produced))
                                    }
                                    if status == Z_STREAM_END {
                                        finished = true
                                    } else if status == Z_OK {
                                        guard produced > 0 || consumed > 0 else { throw Issue.damaged }
                                    } else {
                                        throw Issue.damaged
                                    }
                                }
                            }
                        }
                        guard remainingIn == 0, stream.avail_in == 0,
                              totalOut == unpacked, runningCRC == uLong(crc) else { throw Issue.damaged }
                    }
                    return true
                }
            }
        }
        guard at == length else { throw Issue.damaged }
    }
}
