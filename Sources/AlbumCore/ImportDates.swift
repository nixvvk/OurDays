import Foundation

private func localCalendar(_ zone: TimeZone) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone
    return calendar
}

extension AlbumInfo {
    /// Treat a day as a calendar date on this Mac, never as midnight UTC.
    public func suggestedStart(history: History, zone: TimeZone = .current) -> Date? {
        guard history.receipts.isEmpty, history.pending == nil, let photos, photos > 0,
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
        guard let startDate else { return true }
        return date.map { $0 >= startDate } ?? false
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
