import Foundation

private func localCalendar(_ zone: TimeZone) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone
    return calendar
}

extension AlbumInfo {
    /// Treat a day as a calendar date on this Mac, never as midnight UTC.
    public func suggestedStart(history: History, zone: TimeZone = .current) -> Date? {
        guard history.receipts.isEmpty, !history.unfinished, let photos, photos > 0,
              let newest, newest.utf8.count == 10 else { return nil }
        let calendar = localCalendar(zone)
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = calendar
        formatter.timeZone = zone
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.isLenient = false
        guard let day = formatter.date(from: newest), formatter.string(from: day) == newest,
              let suggestion = calendar.date(byAdding: .day, value: -30, to: day) else { return nil }
        return calendar.startOfDay(for: suggestion)
    }
}

extension Policy {
    public func includesDate(_ date: Date?) -> Bool {
        guard let date else { return startDate == nil && endDate == nil }
        if let startDate, date < startDate { return false }
        if let endDate, Calendar.current.compare(date, to: endDate, toGranularity: .day) == .orderedDescending { return false }
        return true
    }
}

/// Photos of the chosen days that only the rule about people keeps out. Without this, an import that misses today's
/// photos looks as if there were none: "Too few included people" counts the whole library.
public struct DatedLeftOut: Sendable {
    /// Photos found nobody in it: there is no face, or Photos on this Mac has not looked at it yet.
    public private(set) var withoutFaces = 0
    /// Photos found somebody, and nobody has a name.
    public private(set) var withoutNames = 0
    /// Somebody has a name, but too few of them are included.
    public private(set) var tooFew = 0
    /// The first ones of the library, which lists the newest first.
    public private(set) var examples = [Shot]()
    public var count: Int { withoutFaces + withoutNames + tooFew }

    mutating func add(_ shot: Shot, unnamed: Set<String>) {
        if !shot.cards.subtracting(shot.petCards).isSubset(of: unnamed) { tooFew += 1 }
        else if shot.unnamed || !shot.cards.isEmpty { withoutNames += 1 }
        else { withoutFaces += 1 }
        if examples.count < 12 { examples.append(shot) }
    }
}

/// Photos of the chosen days in which nobody has a name in Photos. The album can look for the family in them.
public struct NamelessShots: Sendable {
    public private(set) var count = 0
    public private(set) var examples = [Shot]()

    mutating func add(_ shot: Shot) {
        count += 1
        if examples.count < 12 { examples.append(shot) }
    }
}

extension Policy {
    /// Only from a first day on: a whole library without names would be receipts, landscapes and other people's children.
    /// A photo in which the person chose somebody, or a pet, goes the usual way.
    func namelessInDays(_ shot: Shot) -> Bool {
        shot.nameless && startDate != nil && selectedCards(in: shot).isEmpty && !hasPet(shot)
    }

    /// Everything but the people is right, and the person chose the days.
    func passesButPeople(_ shot: Shot) -> Bool {
        (startDate != nil || endDate != nil) && includesDate(shot.date) && permitsSource(shot)
            && !(shot.rejected || shot.skippedAlbum || shot.screenshot || favoritesOnly && !shot.favorite)
    }
}

extension Plan {
    /// A zero key groups undated selections in the unrestricted view.
    public func selectedByYear(zone: TimeZone = .current) -> [Int: Int] {
        let calendar = localCalendar(zone)
        return ready.reduce(into: [:]) { counts, shot in
            let year = shot.date.map { calendar.component(.year, from: $0) } ?? 0
            counts[year, default: 0] += 1
        }
    }
}

/// Dates affect the choice of a local example independently of import eligibility.
public struct FaceExamples: Sendable {
    public typealias Example = (id: String, region: PeopleIndex.Region, date: Date?)
    private var cards = [String: [Example]]()
    public init() {}

    public mutating func add(_ shot: Shot, regions: [String: PeopleIndex.Region]) {
        guard !shot.hidden, !shot.screenshot else { return }
        for (card, region) in regions where region.size > 0 {
            cards[card, default: []].append((shot.id, region, shot.date))
        }
    }

    public func example(for card: String, since start: Date?) -> Example? {
        guard let choices = cards[card] else { return nil }
        var largest: Example?
        var recent: Example?
        for crop in choices {
            if crop.region.size > (largest?.region.size ?? 0) { largest = crop }
            if let start, let date = crop.date, date >= start, crop.region.size > (recent?.region.size ?? 0) {
                recent = crop
            }
        }
        return recent ?? largest
    }
}
