import AlbumCore
import AppKit
import Photos
import Vision

extension SourceLibrary {
    func recognizePets(in catalog: Catalog, policy: Policy, download: Bool,
                       update: @escaping @Sendable (Int, Int) -> Void) throws -> Catalog {
        var result = catalog
        let pending = result.shots.indices.filter { policy.needsPetCheck(result.shots[$0]) }
        for (index, offset) in pending.enumerated() {
            try Task.checkCancellation()
            if index.isMultiple(of: 10) { update(index, pending.count) }
            let item = result.shots[offset]
            let match: Bool? = try autoreleasepool {
                if let takeout {
                    guard let image = try takeout.thumbnail(item.id, size: 512, includingArchived: policy.includesArchived) else { return nil }
                    try Task.checkCancellation()
                    return try Self.detectPet(image)
                }
                guard PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized
                else { throw ImportProblem.access }
                guard let asset = Self.visibleAsset(item.id), asset.creationDate == item.date,
                      asset.modificationDate == item.revision else { return nil }     // changed since: not a reason to stop the others
                let options = PHImageRequestOptions()
                options.version = .current
                options.deliveryMode = .highQualityFormat
                options.isSynchronous = true
                options.isNetworkAccessAllowed = download
                options.resizeMode = .fast
                var preview: NSImage?
                PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: 512, height: 512),
                    contentMode: .aspectFit, options: options) { image, _ in preview = image }
                guard let image = preview?.cgImage(forProposedRect: nil, context: nil, hints: nil)
                else { return nil }
                try Task.checkCancellation()
                return try Self.detectPet(image)
            }
            result.shots[offset].animal = match
        }
        try Task.checkCancellation()
        return result
    }
    private static func detectPet(_ image: CGImage) throws -> Bool {
        let request = VNRecognizeAnimalsRequest()
        try VNImageRequestHandler(cgImage: image).perform([request])
        return request.results?.contains { detection in
            detection.labels.contains { label in
                ["dog", "cat"].contains(label.identifier.lowercased()) && label.confidence >= 0.7
            }
        } ?? false
    }
}
