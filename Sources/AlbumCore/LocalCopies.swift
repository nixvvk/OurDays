import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

public enum LocalCopies {
    /// Decode the edited rendition and create a fresh, upright JPEG.
    /// No source EXIF, GPS, faces or IPTC fields are copied to the new file.
    public static func render(_ input: Data, checkText: Bool) throws -> Data? {
        guard let source = CGImageSourceCreateWithData(input as CFData, nil),
              let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
              let w = props[kCGImagePropertyPixelWidth as String] as? Int,
              let h = props[kCGImagePropertyPixelHeight as String] as? Int
        else { throw ImportProblem.noImage }
        func decode(_ size: Int) throws -> CGImage {
            let config: [CFString: Any] = [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: size
            ]
            guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, config as CFDictionary)
            else { throw ImportProblem.noImage }
            return image
        }
        if checkText {
            // Local heuristic only. Recognized text is never persisted.
            let request = VNRecognizeTextRequest()
            request.recognitionLevel = .fast
            request.usesLanguageCorrection = false
            try VNImageRequestHandler(cgImage: decode(1280)).perform([request])
            let lines = request.results ?? []
            if lines.count >= 8 || lines.reduce(0, { $0 + $1.boundingBox.width * $1.boundingBox.height }) > 0.18 {
                return nil
            }
        }
        let output = NSMutableData()
        guard let writer = CGImageDestinationCreateWithData(output, UTType.jpeg.identifier as CFString, 1, nil)
        else { throw ImportProblem.noImage }
        let image = try decode(max(w, h))
        CGImageDestinationAddImage(writer, image, [kCGImageDestinationLossyCompressionQuality: 0.92] as CFDictionary)
        guard CGImageDestinationFinalize(writer) else { throw ImportProblem.noImage }
        return output as Data
    }

    public static func destination(in parent: URL) throws -> URL {
        let path = parent.resolvingSymlinksInPath().standardizedFileURL
        guard !path.pathComponents.contains(where: { $0.lowercased().hasSuffix(".photoslibrary") })
        else { throw ImportProblem.unsafeFolder }
        let directory = path.appendingPathComponent("OurDays-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return directory
    }
}
