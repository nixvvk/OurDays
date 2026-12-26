import AlbumCore
import AppKit
import Photos

extension SourceLibrary {
    /// A photo without a name, as the album may look at it. `cloud`: only when the person ticked it. nil: nothing is downloaded.
    func look(at shot: Shot, includingArchived: Bool, cloud: CloudCopies?) async throws -> FamilyLook.Picture {
        let here = try lookHere(shot, includingArchived: includingArchived)
        guard case .notHere = here, let cloud else { return here }
        return try await cloud.picture(shot)
    }

    private func lookHere(_ shot: Shot, includingArchived: Bool) throws -> FamilyLook.Picture {
        try autoreleasepool {
            do { return FamilyLook.Picture(file: try image(shot, network: false, includingArchived: includingArchived).bytes) }
            catch ImportProblem.notLocal { return try smallVersion(shot) }
            // Changed since the photos were read, or Photos could not give it now: the next pass tries again.
            catch ImportProblem.itemChanged { return .later }
            catch ImportProblem.changed { return .later }
            catch ImportProblem.noImage { return takeout == nil ? .later : .nobody }
        }
    }

    /// The original is only in iCloud. Photos often has a smaller version on this Mac.
    private func smallVersion(_ shot: Shot) throws -> FamilyLook.Picture {
        guard let asset = Self.visibleAsset(shot.id), asset.modificationDate == shot.revision else { return .later }
        let options = PHImageRequestOptions()
        options.isSynchronous = true
        options.isNetworkAccessAllowed = false
        options.version = .current
        options.deliveryMode = .highQualityFormat
        options.resizeMode = .fast
        var found: NSImage?
        PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: SmallCopy.side, height: SmallCopy.side),
                                              contentMode: .aspectFit, options: options) { image, _ in found = image }
        guard let image = found?.cgImage(forProposedRect: nil, context: nil, hints: nil),
              SmallCopy.isEnough(max(image.width, image.height), of: max(asset.pixelWidth, asset.pixelHeight)) else { return .notHere }
        return Self.picture(image, of: asset)
    }

    fileprivate static func picture(_ image: CGImage, of asset: PHAsset) -> FamilyLook.Picture {
        // Without the file nobody knows whether the camera wrote the date. A place or a kind that only a camera makes says so.
        let camera = asset.location != nil || !asset.mediaSubtypes.isDisjoint(with: [.photoLive, .photoDepthEffect, .photoPanorama, .photoHDR])
        return FamilyLook.Picture(image, guess: !camera)
    }
}

/// Small copies of photos that are only in iCloud, while the person wants them.
final class CloudCopies: @unchecked Sendable {
    /// So many at the same time, and so many failures one after the other until iCloud counts as not reachable for this search.
    static let atOnce = 4, enough = 8
    private let load: @Sendable (Shot) async -> FamilyLook.Picture
    private let lock = NSLock()
    private var failures = 0

    init(load: @escaping @Sendable (Shot) async -> FamilyLook.Picture = { await CloudCopies.fromPhotos($0) }) { self.load = load }

    func picture(_ shot: Shot) async throws -> FamilyLook.Picture {
        guard lock.withLock({ failures < Self.enough }) else { return .notHere }
        let picture = await load(shot)
        try Task.checkCancellation()        // a stopped download says nothing about iCloud
        lock.withLock { if case .notHere = picture { failures += 1 } else { failures = 0 } }
        return picture
    }

    /// Photos loads the version of about this size, not the original.
    private static func fromPhotos(_ shot: Shot) async -> FamilyLook.Picture {
        guard let asset = SourceLibrary.visibleAsset(shot.id), asset.modificationDate == shot.revision else { return .later }
        let options = PHImageRequestOptions()
        options.isNetworkAccessAllowed = true
        options.version = .current
        options.deliveryMode = .highQualityFormat       // one answer, and never the blurred one
        options.resizeMode = .fast
        let answer = CloudAnswer()
        let image = await withTaskCancellationHandler {
            await withCheckedContinuation { waiting in
                answer.wait(waiting)
                let request = PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: SmallCopy.side, height: SmallCopy.side),
                                                                    contentMode: .aspectFit, options: options) { image, _ in answer.give(image) }
                answer.stops { PHImageManager.default().cancelImageRequest(request) }
                DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + 60) { answer.stop() }
            }
        } onCancel: { answer.stop() }
        return autoreleasepool {
            guard let image = image?.cgImage(forProposedRect: nil, context: nil, hints: nil),
                  SmallCopy.isEnough(max(image.width, image.height), of: max(asset.pixelWidth, asset.pixelHeight)) else { return .notHere }
            // The download may outlive the person's change in Photos.
            guard SourceLibrary.visibleAsset(shot.id)?.modificationDate == shot.revision else { return .later }
            return SourceLibrary.picture(image, of: asset)
        }
    }
}

/// The first of three: Photos answers, the time is over, or the search was stopped.
private final class CloudAnswer: @unchecked Sendable {
    private let lock = NSLock()
    private var waiting: CheckedContinuation<NSImage?, Never>?, cancel: (() -> Void)?, over = false

    func wait(_ continuation: CheckedContinuation<NSImage?, Never>) {
        let late = lock.withLock { () -> Bool in
            if !over { waiting = continuation }
            return over
        }
        if late { continuation.resume(returning: nil) }
    }

    func stops(_ cancel: @escaping () -> Void) {
        let late = lock.withLock { () -> Bool in
            if !over { self.cancel = cancel }
            return over
        }
        if late { cancel() }
    }

    func give(_ image: NSImage?) { _ = end(image) }
    func stop() { end(nil)?() }

    private func end(_ image: NSImage?) -> (() -> Void)? {
        let (continuation, cancel) = lock.withLock { () -> (CheckedContinuation<NSImage?, Never>?, (() -> Void)?) in
            defer { (waiting, self.cancel, over) = (nil, nil, true) }
            return (waiting, self.cancel)
        }
        continuation?.resume(returning: image)
        return cancel
    }
}
