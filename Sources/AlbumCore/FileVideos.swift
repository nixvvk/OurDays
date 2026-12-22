import AVFoundation
import CryptoKit
import Foundation

/// Reuse the photo importer's path, file identity, ZIP and metadata checks.
/// Only movie entries are streamed. Still filenames identify Live Photo pairs.
public struct FileVideos: Sendable {
    public let clips: [Clip]
    private let files: [String:TakeoutSource.Entry]
    private let secret: Data

    private static func copy(_ entry: TakeoutSource.Entry, to url: URL, secret: Data) throws -> String {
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
        guard ok else { throw ImportProblem.unavailable }
        try handle.close()
        return hash.finalize().map { String(format:"%02x",$0) }.joined()
    }

    public func export(_ clip: Clip, to file: URL) throws {
        guard let item = files[clip.sourceID], try Self.copy(item, to: file, secret: secret) == clip.sourceID
        else { throw ImportProblem.changed }
    }

    public static func scan(_ source: TakeoutSource, history: History) async throws -> Self {
        guard let secret = history.takeoutKey, history.isPhotoFolder == source.isPhotoFolder else { throw ImportProblem.changed }
        var skipped = Set<String>()
        let entries: [TakeoutSource.Entry]
        switch source {
        case .archives(let parts): entries = try TakeoutZip.entries(parts, videos: true)
        case .photos(let url): entries = try TakeoutFolder.entries(url, skipping: &skipped, plain: true, videos: true)
        case .folder(let url): entries = try TakeoutFolder.entries(url, skipping: &skipped, videos: true)
        }
        guard skipped.isEmpty else { throw ImportProblem.unavailable }
        var stills = Set<String>(), movies = [TakeoutSource.Entry](), sidecars = [Takeout.Sidecar]()
        var metadataBytes = 0
        for entry in entries {
            try Task.checkCancellation()
            let path = entry.path as NSString
            let ext = path.pathExtension.lowercased()
            if TakeoutSource.formats.contains(ext) {
                stills.insert(path.deletingPathExtension.lowercased())
            } else if TakeoutSource.videoFormats.contains(ext) {
                movies.append(entry)
            } else if ext == "json" {
                let bytes = try entry.load()
                metadataBytes += bytes.count
                guard metadataBytes <= 256 * 1024 * 1024 else { throw TakeoutIssue.tooLarge }
                sidecars.append(.init(path:entry.path,bytes:bytes))
            }
        }
        let labels = Takeout(paths: entries.map(\.path).filter { !$0.lowercased().hasSuffix(".json") }, sidecars: sidecars)
        var veto = Set<String>(), files = [String:TakeoutSource.Entry](), clips = [Clip]()
        let fm = FileManager.default
        let temp = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: temp, withIntermediateDirectories: false, attributes: [.posixPermissions:0o700])
        defer { try? fm.removeItem(at: temp) }
        for item in movies {
            try Task.checkCancellation()
            let path = item.path as NSString
            let ext = path.pathExtension.lowercased()
            let meta = labels.match(item.path)
            guard !stills.contains(path.deletingPathExtension.lowercased()),
                  !item.path.split(separator:"/").contains(where: { $0.hasPrefix(".") }),
                  source.isPhotoFolder || meta.match == "matched" else { continue }
            let url = temp.appendingPathComponent(UUID().uuidString + "." + ext)
            defer { try? fm.removeItem(at: url) }
            let id = try copy(item, to: url, secret: secret)
            let excluded = meta.people.contains { name in
                let card = TakeoutLibrary.key(Data(name.precomposedStringWithCanonicalMapping.lowercased().utf8), secret)
                return history.policy.effectiveRule(card) == .exclude
            }
            if meta.trashed == true || meta.archived == true || excluded {
                veto.insert(id)
                continue
            }
            guard files[id] == nil, !history.policy.favoritesOnly || meta.favorite == true else { continue }
            let asset = AVURLAsset(url: url)
            guard let duration = try? await asset.load(.duration).seconds, duration.isFinite, duration > 0,
                  let tracks = try? await asset.loadTracks(withMediaType: .video), !tracks.isEmpty else { continue }
            let capture = try? await asset.load(.creationDate)?.load(.dateValue)
            let taken = meta.taken ?? capture
            let bytes = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize
            // The keyed content ID already changes with the bytes.
            clips.append(Clip(id:id,revision:taken ?? Date(timeIntervalSince1970:0),taken:taken,
                              seconds:duration,bytes:bytes,cloud:false,location:meta.location,format:ext))
            files[id] = item
        }
        try Task.checkCancellation()
        return Self(clips:clips.filter { !veto.contains($0.sourceID) },files:files,secret:secret)
    }
}
