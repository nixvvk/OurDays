import Foundation

/// Index one export by logical directory across all its parts. No filename-only lookup.
public struct Takeout: Sendable {
    public struct Metadata: Sendable {
        public let match: String
        public fileprivate(set) var people = [String]()
        public fileprivate(set) var taken: Date?
        public fileprivate(set) var guessedDate = false
        public fileprivate(set) var archived, trashed, favorite: Bool?
        public fileprivate(set) var location: String?

        public func day(in zone: TimeZone) -> String? {
            guard let taken else { return nil }
            let format = DateFormatter()
            format.locale = Locale(identifier: "en_US_POSIX")
            format.calendar = Calendar(identifier: .gregorian)
            format.timeZone = zone
            format.dateFormat = "yyyy-MM-dd"
            return format.string(from: taken)
        }
    }

    private struct Fields: Decodable {
        struct Label: Decodable { let name: String? }
        struct Taken: Decodable {
            let timestamp: Int64?
            enum CodingKeys: CodingKey { case timestamp }
            init(from decoder: Decoder) throws {
                let box = try decoder.container(keyedBy: CodingKeys.self)
                if let text = try? box.decode(String.self, forKey: .timestamp) {
                    timestamp = Int64(text)
                } else {
                    timestamp = try? box.decode(Int64.self, forKey: .timestamp)
                }
            }
        }
        struct Position: Decodable {
            let latitude, longitude: Double?
            var value: String? {
                guard let x = latitude, let y = longitude, abs(x) <= 90, abs(y) <= 180,
                      x != 0 || y != 0 else { return nil }
                return "\(x),\(y)"
            }
        }
        let title: String?
        let people: [Label]?
        let photoTakenTime, creationTime: Taken?
        let archived, trashed, favorited: Bool?
        let geoData, geoDataExif: Position?
    }

    public struct Sidecar: Sendable {
        fileprivate let path: String
        var invalid: Bool { metadata.match == "invalid" }
        fileprivate var title: String?
        fileprivate var metadata = Metadata(match: "invalid")

        public init(path: String, bytes: Data) {
            self.path = path
            guard (1...2_097_152).contains(bytes.count),
                  let fields = try? JSONDecoder().decode(Fields.self, from: bytes) else { return }
            title = fields.title
            metadata = Metadata(match: "matched")
            var known = Set<String>()
            for p in fields.people ?? [] {
                if let label = p.name?.trimmingCharacters(in: .whitespacesAndNewlines),
                   !label.isEmpty, known.insert(label.lowercased()).inserted {
                    metadata.people.append(label)
                }
            }
            if let time = fields.photoTakenTime?.timestamp, (-62_135_596_800...253_402_300_799).contains(time) {
                metadata.taken = Date(timeIntervalSince1970: Double(time))
                metadata.guessedDate = fields.creationTime?.timestamp == time
            }
            metadata.location = fields.geoData?.value ?? fields.geoDataExif?.value
            metadata.archived = fields.archived
            metadata.trashed = fields.trashed
            metadata.favorite = fields.favorited
        }
    }

    private struct Key: Hashable {
        let directory, name: String
        init(_ dir: String, _ leaf: String) { directory = dir; name = leaf.lowercased() }
    }

    private var byName = [Key: [Int]]()
    private var byTitle = [Key: [Int]]()
    private var owners = [Key: Int]()
    private let sidecars: [Sidecar]

    public init(paths: [String], sidecars: [Sidecar]) {
        self.sidecars = sidecars
        for path in paths {
            let (dir, name) = Self.split(path)
            for (file, rank) in Self.variants(name) where rank < 10 {
                owners[Key(dir, file), default: 0] += 1
            }
        }
        for (n, item) in sidecars.enumerated() {
            let (dir, name) = Self.split(item.path)
            byName[Key(dir, name), default: []].append(n)
            if let title = item.title, !title.isEmpty {
                byTitle[Key(dir, title), default: []].append(n)
            }
        }
    }

    public func match(_ path: String) -> Metadata {
        let (dir, name) = Self.split(path)
        var ranks = [Int:Int]()
        func consider(_ ids: [Int]?, _ rank: Int) {
            for id in ids ?? [] {
                let score = rank - (sidecars[id].title == name ? 1 : 0)
                ranks[id] = min(ranks[id] ?? Int.max, score)
            }
        }
        for (file, rank) in Self.variants(name) { consider(byName[Key(dir, file)], rank) }
        consider(byTitle[Key(dir, name)], 5)
        guard let best = ranks.values.min() else { return Metadata(match: "missing") }
        let matches = ranks.filter { $0.value == best }
        guard matches.count == 1, let id = matches.keys.first else { return Metadata(match: "ambiguous") }
        let item = sidecars[id]
        let key = Key(dir, Self.split(item.path).1)
        if owners[key, default: 0] > 1 && item.title != name { return Metadata(match: "ambiguous") }
        return item.metadata
    }

    private static func split(_ path: String) -> (String, String) {
        guard let slash = path.lastIndex(of: "/") else { return ("", path) }
        return (String(path[..<slash]), String(path[path.index(after: slash)...]))
    }

    private static func variants(_ name: String) -> [String:Int] {
        var ranks = [String:Int]()
        func add(_ value: String, _ rank: Int) {
            let key = value.lowercased() + ".json"
            ranks[key] = min(ranks[key] ?? Int.max, rank)
        }
        // Takeout truncation uses UTF-16 units. Never split a surrogate pair.
        func cut(_ s: String) -> String {
            var units = s.utf16.prefix(46)
            if let last = units.last, (0xd800...0xdbff).contains(last) { units = units.dropLast() }
            return String(decoding: units, as: UTF16.self)
        }
        guard let dot = name.lastIndex(of: ".") else { return ranks }
        let ext = String(name[dot...])
        var stem = String(name[..<dot])
        let number = stem.range(of: #"\([0-9]+\)$"#, options: .regularExpression).map { String(stem[$0]) } ?? ""
        stem.removeLast(number.count)
        var roots = [stem]
        if stem.lowercased().hasSuffix("-edited") { roots.append(String(stem.dropLast(7))) }
        for root in roots {
            let rank = root == stem ? 0 : 10
            for (prefix, suffix) in [(root + number + ext, ""), (root + ext, number)] {
                for tag in ["", ".supplemental-metadata"] {
                    add(prefix + tag + suffix, rank)
                    add(cut(prefix + tag) + suffix, rank + 1)
                    add(cut(prefix + tag + suffix), rank + 2)
                    if !suffix.isEmpty { add(prefix + suffix + tag, rank + 1) }
                }
            }
        }
        return ranks
    }
}
