import Darwin
import Foundation

public enum TakeoutIssue: LocalizedError {
    case layout, offline, tooLarge, zone, skippedFolder, uncheckedCopy, excludedCopy, skippedLabel
    public var errorDescription: String? {
        let uk = Locale.preferredLanguages.first?.hasPrefix("uk") == true
        switch self {
        case .skippedFolder:
            return uk ? "Надсилання призупинено. Відновіть доступ до пропущених папок і повторіть пошук, щоб перевірити всі копії."
                      : "Sending paused. Restore access to the skipped folders and scan again to check all copies."
        case .uncheckedCopy:
            return uk ? "Не вдалося перевірити всі копії. Перевірте доступ і файли JSON. Для порожніх або завеликих файлів виберіть інший повний експорт і повторіть пошук."
                      : "Some copies couldn’t be checked. Check access and the JSON files. For empty or oversized files, choose another complete export and scan again."
        case .excludedCopy:
            return uk ? "Пропущене фото має позначку «Виключити». Виберіть повний експорт і повторіть пошук, щоб виключити всі його копії."
                      : "A skipped photo has a Keep out label. Choose a complete export and scan again so all its copies can be excluded."
        case .skippedLabel:
            return uk ? "На кроці «Люди» виберіть «Людина» або «Тварина» для позначок пропущених фото або вимкніть додатковий пошук собак і котів."
                      : "In People, choose Person or Pet for labels on skipped photos, or turn off the extra dog and cat search."
        case .layout:
            return uk ? "Виберіть розпаковану папку Google Фото з файлами JSON поруч із фотографіями."
                      : "Choose the extracted Google Photos folder with the JSON files beside the photos."
        case .offline:
            return uk ? "Збережіть весь експорт на локальному диску та виберіть його ще раз."
                      : "Save the entire export on a local disk, then choose it again."
        case .tooLarge:
            return uk ? "Забагато метаданих. Виберіть менший експорт Google Фото."
                      : "Too much metadata. Choose a smaller Google Photos export."
        case .zone:
            return uk ? "Щоб продовжити, виберіть попередній часовий пояс або відкладіть незавершений імпорт."
                      : "Choose the original time zone to resume, or set aside the unfinished import."
        }
    }
}

enum TakeoutFolder {
    struct Stamp: Equatable, Sendable {
        let device: dev_t
        let file: ino_t
        let size, modified, changed: Int64
        let nanos, changeNanos: Int
        let available: Bool
        init(_ value: stat, available: Bool = true) {
            self.available = available
            device = value.st_dev
            file = value.st_ino
            size = value.st_size
            modified = Int64(value.st_mtimespec.tv_sec)
            changed = Int64(value.st_ctimespec.tv_sec)
            nanos = value.st_mtimespec.tv_nsec
            changeNanos = value.st_ctimespec.tv_nsec
        }
    }

    private static let keys: Set<URLResourceKey> = [.isPackageKey, .volumeIsLocalKey,
        .isUbiquitousItemKey, .ubiquitousItemDownloadingStatusKey, .isSymbolicLinkKey]

    private static func available(_ value: stat, _ info: URLResourceValues) -> Bool {
        value.st_flags & UInt32(SF_DATALESS) == 0 &&
            (info.isUbiquitousItem != true || info.ubiquitousItemDownloadingStatus == .current)
    }

    private static func check(_ url: URL, _ info: URLResourceValues, listing: Bool = false) throws -> stat {
        var value = stat()
        guard lstat(url.path, &value) == 0 else { throw ImportProblem.changed }
        guard info.volumeIsLocal == true, listing || available(value, info)
        else { throw TakeoutIssue.offline }
        return value
    }

    static let folders = ["google photos", "google foto", "google fotos", "google фото", "гугл фото", "google фотографії"]

    private static func resolved(_ url: URL) throws -> String {
        guard let buffer = realpath(url.path,nil) else { throw ImportProblem.changed }
        defer { free(buffer) }
        return String(cString:buffer)
    }

    static func zipStamp(_ url: URL) throws -> Stamp {
        let path = try resolved(url)
        guard !path.split(separator:"/").contains(where: { $0.lowercased().hasSuffix(".photoslibrary") }) else {
            throw TakeoutIssue.layout
        }
        let value = try check(url, url.resourceValues(forKeys: keys))
        guard value.st_mode & S_IFMT == S_IFREG else { throw ImportProblem.changed }
        return Stamp(value)
    }

    // A product is a direct child of Takeout. ZIPs can omit the outer
    // Takeout directory, but never start a second export inside a product.
    static func inPhotos(_ path: String, archive: Bool = false) -> Bool {
        let dirs = path.split(separator: "/").dropLast()
        if let first = dirs.first, folders.contains(first.lowercased()) { return true }
        guard let marker = dirs.firstIndex(where: { $0.lowercased() == "takeout" }),
              !archive || marker == 0, let product = dirs.dropFirst(marker + 1).first else { return false }
        return folders.contains(product.lowercased())
    }

    static func entries(_ url: URL, skipping: inout Set<String>, plain: Bool = false, videos: Bool = false) throws -> [TakeoutSource.Entry] {
        let root = URL(fileURLWithPath: try resolved(url), isDirectory:true)
        guard root.path != "/", !root.pathComponents.contains(where: { $0.lowercased().hasSuffix(".photoslibrary") })
        else { throw TakeoutIssue.layout }
        let fm = FileManager.default
        var entries = [TakeoutSource.Entry]()
        var dirs = [(root, 0, false, true)]
        var scoped = [TakeoutSource.Entry]()
        var foundProduct = false
        while let (dir, depth, inside, looking) = dirs.popLast() {
            try Task.checkCancellation()
            guard try resolved(dir) == dir.path else { throw ImportProblem.changed }
            let children: [URL]
            do {
                let info = try dir.resourceValues(forKeys: keys)
                guard info.isPackage != true else { throw TakeoutIssue.layout }
                _ = try check(dir,info)
                children = try fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: Array(keys),
                                                      options: .skipsHiddenFiles)
            } catch let error as CocoaError where error.code == .fileReadNoPermission && dir != root {
                skipping.insert(dir.path)
                continue
            }
            // Finder appends a number to later parts. A parent can also have
            // been renamed. Never start a new export inside another product.
            let folder = dir.lastPathComponent.lowercased()
            let takeout = folder.range(of: #"^takeout( [0-9]+)?$"#, options: .regularExpression) != nil
            let mixed = depth == 0 && children.contains {
                $0.lastPathComponent.lowercased() == "drive" && $0.hasDirectoryPath
            }
            let rootCandidate = looking && (depth > 0 || takeout || mixed) && depth < 4
            let hasPhotos = rootCandidate && children.contains {
                folders.contains($0.lastPathComponent.lowercased()) && $0.hasDirectoryPath
            }
            let searchChildren = looking && !takeout && !hasPhotos && depth < 3
            for entry in children {
                try Task.checkCancellation()
                let file = dir.appendingPathComponent(entry.lastPathComponent)
                let meta = try entry.resourceValues(forKeys: keys)
                if meta.isSymbolicLink == true || meta.isPackage == true ||
                   file.pathExtension.lowercased() == "photoslibrary" { continue }
                let value = try check(file, meta, listing: true)
                let local = available(value, meta)
                if value.st_mode & S_IFMT == S_IFDIR {
                    let name = file.lastPathComponent.lowercased()
                    let product = rootCandidate && folders.contains(name)
                    // Match Windows even when the Photos directory is empty.
                    if product && depth < 4 { foundProduct = true }
                    if !local { skipping.insert(file.path); continue }
                    dirs.append((file, depth + 1, inside || product,
                                 searchChildren && name != "drive" && !folders.contains(name)))
                    continue
                }
                let ext = file.pathExtension.lowercased()
                guard value.st_mode & S_IFMT == S_IFREG,
                      (!plain && ext == "json") || TakeoutSource.formats.contains(ext) || (videos && (TakeoutSource.videoFormats.contains(ext) || TakeoutSource.otherVideoFormats.contains(ext))) else { continue }
                let path = String(file.path.dropFirst(root.path.count+1))
                let stamp = Stamp(value, available: local)
                let item = TakeoutSource.Entry(path: path, stamp: stamp) { buffers, checkCancel, consume in
                    // Leave cloud placeholders untouched. An empty JSON input
                    // keeps its picture pending the same way damaged data does.
                    try checkCancel()
                    guard stamp.available else { return false }
                    let current = URL(fileURLWithPath: file.path)
                    guard current.path.hasPrefix(root.path + "/"),
                          try Stamp(check(current, current.resourceValues(forKeys: keys))) == stamp
                    else { throw ImportProblem.changed }
                    let count = Int(stamp.size)
                    guard (1...TakeoutSource.limit(ext)).contains(count) else { return false }
                    let fd = Darwin.open(current.path, O_RDONLY | O_NOFOLLOW_ANY | O_NONBLOCK)
                    guard fd >= 0 else {
                        if errno == EACCES || errno == EPERM { return false }
                        throw ImportProblem.changed
                    }
                    defer { Darwin.close(fd) }
                    var actual = stat()
                    guard fstat(fd, &actual) == 0, Stamp(actual) == stamp else { throw ImportProblem.changed }
                    var total = 0
                    var failedRead = false
                    try buffers.raw.withUnsafeMutableBytes { rawBuf in
                        let base = rawBuf.baseAddress!
                        while true {
                            try checkCancel()
                            let got = Darwin.read(fd, base, rawBuf.count)
                            if got > 0 {
                                total += got
                                guard total <= count else { throw ImportProblem.changed }
                                consume(count, UnsafeRawBufferPointer(start: base, count: got))
                            } else if got == 0 {
                                break
                            } else if errno == EINTR {
                                continue
                            } else {
                                failedRead = true
                                break
                            }
                        }
                    }
                    if failedRead { return false }
                    guard total == count, fstat(fd, &actual) == 0, Stamp(actual) == stamp else {
                        throw ImportProblem.changed
                    }
                    return true
                }
                entries.append(item)
                if inside { scoped.append(item) }
            }
        }
        if plain { return entries }
        if foundProduct {
            guard !scoped.isEmpty else { throw TakeoutIssue.layout }
            return scoped
        }
        if folders.contains(root.lastPathComponent.lowercased()) { return entries }
        // An album folder may have been renamed. Require a plausible image/JSON pair
        // before opening any picture, and exclude sibling directories without sidecars.
        let directories = Set(entries.compactMap { item -> String? in
            guard item.path.lowercased().hasSuffix(".json") else { return nil }
            return (item.path as NSString).deletingLastPathComponent
        })
        let candidates = entries.filter {
            inPhotos($0.path) || directories.contains(($0.path as NSString).deletingLastPathComponent)
        }
        guard !candidates.isEmpty else { throw TakeoutIssue.layout }
        return candidates
    }
}
