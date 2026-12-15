import Foundation
import UniformTypeIdentifiers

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
        // The date used to filter calendar days can differ from the capture
        // instant. Preserve the same instant here as in the upload header.
        var captured = shot.date
        if let timestamp = shot.takeoutTimestamp {
            guard let instant = ISO8601DateFormatter().date(from: timestamp) else { throw ImportProblem.changed }
            captured = instant
        }
        try bytes.write(to: folder.appendingPathComponent(name), options: .withoutOverwriting)
        return Entry(file: name, id: shot.id, date: captured, revision: shot.revision,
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
