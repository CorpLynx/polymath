import Foundation

/// How long a course takes at the learner's daily pace, for the draft review.
public enum CourseEstimate {
    /// Study days needed for `hours` at `dailyMinutes` a day (at least one).
    public static func days(hours: Double, dailyMinutes: Int) -> Int {
        guard hours > 0 else { return 0 }
        return max(1, Int((hours * 60 / Double(max(dailyMinutes, 1))).rounded(.up)))
    }

    /// Weeks of daily study (at least one for any non-empty course).
    public static func weeks(hours: Double, dailyMinutes: Int) -> Int {
        let d = days(hours: hours, dailyMinutes: dailyMinutes)
        return d == 0 ? 0 : max(1, Int((Double(d) / 7).rounded(.up)))
    }
}
