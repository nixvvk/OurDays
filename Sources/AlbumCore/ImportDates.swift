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
