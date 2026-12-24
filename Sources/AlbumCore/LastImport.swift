import Foundation

// Where the next import begins. The Windows app has the same rules: both check them with Fixtures/LastImport.json.

/// A day on the calendar of this Mac as "2026-12-15", never a moment in UTC. Such days compare as text.
public enum LocalDay {
    private static func formatter(_ zone: TimeZone) -> DateFormatter {
        let result = DateFormatter()
        result.locale = Locale(identifier: "en_US_POSIX")
        result.calendar = Calendar(identifier: .gregorian)
        result.timeZone = zone
        result.dateFormat = "yyyy-MM-dd"
        return result
    }

    public static func text(_ date: Date, zone: TimeZone = .current) -> String { formatter(zone).string(from: date) }
    public static func date(_ text: String, zone: TimeZone = .current) -> Date? { formatter(zone).date(from: text) }
}

/// One import from Start to its end, also when the app is closed in between.
public struct ImportRun: Codable, Equatable, Sendable {
    /// The last day that this import could know: the day on which the app read the library. In an export or a folder it is
    /// the newest day in there, because what was taken between the export and today is missing. nil: no day is known.
    public let reach: String?
    let start, end: String?
    let media: MediaChoice
    let rules: [String: Rule]
    var photosLeftOut: Int?
    var videosLeftOut: Bool
    /// Every chosen video was handed over, or there was none. An import that goes on after a restart sends only its photos.
    public internal(set) var videosDone: Bool
    /// The person this import is sent for, when the computer is connected with a code. See LibraryDays.swift.
    var member: String?
    var reported: Bool?

    public init(read: String?, newest: String? = nil, export: Bool = false, start: String? = nil, end: String? = nil,
                media: MediaChoice, rules: [String: Rule] = [:], videosLeftOut: Bool = false, videosDone: Bool = true) {
        // A newest day after the day of reading comes from a camera with a wrong clock and says nothing.
        let known = read.flatMap { read in export ? newest.flatMap { $0 <= read ? $0 : nil } : read }
        reach = known.map { min($0, end ?? $0) }
        self.start = start
        self.end = end
        self.media = media
        self.rules = rules.filter { $0.value != .neutral }
        self.videosLeftOut = videosLeftOut
        self.videosDone = videosDone
        photosLeftOut = media == .videos ? 0 : nil
    }
}

/// Up to which day the photos and the videos of one source are in one album.
public struct ImportDays: Codable, Equatable, Sendable {
    public var photos, videos: String?
    public var rules: [String: Rule]?
    /// The first day of the photos without a gap before `photos`. nil: all of them, or nobody knows.
    var photosFrom: String?

    public init(photos: String? = nil, videos: String? = nil, rules: [String: Rule]? = nil) {
        self.photos = photos
        self.videos = videos
        self.rules = rules
    }

    private static func moved(_ kept: String?, by run: ImportRun) -> String? {
        guard let reach = run.reach, run.start.map({ $0 <= reach }) ?? true else { return kept }
        guard let kept else { return reach }
        // Days between the kept one and a later start were never imported. The next import has to find them.
        if let start = run.start, start > kept { return kept }
        return max(kept, reach)
    }

    public mutating func finish(_ run: ImportRun, photosLeftOut: Bool, videosLeftOut: Bool) {
        if run.media != .videos {
            if !photosLeftOut, let reach = run.reach {
                let before = photos
                photos = Self.moved(photos, by: run)
                if before == nil { photosFrom = photos == nil ? nil : run.start }
                else if let from = photosFrom, reach >= from { photosFrom = run.start.map { min($0, from) } }
            }
            rules = run.rules
        }
        if run.media != .photos, run.videosDone, !videosLeftOut { videos = Self.moved(videos, by: run) }
    }

    /// The first day of the next import, included. nil: nothing is proposed.
    public func start(for media: MediaChoice, today: String) -> String? {
        let day: String?
        switch media {
        case .photos: day = photos
        case .videos: day = videos
        case .both: day = photos.flatMap { photos in videos.map { min(photos, $0) } }
        }
        return day.flatMap { $0 <= today ? $0 : nil }
    }

    /// For a history from before these days were kept: the latest day that its receipts know.
    public static func older(known: [String], failed: Bool, unfinished: Bool, end: String?, today: String) -> String? {
        guard !failed, !unfinished, let latest = known.filter({ $0 > "1970-01-02" && $0 <= today }).max() else { return nil }
        return min(latest, end ?? latest)
    }

    /// Somebody is allowed more than at the last import, so older photos were left out until now.
    public func allowsMore(_ now: [String: Rule]) -> Bool {
        guard let rules else { return false }
        func rank(_ rule: Rule?) -> Int {
            switch rule ?? .neutral {
            case .exclude: 0
            case .neutral: 1
            case .withOthers: 2
            case .include: 3
            }
        }
        return Set(rules.keys).union(now.keys).contains { rank(now[$0]) > rank(rules[$0]) }
    }
}

public struct DateRange: Codable, Equatable, Sendable {
    let start, end: Date?
}

extension Policy {
    /// Begin at the day of the last import. The range that the person chose is kept beside it and comes back when there is no such day.
    public mutating func propose(_ day: Date?) {
        let own = ownDates ?? DateRange(start: startDate, end: endDate)
        startDate = day ?? own.start
        endDate = day == nil ? own.end : nil
        ownDates = day == nil ? nil : own
    }

    /// For this import only: the person's own range stays kept.
    public mutating func beginEarlier(_ day: Date) {
        if ownDates == nil { ownDates = DateRange(start: startDate, end: endDate) }
        startDate = day
    }

    public mutating func chooseDates(start: Date?, end: Date?) {
        startDate = start
        endDate = end
        ownDates = nil
    }
}

extension History {
    /// The page asks for this at every change, and a family has tens of thousands of receipts. Compare moments and write
    /// only the latest one as a day: a text for each receipt took seconds.
    private func older(_ receipts: [String: Receipt], today: String, zone: TimeZone) -> String? {
        guard !receipts.isEmpty, let midnight = LocalDay.date(today, zone: zone) else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        guard let tomorrow = calendar.date(byAdding: .day, value: 1, to: midnight).map(calendar.startOfDay) else { return nil }
        let latest = receipts.values.lazy.map(\.revision).filter { $0 < tomorrow }.max()
        return ImportDays.older(known: latest.map { [LocalDay.text($0, zone: zone)] } ?? [],
                         failed: receipts.values.contains { $0.result == .failed }, unfinished: unfinished,
                         end: policy.endDate.map { LocalDay.text($0, zone: zone) }, today: today)
    }

    public func importedDays(now: Date = Date(), zone: TimeZone = .current) -> ImportDays {
        if let imported { return imported }
        let today = LocalDay.text(now, zone: zone)
        var days = ImportDays(photos: older(receipts, today: today, zone: zone), videos: older(videoResults ?? [:], today: today, zone: zone))
        days.photosFrom = (policy.ownDates?.start ?? policy.startDate).map { LocalDay.text($0, zone: zone) }
        return days
    }

    public func nextStart(for media: MediaChoice, now: Date = Date(), zone: TimeZone = .current) -> Date? {
        guard !unfinished else { return nil }
        return importedDays(now: now, zone: zone).start(for: media, today: LocalDay.text(now, zone: zone))
            .flatMap { LocalDay.date($0, zone: zone) }
    }
}

/// Photos from shortly before the last import that match now and were never sent. Photos often finds a name days after the picture was taken.
public struct LatePhotos: Equatable, Sendable {
    public let count: Int
    public let start: Date
}

extension History {
    public func latePhotos(in shots: [Shot], before day: Date, policy: Policy, days: Int = 30, now: Date = Date(), zone: TimeZone = .current) -> LatePhotos? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        guard !unfinished, var start = calendar.date(byAdding: .day, value: -days, to: day) else { return nil }
        // What the person left out with a first day of their own stays out.
        if let from = importedDays(now: now, zone: zone).photosFrom.flatMap({ LocalDay.date($0, zone: zone) }) { start = max(start, from) }
        var wide = policy
        wide.startDate = start
        wide.endDate = nil
        wide.includeUnlabelled = nil        // this is about names that came later
        let count = shots.lazy.filter { shot in
            guard let date = shot.date, date >= start, date < day, receipts[shot.id] == nil else { return false }
            return wide.evaluate(shot) == .ready
        }.count
        return count > 0 ? LatePhotos(count: count, start: start) : nil
    }
}

extension HistoryFile {
    /// Keep what this import covers before anything is sent. An import that goes on keeps what it began with.
    public func begin(_ run: ImportRun, expected: History) throws -> History {
        var current = try load()
        guard current.library == expected.library, current.address == expected.address, current.policy == expected.policy,
              current.albumId == expected.albumId, current.generation == expected.generation,
              current.sameTransfer(as: expected) else { throw TransferError.changed }
        guard !current.unfinished else { return current }
        // From now on only finished imports count. The receipts of a stopped one must never look like an older history.
        current.imported = current.importedDays()
        current.importRun = run
        try save(current)
        return current
    }

    /// The photos are done and the videos of the same import come next.
    public func photosDone(_ result: TransferProgress) throws {
        var current = try load()
        guard current.importRun != nil else { return }
        current.importRun?.photosLeftOut = result.leftOut
        try save(current)
    }

    /// Only for an import that came to its end.
    public func finish(_ result: TransferProgress) throws {
        var current = try load()
        guard !current.unfinished, let run = current.importRun else { return }
        try note(&current, run: nil, result: result)
        let all = result.leftOut, photos = run.photosLeftOut ?? all
        var days = current.importedDays()
        days.finish(run, photosLeftOut: photos > 0, videosLeftOut: run.videosLeftOut || all > photos)
        current.imported = days
        current.importRun = nil
        try save(current)
    }
}
