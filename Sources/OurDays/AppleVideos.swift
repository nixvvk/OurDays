import AlbumCore
import AVFoundation
import Photos
import SQLite3

// Cancelling a Swift task must also stop the underlying PhotoKit request.
private final class VideoRequest: @unchecked Sendable {
    private let lock = NSLock()
    private var cancelled = false
    private var request: PHImageRequestID?

    func remember(_ id: PHImageRequestID) {
        lock.lock()
        request = id
        let stop = cancelled
        lock.unlock()
        if stop { PHImageManager.default().cancelImageRequest(id) }
    }

    func cancel() {
        lock.lock()
        cancelled = true
        let id = request
        lock.unlock()
        if let id { PHImageManager.default().cancelImageRequest(id) }
    }
}

protocol VideoResourceWriter {
    var originalFilename: String { get }
    func writeVideo(to file: URL, network: Bool, progress: @escaping @Sendable (Double) -> Void) async throws
}

extension PHAssetResource: VideoResourceWriter {
    func writeVideo(to file: URL, network: Bool, progress: @escaping @Sendable (Double) -> Void) async throws {
        let options = PHAssetResourceRequestOptions()
        options.isNetworkAccessAllowed = network
        options.progressHandler = progress
        do {
            try await PHAssetResourceManager.default().writeData(for: self, toFile: file, options: options)
        } catch let error as NSError where error.domain == PHPhotosErrorDomain &&
            error.code == PHPhotosError.networkAccessRequired.rawValue {
            throw ImportProblem.notLocal
        }
    }
}

enum AppleVideos {
    private static func currentResource(_ asset: PHAsset) -> PHAssetResource? {
        currentResource(asset, PHAssetResource.assetResources(for: asset))
    }

    private static func currentResource(_ asset: PHAsset, _ resources: [PHAssetResource]) -> PHAssetResource? {
        if let edited = resources.first(where: { $0.type == .fullSizeVideo }) { return edited }
        guard !asset.hasAdjustments, !asset.mediaSubtypes.contains(.videoHighFrameRate) else { return nil }
        return resources.first { $0.type == .video }
    }

    static func format(_ resource: VideoResourceWriter?) -> String {
        guard let resource else { return "mov" }
        return (resource.originalFilename as NSString).pathExtension.lowercased()
    }

    static func write(_ resource: VideoResourceWriter, to file: URL, network: Bool,
                      progress: @escaping @Sendable (Double) -> Void) async throws {
        try Task.checkCancellation()
        try await resource.writeVideo(to: file, network: network, progress: progress)
        try Task.checkCancellation()
    }

    static func validate(_ clip: Clip) throws -> PHAsset {
        guard PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized else { throw ImportProblem.access }
        guard let asset = PHAsset.fetchAssets(withLocalIdentifiers: [clip.sourceID], options: nil).firstObject,
              asset.mediaType == .video, !asset.isHidden,
              (asset.modificationDate ?? asset.creationDate) == clip.revision
        else { throw ImportProblem.itemChanged }
        return asset
    }

    private static func inspect(_ asset: PHAsset) async -> (Int?, Bool?) {
        let options = PHVideoRequestOptions()
        options.version = .current
        options.isNetworkAccessAllowed = false
        let request = VideoRequest()
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                request.remember(PHImageManager.default().requestAVAsset(forVideo: asset, options: options) { video, _, info in
                    var bytes: Int?
                    if let url = (video as? AVURLAsset)?.url, url.isFileURL {
                        bytes = try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize
                    }
                    #if compiler(>=6.4)
                    if #available(macOS 27, *), bytes == nil {
                        let resources = PHAssetResource.assetResources(for: asset)
                        bytes = (resources.first { $0.type == .fullSizeVideo } ??
                                 resources.first { $0.type == .video })?.dataSize.map { Int($0) }
                    }
                    #endif
                    let cloud = video != nil ? false : info?[PHImageResultIsInCloudKey] as? Bool
                    continuation.resume(returning: (bytes, cloud))
                })
            }
        } onCancel: { request.cancel() }
    }

    // A user-picked package may differ from the System Photo Library.
    // Look up just the fetched video IDs, without enumerating the photo index.
    static func checkLibrary(_ ids: [String], package: URL) throws {
        guard !ids.isEmpty else { return }
        var database: OpaquePointer?
        defer { sqlite3_close(database) }
        let path = package.appendingPathComponent("database/Photos.sqlite").path
        guard sqlite3_open_v2(path, &database, SQLITE_OPEN_READONLY, nil) == SQLITE_OK,
              sqlite3_exec(database, "PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; BEGIN", nil, nil, nil) == SQLITE_OK
        else { throw ImportProblem.unavailable }
        var statement: OpaquePointer?
        defer { sqlite3_finalize(statement) }
        guard sqlite3_prepare_v2(database, "SELECT 1 FROM ZASSET WHERE ZUUID=? LIMIT 1", -1, &statement, nil) == SQLITE_OK
        else { throw ImportProblem.unsupported }
        for id in ids {
            try Task.checkCancellation()
            let key = id.prefix(while: { $0 != "/" }).uppercased()
            let matched = key.withCString { pointer in
                defer { sqlite3_reset(statement); sqlite3_clear_bindings(statement) }
                return sqlite3_bind_text(statement, 1, pointer, -1, nil) == SQLITE_OK && sqlite3_step(statement) == SQLITE_ROW
            }
            guard matched else { throw ImportProblem.mismatch }
        }
    }

    static func scan(_ policy: Policy, package: URL) async throws -> [Clip] {
        guard PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized else { throw ImportProblem.access }
        let options = PHFetchOptions()
        options.includeHiddenAssets = false
        options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: true)]
        // A Live Photo is an image. Never request its paired resource.
        let assets = PHAsset.fetchAssets(with: .video, options: options)
        var clips = [Clip]()
        for index in 0..<assets.count {
            try Task.checkCancellation()
            let asset = assets.object(at: index)
            guard !asset.isHidden, policy.includesDate(asset.creationDate),
                  !policy.favoritesOnly || asset.isFavorite,
                  let revision = asset.modificationDate ?? asset.creationDate else { continue }
            let location = asset.location.map { "\($0.coordinate.latitude),\($0.coordinate.longitude)" }
            let resources = PHAssetResource.assetResources(for: asset)
            // An edited video has a file with a name from Photos. The original keeps the name that it came with.
            let app = resources.first { $0.type == .video }.flatMap { VideoApp.named($0.originalFilename) }
            clips.append(Clip(id: asset.localIdentifier, revision: revision, taken: asset.creationDate,
                              seconds: asset.duration, bytes: nil, cloud: nil, location: location,
                              format: format(currentResource(asset, resources)), app: app))
        }
        try Task.checkCancellation()
        try checkLibrary(clips.map(\.sourceID), package: package)
        return clips
    }

    /// Size and place of each video. Photos answers slowly, so several are asked at the same time. The order stays.
    static func measure(_ clips: [Clip], update: @escaping @Sendable (Int, Int) -> Void) async throws -> [Clip] {
        var result = clips, next = 0, done = 0
        update(0, clips.count)
        try await withThrowingTaskGroup(of: (Int, Clip).self) { group in
            func add() {
                guard next < clips.count else { return }
                let index = next, clip = clips[index]
                next += 1
                group.addTask {
                    try Task.checkCancellation()
                    // Gone or edited since the list was made: it is left out when its turn comes.
                    guard let asset = try? validate(clip) else { return (index, clip) }
                    let (bytes, cloud) = await inspect(asset)
                    return (index, clip.measured(bytes: bytes, cloud: cloud))
                }
            }
            for _ in 0..<6 { add() }
            while let (index, clip) = try await group.next() {
                result[index] = clip
                done += 1
                if done.isMultiple(of: 5) || done == clips.count { update(done, clips.count) }
                add()
            }
        }
        try Task.checkCancellation()
        return result
    }

    static func export(_ clip: Clip, to file: URL, network: Bool,
                       progress: @escaping @Sendable (Double) -> Void) async throws {
        let asset = try validate(clip)
        let resource = currentResource(asset)
        guard format(resource) == clip.format else { throw TransferError.changed }
        if let resource {
            try await write(resource, to: file, network: network, progress: progress)
            _ = try validate(clip)
            return
        }
        // Render only when no file represents the current edit or time mapping.
        let options = PHVideoRequestOptions()
        options.version = .current
        options.deliveryMode = .highQualityFormat
        options.isNetworkAccessAllowed = network
        options.progressHandler = { value, _, _, _ in progress(value) }
        let request = VideoRequest()
        let session: AVAssetExportSession = try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                request.remember(PHImageManager.default().requestExportSession(
                    forVideo: asset, options: options, exportPreset: AVAssetExportPresetHEVCHighestQuality
                ) { session, info in
                    if let session { continuation.resume(returning: session) }
                    else if info?[PHImageCancelledKey] as? Bool == true { continuation.resume(throwing: CancellationError()) }
                    else { continuation.resume(throwing: ImportProblem.notLocal) }
                })
            }
        } onCancel: { request.cancel() }
        try Task.checkCancellation()
        guard session.supportedFileTypes.contains(.mov) else { throw TransferError.contract }
        if #available(macOS 15, *) {
            try await session.export(to: file, as: .mov)
        } else {
            session.outputURL = file
            session.outputFileType = .mov
            await withTaskCancellationHandler {
                await session.export()
            } onCancel: { session.cancelExport() }
            guard session.status == .completed else { throw session.error ?? ImportProblem.unavailable }
        }
        try Task.checkCancellation()
        _ = try validate(clip)
    }
}
