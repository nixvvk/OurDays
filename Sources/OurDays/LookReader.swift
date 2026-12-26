import AlbumCore
import AppKit
import Photos

extension SourceLibrary {
    /// A photo without a name, as the album may look at it. Nothing is ever downloaded for this.
    func look(at shot: Shot, includingArchived: Bool = false) throws -> FamilyLook.Picture {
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
        // Without the file nobody knows whether the camera wrote the date. A place or a kind that only a camera makes says so.
        let camera = asset.location != nil || !asset.mediaSubtypes.isDisjoint(with: [.photoLive, .photoDepthEffect, .photoPanorama, .photoHDR])
        return FamilyLook.Picture(image, guess: !camera)
    }
}
