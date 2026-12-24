import Foundation

// The album keeps up to which day the library of a person is complete, so that a new computer goes on where the old one stopped
// (docs/plans/preview-6-people-contract.md, section 4). Only a computer with a code reports and reads it.
// The rules for a new computer are in the part `computers` of Fixtures/LastImport.json, for both apps and the album.

/// What the album knows about one library of the person.
public struct AlbumLibrary: Codable, Equatable, Sendable {
    public struct Days: Codable, Equatable, Sendable {
        /// nil: from the beginning.
        public let from: String?
        public let to: String
    }
    public let source, library: String
    public let photos, videos: Days?
    /// For whom the photos were chosen.
    let members: [String]
    let minimum: Int

    /// The first day of the photos or videos that the next import looks at, after "Yes".
    public var goesOnFrom: Date? { latest.flatMap(Self.earlier).flatMap { LocalDay.date($0) } }

    /// The library was in use up to this day.
    public var latest: String? { [photos?.to, videos?.to].compactMap { $0 }.max() }

    /// A name can come days after the picture was taken, and the last days may have reached the old computer late.
    static let overlap = 30

    static func earlier(_ day: String) -> String? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return LocalDay.date(day, zone: calendar.timeZone).flatMap { calendar.date(byAdding: .day, value: -overlap, to: $0) }
            .map { LocalDay.text($0, zone: calendar.timeZone) }
    }

    /// Somebody is chosen now whose photos the old computer left out. Only "Everything" finds the older ones.
    public func leavesOut(_ policy: Policy) -> Bool {
        photos != nil && (policy.minimum < minimum || !Set(policy.chosenMembers).isSubset(of: members))
    }
}

extension Policy {
    /// The people of the album for whom photos are chosen.
    var chosenMembers: [String] { Set(included.compactMap { aliases[$0] }).sorted() }
}

extension History {
    /// The libraries of which this one may be the continuation: "Is this the same library?" Nothing when this computer knows itself where it stopped.
    public func offers(_ libraries: [AlbumLibrary]) -> [AlbumLibrary] {
        guard libraryAsked != true, imported == nil, receipts.isEmpty, videoResults?.isEmpty != false, continued == nil, !unfinished else { return [] }
        return libraries.filter { $0.source == source && $0.library != library && $0.latest != nil }
            .sorted { ($0.latest!, $1.library) > ($1.latest!, $0.library) }
    }

    /// The person said no: another library. Asked once.
    public mutating func startNew() { libraryAsked = true }

    /// The person said yes. The next import begins shortly before the last day, and its report says which library goes on here.
    public mutating func goOn(from old: AlbumLibrary) {
        guard offers([old]) == [old] else { return }
        continued = old
        var days = ImportDays(photos: old.photos.flatMap { AlbumLibrary.earlier($0.to) }, videos: old.videos.flatMap { AlbumLibrary.earlier($0.to) })
        days.photosFrom = days.photos
        imported = days
    }
}

/// One finished import, as the album takes it. It waits in a file beside the history until the album has it.
struct LibraryReport: Codable, Equatable, Sendable {
    struct Before: Codable, Equatable, Sendable { let source, library: String }
    /// The person this computer sent for. Nobody else gets the days, also when this computer changes hands. Not part of the request.
    let member: String
    let albumId: String
    let generation: Int
    let source, library: String
    /// nil: everything was checked before the app wrote this.
    let run: String?
    let start: String?
    let reach: String
    let photos, videos: Bool
    let members: [String]
    let minimum: Int
    let continues: Before?

    /// `result`: what was left out until now. With a `run` the album looks itself whether a file of it failed.
    init?(_ history: History, run token: String?, result: TransferProgress) {
        guard let run = history.importRun, let member = run.member, let reach = run.reach,
              let albumId = history.albumId, let generation = history.generation else { return nil }
        let all = result.leftOut, left = run.photosLeftOut ?? all
        self.member = member
        self.albumId = albumId
        self.generation = generation
        source = history.source
        library = history.library
        self.run = token
        start = run.start
        self.reach = reach
        photos = run.media != .videos && left == 0
        videos = run.media != .photos && run.videosDone && !run.videosLeftOut && all <= left
        members = history.policy.chosenMembers
        minimum = history.policy.minimum
        continues = history.continued.map { Before(source: $0.source, library: $0.library) }
    }

    func body() throws -> Data {
        var fields: [String: Any] = ["albumId": albumId, "generation": generation, "source": source, "library": library, "start": start ?? NSNull(),
                                     "reach": reach, "photos": photos, "videos": videos, "members": members, "minimum": minimum]
        fields["run"] = run
        fields["continues"] = continues.map { ["source": $0.source, "library": $0.library] }
        return try JSONSerialization.data(withJSONObject: fields)
    }
}

extension HistoryFile {
    // A file of its own: the window saves the history that it holds, and must not bring back a report that is done.
    private var reportFile: URL { file.deletingPathExtension().appendingPathExtension("reports.json") }
    package var reportsForChecks: URL { reportFile }

    func reports() -> [LibraryReport] {
        (try? Data(contentsOf: reportFile)).flatMap { try? JSONDecoder().decode([LibraryReport].self, from: $0) } ?? []
    }

    func save(_ reports: [LibraryReport]) throws {
        guard !reports.isEmpty else {
            if FileManager.default.fileExists(atPath: reportFile.path) { try FileManager.default.removeItem(at: reportFile) }
            return
        }
        // Without an old one the next import only begins earlier.
        try JSONEncoder().encode(Array(reports.suffix(50))).write(to: reportFile, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: reportFile.path)
    }

    /// Write down the import once. The caller saves the history.
    func note(_ history: inout History, run: String?, result: TransferProgress) throws {
        guard history.importRun?.reported != true, let report = LibraryReport(history, run: run, result: result) else { return }
        try save(reports() + [report])
        history.importRun?.reported = true
        history.continued = nil
    }
}

extension AlbumClient {
    /// The libraries of the person this computer sends for. Nothing without a code.
    public func libraries() async throws -> [AlbumLibrary] {
        struct Answer: Decodable { let member: String; let libraries: [AlbumLibrary] }
        guard let member else { return [] }
        let answer = try decode(Answer.self, await request("import/history"))
        guard answer.member == member, answer.libraries.allSatisfy({ library in
            [library.photos, library.videos].allSatisfy { days in
                days.map { LocalDay.date($0.to) != nil && ($0.from.map { LocalDay.date($0) != nil } ?? true) } ?? true
            }
        }) else { throw TransferError.contract }
        return answer.libraries
    }

    /// Hand over the reports that wait, oldest first. What the album cannot use any more is dropped: then the next import begins earlier.
    public func deliverReports(_ store: HistoryFile) async throws {
        guard let member, let albumId else { return }
        for report in store.reports() where report.albumId == albumId {
            if report.member == member {
                var request = URLRequest(url: address.url.appendingPathComponent("api/import/history"))
                request.httpMethod = "POST"
                request.setValue("application/json", forHTTPHeaderField: "Content-Type")
                request.httpBody = try report.body()
                let (_, status) = try await exchange(request)
                guard [200, 202, 400, 404, 409].contains(status) else { throw TransferError.connection }
            }
            try store.save(store.reports().filter { $0 != report })
        }
    }

    /// After an import, and whenever the album is opened. A report that does not get through waits for the next time.
    public static func deliverReports(_ store: HistoryFile, keys: AlbumKeys) async {
        guard !store.reports().isEmpty, let history = try? store.load() else { return }
        try? await saved(history, keys: keys).deliverReports(store)
    }
}
