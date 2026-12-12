import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

public struct Coordinates: Codable, Equatable, Sendable {
    public let latitude, longitude: Double
    public init?(latitude: Double, longitude: Double) {
        guard (-90...90).contains(latitude), (-180...180).contains(longitude) else { return nil }
        self.latitude = latitude
        self.longitude = longitude
    }
}

public struct CurrentFile: Sendable {
    public let bytes: Data
    public let type: String
    public let suffix: String
    public init(bytes: Data, type: String?) throws {
        guard !bytes.isEmpty, let type, let uti = UTType(type), uti.conforms(to: .image),
              let ext = uti.preferredFilenameExtension,
              !ext.isEmpty, ext.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber) })
        else { throw ImportProblem.noImage }
        self.bytes = bytes
        self.type = type
        suffix = ext
    }

    public func write(to folder: URL, number: Int, shot: Shot, people: [String]) throws -> Entry {
        let name = String(format: "%06d", number) + "." + suffix
        try bytes.write(to: folder.appendingPathComponent(name), options: .withoutOverwriting)
        return Entry(file: name, id: shot.id, date: shot.date, revision: shot.revision,
                     location: shot.location, width: shot.width, height: shot.height, type: type, people: people)
    }
}

public struct Entry: Encodable, Sendable {
    public let file, id: String
    public let date, revision: Date?
    public let location: Coordinates?
    public let width, height: Int
    public let type: String
    public let people: [String]
}

public enum LocalCopies {
    public static func checked(_ input: CurrentFile, checkText: Bool) throws -> CurrentFile? {
        let data = input.bytes
        guard let source = CGImageSourceCreateWithData(data as CFData, nil)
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
        return input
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
