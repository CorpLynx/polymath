import Foundation

/// A study day runs from `dayStartHour` (default 4 am) to the same hour the next day, in the device's current
/// time zone. Streaks, daily caps and due dates all use it, so late-night study counts toward the right day.
public struct StudyCalendar: Sendable, Hashable {
    public static let defaultDayStartHour = 4

    public var dayStartHour: Int
    public var timeZone: TimeZone

    public init(dayStartHour: Int = StudyCalendar.defaultDayStartHour, timeZone: TimeZone = .current) {
        self.dayStartHour = min(max(dayStartHour, 0), 23)
        self.timeZone = timeZone
    }

    private var calendar: Calendar {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = timeZone
        return cal
    }

    /// The moment the study day containing `date` began.
    public func startOfStudyDay(containing date: Date) -> Date {
        let cal = calendar
        let todays = boundary(onCalendarDayOf: date, cal)
        if date >= todays { return todays }
        let yesterday = cal.date(byAdding: .day, value: -1, to: date) ?? date
        return boundary(onCalendarDayOf: yesterday, cal)
    }

    /// The moment the next study day begins.
    public func startOfNextStudyDay(after date: Date) -> Date {
        let cal = calendar
        let start = startOfStudyDay(containing: date)
        let nextDay = cal.date(byAdding: .day, value: 1, to: cal.startOfDay(for: start)) ?? start
        return boundary(onCalendarDayOf: nextDay, cal)
    }

    /// The calendar date the study day began on, "yyyy-MM-dd". Stable across devices in the same zone, so
    /// duplicate StudyDay rows from sync can be merged by it.
    public func dayKey(for date: Date) -> String {
        let c = calendar.dateComponents([.year, .month, .day], from: startOfStudyDay(containing: date))
        return String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0)
    }

    public func isSameStudyDay(_ a: Date, _ b: Date) -> Bool {
        startOfStudyDay(containing: a) == startOfStudyDay(containing: b)
    }

    /// Whole study days from `a` to `b` (negative when `b` is earlier).
    public func studyDays(from a: Date, to b: Date) -> Int {
        let cal = calendar
        let start = cal.startOfDay(for: startOfStudyDay(containing: a))
        let end = cal.startOfDay(for: startOfStudyDay(containing: b))
        return cal.dateComponents([.day], from: start, to: end).day ?? 0
    }

    /// `dayStartHour`:00 on the calendar day of `date`. If DST skips that hour, the first valid time after it.
    private func boundary(onCalendarDayOf date: Date, _ cal: Calendar) -> Date {
        cal.date(bySettingHour: dayStartHour, minute: 0, second: 0, of: date, matchingPolicy: .nextTime,
                 repeatedTimePolicy: .first, direction: .forward) ?? cal.startOfDay(for: date)
    }
}
