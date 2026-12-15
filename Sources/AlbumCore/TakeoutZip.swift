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

    func expanded(_ size: Int) throws -> Data {
        var stream = z_stream()
        guard inflateInit2_(&stream, -MAX_WBITS, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size)) == Z_OK
            else { throw TakeoutArchiveIssue.damaged }
        defer { inflateEnd(&stream) }
        var output = Data(count: size+1)
        try withUnsafeBytes { input in
            try output.withUnsafeMutableBytes { destination in
                stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: Bytef.self).baseAddress)
                stream.avail_in = uInt(count)
                stream.next_out = destination.bindMemory(to: Bytef.self).baseAddress
                stream.avail_out = uInt(size+1)
                guard inflate(&stream, Z_FINISH) == Z_STREAM_END, stream.avail_in == 0,
                      stream.total_out == size else { throw TakeoutArchiveIssue.damaged }
            }
        }
        output.removeLast()
        return output
    }
}

/// Read the directory once. Reopen just the chosen member, with its original file identity and CRC.
struct TakeoutZip: Sendable {
    let url: URL
    let size: Int
    let identity: TakeoutFolder.Stamp
    typealias Issue = TakeoutArchiveIssue
    static let max32 = 0xffffffff

    static func entries(_ parts: [URL]) throws -> [TakeoutSource.Entry] {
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
        var entries = [TakeoutSource.Entry]()
        for url in sorted {
            try Task.checkCancellation()
            let (identity, size) = try fileInfo(url)
            let zip = Self(url: url, size: size, identity: identity)
            try zip.scan { path, load in
                guard entries.count < 500_000 else { throw Issue.large }
                entries.append(.init(path: path, load: load))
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

    func openPart() throws -> FileHandle {
        let fd = open(url.path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
        guard fd >= 0 else { throw Issue.unavailable }
        var actual = stat()
        guard fstat(fd, &actual) == 0, TakeoutFolder.Stamp(actual) == identity else {
            close(fd)
            throw ImportProblem.changed
        }
        return FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    }

    func read(_ f: FileHandle, _ offset: Int, _ n: Int) throws -> Data {
        guard offset >= 0, n >= 0, offset <= size - n else { throw Issue.damaged }
        try f.seek(toOffset: UInt64(offset))
        let data = try f.read(upToCount: n) ?? Data()
        guard data.count == n else { throw Issue.damaged }
        return data
    }

    func directory(_ f: FileHandle) throws -> (Int, Int, Int) {
        let n = min(size, 65557)
        let tail = try read(f, size-n, n)
        for i in stride(from: n-22, through: 0, by: -1) where tail[i] == 80 {
            guard try tail.field(i,4) == 0x06054b50, try tail.field(i+20) == n-i-22 else { continue }
            guard try tail.field(i+4,4) == 0, try tail.field(i+8) == tail.field(i+10) else { throw Issue.parts }
            let count = try tail.field(i+10), length = try tail.field(i+12,4), offset = try tail.field(i+16,4)
            if count != 65535, length != Self.max32, offset != Self.max32 { return (count,length,offset) }
            let locator = try read(f,size-n+i-20,20)
            guard try locator.field(0,4) == 0x07064b50, try locator.field(4,4) == 0,
                  try locator.field(16,4) == 1 else { throw Issue.parts }
            let record = try read(f,locator.field(8,8),56)
            guard try record.field(0,4) == 0x06064b50, try record.field(4,8) >= 44,
                  try record.field(16,8) == 0, try record.field(24,8) == record.field(32,8) else { throw Issue.damaged }
            return try (record.field(32,8), record.field(40,8), record.field(48,8))
        }
        throw Issue.damaged
    }

    func scan(_ add: (String, @escaping @Sendable () throws -> Data) throws -> Void) throws {
        let f = try openPart()
        defer { try? f.close() }
        let (count, length, offset) = try directory(f)
        guard count <= 500_000, length <= 128<<20 else { throw Issue.large }
        let data = try read(f,offset,length)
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
            if path.hasSuffix("/") || !(TakeoutSource.formats.contains(ext) || ext == "json") { continue }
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
                try add(path) { Data() }
                continue
            }
            try add(path) {
                try Task.checkCancellation()
                guard try Self.fileInfo(url).0 == identity else { throw ImportProblem.changed }
                let handle = try openPart()
                defer { try? handle.close() }
                let local = try read(handle,location,30)
                guard try local.field(0,4) == 0x04034b50, try local.field(6) == flags,
                      try local.field(8) == method, try local.field(26) == path.utf8.count,
                      try read(handle,location+30,path.utf8.count) == Data(path.utf8) else { throw Issue.damaged }
                let start = try location+30+path.utf8.count+local.field(28)
                guard start <= offset-packed else { throw Issue.damaged }
                let raw = try read(handle,start,packed)
                let bytes = try method == 0 ? raw : raw.expanded(unpacked)
                let check = bytes.withUnsafeBytes { crc32(0, $0.bindMemory(to: Bytef.self).baseAddress, uInt($0.count)) }
                guard bytes.count == unpacked, check == crc else { throw Issue.damaged }
                try Task.checkCancellation()
                guard try Self.fileInfo(url).0 == identity else { throw ImportProblem.changed }
                return bytes
            }
        }
        guard at == length else { throw Issue.damaged }
    }
}
