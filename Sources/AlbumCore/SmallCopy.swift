import CoreGraphics
import Foundation
import ImageIO
import Vision

/// The small copy of a photo without a name that the album looks at (docs/plans/preview-6-people-contract.md, section 10).
/// Only what one can see: upright, without place, date, camera or any other detail of the file.
public enum SmallCopy {
    public static let side = 1600, bytes = 2_000_000

    /// Whether a smaller version that is already on this Mac shows faces well enough. Sizes: the longer side in pixels.
    public static func isEnough(_ side: Int, of original: Int) -> Bool { side >= min(1000, original) && side > 0 }

    /// From a file. Reads no more of a large picture than it needs. nil: this is no picture.
    public static func image(from file: Data) -> CGImage? {
        guard let source = CGImageSourceCreateWithData(file as CFData, nil) else { return nil }
        let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                                        kCGImageSourceThumbnailMaxPixelSize: side]
        return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    }

    /// The camera wrote down when the photo was taken. Messengers remove this, and then the day is only that of saving.
    public static func hasDate(_ file: Data) -> Bool {
        guard let source = CGImageSourceCreateWithData(file as CFData, nil),
              let all = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let exif = all[kCGImagePropertyExifDictionary] as? [CFString: Any] else { return false }
        return [kCGImagePropertyExifDateTimeOriginal, kCGImagePropertyExifDateTimeDigitized].contains { key in
            (exif[key] as? String).map { $0.count >= 10 && !$0.hasPrefix("0000") && $0.first?.isNumber == true } ?? false
        }
    }

    /// Apple's own search for faces, on this Mac. The album is asked only about photos that show one.
    public static func showsFace(_ image: CGImage) throws -> Bool {
        let request = VNDetectFaceRectanglesRequest()
        try VNImageRequestHandler(cgImage: image).perform([request])
        return request.results?.isEmpty == false
    }

    /// `image`: upright already. nil when it cannot be drawn.
    public static func jpeg(_ image: CGImage) -> Data? {
        let scale = min(1, Double(side) / Double(max(image.width, image.height)))
        let width = max(1, Int((Double(image.width) * scale).rounded())), height = max(1, Int((Double(image.height) * scale).rounded()))
        // Drawn anew: the same colours for every photo, nothing see-through, and nothing of the old file.
        guard let colours = CGColorSpace(name: CGColorSpace.sRGB),
              let page = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0, space: colours,
                                   bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
        let whole = CGRect(x: 0, y: 0, width: width, height: height)
        page.setFillColor(CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 1))
        page.fill(whole)
        page.interpolationQuality = .high
        page.draw(image, in: whole)
        guard let drawn = page.makeImage() else { return nil }
        for quality in [0.85, 0.7, 0.5] {
            let result = NSMutableData()
            guard let target = CGImageDestinationCreateWithData(result, "public.jpeg" as CFString, 1, nil) else { return nil }
            CGImageDestinationAddImage(target, drawn, [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
            guard CGImageDestinationFinalize(target), let plain = withoutDetails(result as Data) else { return nil }
            if plain.count <= bytes { return plain }
        }
        return nil
    }

    /// A JPEG without its blocks for details and remarks (APP1 to APP15, COM).
    static func withoutDetails(_ file: Data) -> Data? {
        let old = [UInt8](file)
        guard old.count > 4, old[0] == 0xff, old[1] == 0xd8 else { return nil }
        var result = Data(old[0..<2]), at = 2
        while at + 4 <= old.count, old[at] == 0xff {
            let mark = old[at + 1], end = at + 2 + Int(old[at + 2]) << 8 + Int(old[at + 3])
            guard end <= old.count, end >= at + 4 else { return nil }
            if mark == 0xda {                       // from here on only the picture itself
                result.append(contentsOf: old[at...])
                return result
            }
            if !(0xe1...0xef).contains(mark) && mark != 0xfe { result.append(contentsOf: old[at..<end]) }
            at = end
        }
        return nil
    }
}
