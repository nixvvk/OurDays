import AVFoundation
import CryptoKit
import Foundation

/// Reuse the photo importer's path, file identity, ZIP and metadata checks.
/// Only movie entries are streamed. Still filenames identify Live Photo pairs.
public struct FileVideos: Sendable {
    public let clips: [Clip]
    /// Left out, so that the summary can say it: a Takeout video without clear details from Google, and a video that cannot be read.
    public let withoutDetails, unreadable: Int
    /// Over 4 GB, which no album takes.
    public let tooLarge: Int
    /// Videos in a format that the album does not take: how many of each, by the ending of the name.
    public let otherFormats: [String:Int]
    private let files: [String:TakeoutSource.Entry]
    private let secret: Data
    private let taking: Set<String>
    private struct Snapshot: Equatable, Sendable {
        var stamps = [String:TakeoutFolder.Stamp]()
        var metadata = [String:Data]()
        var names = Set<String>()
    }
    private let snapshot: Snapshot

    /// The keyed hash of the bytes, or nil for a file that cannot be read: an empty one, or one that is only in a cloud.
    private static func copy(_ entry: TakeoutSource.Entry, to url: URL, secret: Data) throws -> String? {
        guard FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600])
        else { throw ImportProblem.unavailable }
        let handle = try FileHandle(forWritingTo: url)
        defer { try? handle.close() }
        var buffers = TakeoutSource.StreamBuffers()
        var hash = HMAC<SHA256>(key: SymmetricKey(data: secret))
        var failure: Error?
        let ok = try entry.stream(&buffers, {
            try Task.checkCancellation()
            if let failure { throw failure }
        }) { _, chunk in
            guard failure == nil else { return }
            let data = Data(chunk)
            hash.update(data: data)
            do { try handle.write(contentsOf: data) }
            catch { failure = error }
        }
        if let failure { throw failure }
        guard ok else { return nil }
        try handle.close()
        return hash.finalize().map { String(format:"%02x",$0) }.joined()
    }

    public func export(_ clip: Clip, to file: URL) throws {
        guard let item = files[clip.sourceID], try Self.copy(item, to: file, secret: secret) == clip.sourceID
        else { throw ImportProblem.changed }
    }

    private static func keptOut(_ meta: Takeout.Metadata, _ history: History, _ secret: Data) -> Bool {
        meta.trashed == true || meta.archived == true || meta.people.contains { name in
            let card = TakeoutLibrary.key(Data(name.precomposedStringWithCanonicalMapping.lowercased().utf8), secret)
            return history.policy.effectiveRule(card) == .exclude
        }
    }

    /// One in the trash, or left out by the rules for another reason, is not missing. A copy counts once.
    private static func count(_ others: [TakeoutSource.Entry], _ sidecars: [Takeout.Sidecar], _ history: History, _ secret: Data, plain: Bool) -> [String:Int] {
        struct Same: Hashable { let name: String; let size: Int }
        guard !others.isEmpty else { return [:] }
        let labels = plain ? nil : Takeout(paths: others.map(\.path), sidecars: sidecars)
        var found = Set<Same>(), left = Set<Same>()
        for item in others where !item.path.split(separator:"/").contains(where: { $0.hasPrefix(".") }) {
            let size = item.stamp.map { Int($0.size) } ?? item.hint?.size ?? 0
            guard size > 0 else { continue }
            let same = Same(name: (item.path as NSString).lastPathComponent.lowercased(), size: size)
            if let meta = labels?.match(item.path),
               keptOut(meta, history, secret) || (history.policy.favoritesOnly && meta.favorite != true) ||
                (meta.taken != nil && !history.policy.includesDate(meta.taken)) {
                left.insert(same)
            } else {
                found.insert(same)
            }
        }
        return Dictionary(grouping: found.subtracting(left)) { ($0.name as NSString).pathExtension }.mapValues(\.count)
    }

    /// `album` names the formats to look for. Those that it does not take are only counted.
    public static func scan(_ source: TakeoutSource, history: History, album: VideoLimits? = nil, verifying preview: Self? = nil) async throws -> Self {
        let taking = preview?.taking ?? TakeoutSource.videoFormats.union(TakeoutSource.oldVideoFormats.intersection(album?.formats ?? []))
        var snapshot = Snapshot()
        guard let secret = history.takeoutKey, history.isPhotoFolder == source.isPhotoFolder else { throw ImportProblem.changed }
        var skipped = Set<String>()
        let entries: [TakeoutSource.Entry]
        switch source {
        case .archives(let parts):
            for url in parts { snapshot.stamps[url.path] = try TakeoutFolder.zipStamp(url) }
            entries = try TakeoutZip.entries(parts, videos: taking)
        case .photos(let url): entries = try TakeoutFolder.entries(url, skipping: &skipped, plain: true, videos: true)
        case .folder(let url): entries = try TakeoutFolder.entries(url, skipping: &skipped, videos: true)
        }
        guard skipped.isEmpty else { throw ImportProblem.unavailable }
        var stills = Set<String>(), movies = [TakeoutSource.Entry](), sidecars = [Takeout.Sidecar]()
        var metadataBytes = 0
        var others = [TakeoutSource.Entry]()
        for entry in entries {
            try Task.checkCancellation()
            // Never sent, so a change of such a file does not matter.
            let ext = (entry.path as NSString).pathExtension.lowercased()
            if TakeoutSource.otherVideoFormats.contains(ext), !taking.contains(ext) {
                others.append(entry)
                continue
            }
            snapshot.names.insert(entry.path)
            snapshot.stamps[entry.path] = entry.stamp
            let path = entry.path as NSString
            if TakeoutSource.formats.contains(ext) {
                stills.insert(path.deletingPathExtension.lowercased())
            } else if taking.contains(ext) {
                movies.append(entry)
            } else if ext == "json" {
                let bytes = try entry.load()
                snapshot.metadata[entry.path] = Data(SHA256.hash(data: bytes))
                metadataBytes += bytes.count
                guard metadataBytes <= 256 * 1024 * 1024 else { throw TakeoutIssue.tooLarge }
                sidecars.append(.init(path:entry.path,bytes:bytes))
            }
        }
        if let preview {
            // Validate the entire selection, including changed trash and archive flags.
            // Export still checks the keyed hash of each movie as it is copied.
            guard preview.secret == secret, preview.snapshot == snapshot else { throw ImportProblem.changed }
            return preview
        }
        let labels = Takeout(paths: snapshot.names.filter { !$0.lowercased().hasSuffix(".json") }, sidecars: sidecars)
        let otherFormats = Self.count(others, sidecars, history, secret, plain: source.isPhotoFolder)
        // Google gives the moving part of a Live Photo no details of its own, and a copy in an album folder can lack them too.
        // Neither is a video that is missing. Without its length, the size tells a moving part, as in the Windows app.
        struct Same: Hashable { let name: String; let size: Int }
        var detailed = Set<Same>(), bare = Set<Same>(), large = Set<Same>(), unreadable = 0
        var veto = Set<String>(), files = [String:TakeoutSource.Entry](), clips = [Clip]()
        var apps = [String:String]()        // one copy with the name of an app is enough
        let fm = FileManager.default
        let temp = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: temp, withIntermediateDirectories: false, attributes: [.posixPermissions:0o700])
        defer { try? fm.removeItem(at: temp) }
        for item in movies {
            try Task.checkCancellation()
            let path = item.path as NSString
            let ext = path.pathExtension.lowercased()
            let meta = labels.match(item.path)
            guard !item.path.split(separator:"/").contains(where: { $0.hasPrefix(".") }) else { continue }
            let old = !TakeoutSource.videoFormats.contains(ext)
            let size = item.stamp.map { Int($0.size) } ?? item.hint?.size ?? 0
            let same = Same(name: path.lastPathComponent.lowercased(), size: size)
            if !source.isPhotoFolder {
                guard meta.match == "matched" else {
                    let moving = !old && size <= 40 * 1024 * 1024 && stills.contains(path.deletingPathExtension.lowercased())
                    if !moving { bare.insert(same) }
                    continue
                }
                detailed.insert(same)
            }
            if size > TakeoutSource.videoLimit {
                // A copy of it is as large, so none can be sent.
                if !keptOut(meta, history, secret) { large.insert(same) }
                continue
            }
            let url = temp.appendingPathComponent(UUID().uuidString + "." + ext)
            defer { try? fm.removeItem(at: url) }
            let id = try copy(item, to: url, secret: secret)
            if keptOut(meta, history, secret) {
                // Its bytes keep out every other copy. When they cannot be read, no copy is safe to send.
                guard let id else { throw ImportProblem.unavailable }
                veto.insert(id)
                continue
            }
            guard let id else { unreadable += 1; continue }
            if let app = VideoApp.named(path.lastPathComponent) { apps[id] = app }
            guard files[id] == nil, !history.policy.favoritesOnly || meta.favorite == true else { continue }
            var seconds: Double?, capture: Date?, camera = false
            if !old || ext.hasPrefix("3g") {
                let asset = AVURLAsset(url: url)
                if let duration = try? await asset.load(.duration).seconds, duration.isFinite, duration > 0,
                   let tracks = try? await asset.loadTracks(withMediaType: .video), !tracks.isEmpty { seconds = duration }
                capture = try? await asset.load(.creationDate)?.load(.dateValue)
                camera = (try? await asset.loadMetadata(for: .quickTimeMetadata))?.contains { $0.identifier == .quickTimeMetadataCreationDate } == true
            } else if ext == "avi" || ext == "divx" {
                seconds = try AviLength.read(url)
            }
            // This Mac cannot open most old formats. That says nothing about the file: the album looks at it.
            if seconds == nil, !old { unreadable += 1; continue }
            // The moving part of a Live Photo takes about 3 seconds. Some cameras number photos and videos together, so a
            // longer one beside a picture of the same name is a video of its own.
            if !old, let seconds, seconds <= 10, stills.contains(path.deletingPathExtension.lowercased()) { continue }
            let taken = meta.taken ?? capture
            let bytes = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize
            // The keyed content ID already changes with the bytes.
            clips.append(Clip(id:id,revision:taken ?? Date(timeIntervalSince1970:0),taken:taken,
                              seconds:seconds,bytes:bytes,cloud:false,location:meta.location,format:ext,
                              fileTime:item.changed(in: source),unsure:meta.taken == nil && !camera))
            files[id] = item
        }
        try Task.checkCancellation()
        for index in clips.indices { clips[index].app = apps[clips[index].sourceID] }
        return Self(clips:clips.filter { !veto.contains($0.sourceID) },withoutDetails:bare.subtracting(detailed).count,
                    unreadable:unreadable,tooLarge:large.count,otherFormats:otherFormats,files:files,secret:secret,taking:taking,snapshot:snapshot)
    }
}

private extension TakeoutSource.Entry {
    /// Files of a Takeout carry the time of the export, which says nothing about the video.
    func changed(in source: TakeoutSource) -> Date? {
        guard source.isPhotoFolder, let stamp, stamp.modified > 0 else { return nil }
        return Date(timeIntervalSince1970: TimeInterval(stamp.modified))
    }
}

/// The length of an AVI from the lists at its start, or nil when they do not say it. Its pictures are never read.
enum AviLength {
    static func read(_ url: URL) throws -> Double? {
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        return seconds(try file.read(upToCount: 1 << 20) ?? Data())
    }

    static func seconds(_ data: Data) -> Double? {
        let bytes = [UInt8](data)
        func number(_ at: Int) -> Int { (0..<4).reduce(0) { $0 | Int(bytes[at + $1]) << (8 * $1) } }
        func name(_ at: Int) -> String { String(decoding: bytes[at..<at + 4], as: UTF8.self) }
        guard bytes.count >= 12, name(0) == "RIFF", name(8) == "AVI " else { return nil }
        var frame = 0.0, frames = 0, all = 0, longest = 0.0
        // Lists are entered, all other parts are stepped over.
        var at = 12
        while at + 8 <= bytes.count {
            let kind = name(at), size = number(at + 4), body = at + 8
            if kind == "LIST" {
                guard body + 4 <= bytes.count, name(body) != "movi" else { break }
                at = body + 4
                continue
            }
            if body + size <= bytes.count {
                if kind == "avih", size >= 20 {
                    frame = Double(number(body)) / 1_000_000
                    frames = number(body + 16)
                } else if kind == "dmlh", size >= 4 {
                    all = number(body)                  // a file over 1 GB counts only its first part in `avih`
                } else if kind == "strh", size >= 36, name(body) == "vids", number(body + 24) > 0 {
                    longest = max(longest, Double(number(body + 20)) * Double(number(body + 32)) / Double(number(body + 24)))
                }
            }
            at = body + size + size % 2
        }
        let seconds = max(longest, frame * Double(max(frames, all)))
        return seconds > 0 && seconds < 48 * 3600 ? seconds : nil
    }
}
