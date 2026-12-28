import AlbumCore
import Photos
import SwiftUI

private final class Thumbnail: ObservableObject {
    @Published var image: NSImage?
    var request: PHImageRequestID?
    var generation = 0

    func clear() {
        generation += 1
        if let request { PHImageManager.default().cancelImageRequest(request) }
        request = nil
        image = nil
    }
}

struct LocalThumbnail: View {
    let id: String
    var region: PeopleIndex.Region?
    let since: Date?
    var takeout: TakeoutLibrary?
    var includingArchived = false
    var side: CGFloat = 72, cloud = false
    var initials: String?
    var flexible = false
    @Environment(\.displayScale) private var scale
    @StateObject private var thumbnail = Thumbnail()
    /// For pictures of the window with invented photos.
    @MainActor static var drawn: ((String) -> NSImage?)?
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8).fill(wizardAccent.opacity(0.1))
            if let image = thumbnail.image { Image(nsImage: image).resizable().scaledToFill() }
            else if let initials { Text(initials).fontWeight(.medium) }
            else { Image(systemName: "photo").foregroundStyle(.secondary) }
        }
        .frame(width: flexible ? nil : side, height: flexible ? nil : side).clipShape(RoundedRectangle(cornerRadius: 8))
        .onDisappear { thumbnail.clear() }
        .task(id: Int(side * scale)) {
            thumbnail.clear()
            let generation = thumbnail.generation
            if let drawn = Self.drawn { thumbnail.image = drawn(id); return }
            let pixels = max(1, ceil(side * scale))
            if let takeout {
                let picture = await Task.detached { try? takeout.thumbnail(id, size: Int(pixels), includingArchived: includingArchived) }.value
                if !Task.isCancelled, thumbnail.generation == generation, let picture {
                    thumbnail.image = NSImage(cgImage: picture, size: .zero)
                }
                return
            }
            guard let asset = SourceLibrary.visibleAsset(id) else { return }
            if let since, asset.creationDate.map({ $0 >= since }) != true { return }
            let options = PHImageRequestOptions()
            options.isNetworkAccessAllowed = cloud
            let size: CGFloat = region == nil ? pixels : 960
            options.resizeMode = .exact
            thumbnail.request = PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: size, height: size),
                                                  contentMode: region == nil ? .aspectFill : .aspectFit, options: options) { item, _ in
                guard let item else { return }
                DispatchQueue.main.async {
                    guard thumbnail.generation == generation else { return }
                    guard let region else { thumbnail.image = item; return }
                    guard let cg = item.cgImage(forProposedRect: nil, context: nil, hints: nil),
                          let face = cg.cropping(to: region.crop(width: cg.width, height: cg.height)) else { return }
                    thumbnail.image = NSImage(cgImage: face, size: .zero)
                }
            }
        }
    }
}
