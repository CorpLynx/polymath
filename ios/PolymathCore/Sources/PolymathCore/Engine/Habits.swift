import Foundation

/// Study streaks with freezes. A day counts when anything was studied. Every 7 studied days in a row earn a
/// freeze (holding at most two), and a missed day uses one automatically, so one bad day doesn't end a streak.
public struct Streak: Hashable, Sendable {
    public var current: Int
    public var freezes: Int
    /// Days that were saved by a freeze, as dayKeys.
    public var frozenDays: [String]
    public var studiedToday: Bool

    public static let maxFreezes = 2
    public static let daysPerFreeze = 7

    /// `studiedDays` are dayKeys ("yyyy-MM-dd") with activity. Today not studied yet doesn't break the streak.
    public static func compute(studiedDays: Set<String>, today: String) -> Streak {
        guard let first = studiedDays.filter({ $0 <= today }).min() else {
            return Streak(current: 0, freezes: 0, frozenDays: [], studiedToday: false)
        }
        var streak = 0, freezes = 0, studiedRun = 0
        var frozen: [String] = []
        var day = first
        while day <= today {
            if studiedDays.contains(day) {
                streak += 1
                studiedRun += 1
                if studiedRun % daysPerFreeze == 0 { freezes = min(maxFreezes, freezes + 1) }
            } else if day != today {
                if freezes > 0 && streak > 0 {
                    freezes -= 1
                    frozen.append(day)
                } else {
                    streak = 0
                    studiedRun = 0
                    frozen.removeAll()
                }
            }
            guard let next = DayKey.adding(1, to: day) else { break }
            day = next
        }
        return Streak(current: streak, freezes: freezes, frozenDays: frozen, studiedToday: studiedDays.contains(today))
    }
}

/// "yyyy-MM-dd" arithmetic on calendar dates (no time zone involved).
public enum DayKey {
    private static let calendar: Calendar = {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "UTC")!
        return c
    }()

    public static func date(_ key: String) -> Date? {
        let parts = key.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        return calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2]))
    }

    public static func key(_ date: Date) -> String {
        let c = calendar.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0)
    }

    public static func adding(_ days: Int, to key: String) -> String? {
        date(key).flatMap { calendar.date(byAdding: .day, value: days, to: $0) }.map(Self.key)
    }
}

/// Study time counts only while the app is in front and the learner interacted within the last two minutes.
public struct ActiveTimeClock: Sendable, Hashable {
    public static let idleLimit: TimeInterval = 120

    private var lastInteraction: Date?
    private var countedUntil: Date?

    public init() {}

    /// Records an interaction and returns the active seconds since the last one (at most two minutes).
    @discardableResult
    public mutating func interaction(at date: Date) -> TimeInterval {
        let added = accrue(to: date)
        lastInteraction = date
        countedUntil = date
        return added
    }

    /// Seconds to count up to `date` without a new interaction (for periodic flushing).
    public mutating func accrue(to date: Date) -> TimeInterval {
        guard let last = lastInteraction, let counted = countedUntil else { return 0 }
        let end = min(date, last.addingTimeInterval(Self.idleLimit))
        let added = max(0, end.timeIntervalSince(counted))
        countedUntil = max(counted, end)
        return added
    }

    /// The app left the foreground: count what's owed and stop the clock.
    public mutating func pause(at date: Date) -> TimeInterval {
        let added = accrue(to: date)
        lastInteraction = nil
        countedUntil = nil
        return added
    }
}

/// Local notifications for the next two days. At most two a day: the daily reminder (only if today's session
/// isn't done) and "streak at risk" at 8 pm (only if nothing was studied and there's a streak to lose).
public struct PlannedNotification: Hashable, Sendable {
    public enum Kind: String, Sendable { case dailyReminder, streakAtRisk }
    public var kind: Kind
    public var fireDate: Date
    public var title: String
    public var body: String
    public var identifier: String { "\(kind.rawValue)-\(Int(fireDate.timeIntervalSince1970))" }
}

public enum ReminderPlanner {
    public static let streakReminderMinute = 20 * 60
    public static let maxPerDay = 2

    public struct Inputs: Sendable {
        public var reminderMinuteOfDay: Int?
        public var dailyReminderEnabled: Bool
        public var streakReminderEnabled: Bool
        public var sessionDoneToday: Bool
        public var studiedToday: Bool
        public var streak: Int
        public var cardsDue: Int
        public var nextLessonTitle: String?

        public init(reminderMinuteOfDay: Int?, dailyReminderEnabled: Bool = true, streakReminderEnabled: Bool = true,
                    sessionDoneToday: Bool, studiedToday: Bool, streak: Int, cardsDue: Int, nextLessonTitle: String?) {
            self.reminderMinuteOfDay = reminderMinuteOfDay
            self.dailyReminderEnabled = dailyReminderEnabled
            self.streakReminderEnabled = streakReminderEnabled
            self.sessionDoneToday = sessionDoneToday
            self.studiedToday = studiedToday
            self.streak = streak
            self.cardsDue = cardsDue
            self.nextLessonTitle = nextLessonTitle
        }
    }

    public static func plan(now: Date, inputs: Inputs, timeZone: TimeZone = .current) -> [PlannedNotification] {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = timeZone
        let today = cal.startOfDay(for: now)
        var out: [PlannedNotification] = []
        for offset in 0..<2 {
            guard let day = cal.date(byAdding: .day, value: offset, to: today) else { continue }
            let isToday = offset == 0
            var dayItems: [PlannedNotification] = []
            if inputs.dailyReminderEnabled, let minute = inputs.reminderMinuteOfDay,
               !(isToday && inputs.sessionDoneToday),
               let fire = cal.date(byAdding: .minute, value: minute, to: day), fire > now {
                dayItems.append(PlannedNotification(kind: .dailyReminder, fireDate: fire,
                                                    title: String(localized: "Time for today's session", bundle: .module),
                                                    body: reminderBody(inputs)))
            }
            // Tomorrow's streak reminder assumes today keeps the streak alive.
            let streakAtStake = isToday ? (inputs.streak > 0 && !inputs.studiedToday) : (inputs.streak > 0 || inputs.studiedToday)
            if inputs.streakReminderEnabled, streakAtStake,
               let fire = cal.date(byAdding: .minute, value: streakReminderMinute, to: day), fire > now {
                let days = isToday ? inputs.streak : inputs.streak + (inputs.studiedToday ? 0 : 1)
                dayItems.append(PlannedNotification(
                    kind: .streakAtRisk, fireDate: fire,
                    title: String(localized: "Keep your streak going", bundle: .module),
                    body: String(localized: "A few minutes today keeps your \(days)-day streak.", bundle: .module)))
            }
            out += dayItems.sorted { $0.fireDate < $1.fireDate }.prefix(maxPerDay)
        }
        return out
    }

    static func reminderBody(_ i: Inputs) -> String {
        switch (i.cardsDue, i.nextLessonTitle) {
        case (0, let lesson?): String(localized: "Next up: \(lesson).", bundle: .module)
        case (let n, let lesson?): String(localized: "\(n) cards to review, then \(lesson).", bundle: .module)
        case (let n, nil) where n > 0: String(localized: "\(n) cards to review.", bundle: .module)
        default: String(localized: "Keep your daily habit going.", bundle: .module)
        }
    }
}
