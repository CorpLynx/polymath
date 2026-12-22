import Foundation
import Testing
@testable import PolymathCore

@Suite struct StudyCalendarTests {
    let ny = TimeZone(identifier: "America/New_York")!

    func date(_ s: String, _ tz: TimeZone) -> Date {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = tz
        f.dateFormat = "yyyy-MM-dd HH:mm"
        return f.date(from: s)!
    }

    @Test func lateNightCountsTowardThePreviousDay() {
        let cal = StudyCalendar(dayStartHour: 4, timeZone: ny)
        #expect(cal.dayKey(for: date("2026-12-22 01:30", ny)) == "2026-12-21")
        #expect(cal.dayKey(for: date("2026-12-22 03:59", ny)) == "2026-12-21")
        #expect(cal.dayKey(for: date("2026-12-22 04:00", ny)) == "2026-12-22")
        #expect(cal.dayKey(for: date("2026-12-22 23:59", ny)) == "2026-12-22")
        #expect(cal.isSameStudyDay(date("2026-12-21 22:00", ny), date("2026-12-22 02:00", ny)))
        #expect(!cal.isSameStudyDay(date("2026-12-22 03:00", ny), date("2026-12-22 05:00", ny)))
    }

    @Test func boundariesAreAtTheStartHour() {
        let cal = StudyCalendar(dayStartHour: 4, timeZone: ny)
        #expect(cal.startOfStudyDay(containing: date("2026-12-22 01:30", ny)) == date("2026-12-21 04:00", ny))
        #expect(cal.startOfNextStudyDay(after: date("2026-12-22 01:30", ny)) == date("2026-12-22 04:00", ny))
        #expect(cal.startOfNextStudyDay(after: date("2026-12-22 04:00", ny)) == date("2026-12-23 04:00", ny))
    }

    @Test func midnightStartMatchesCalendarDays() {
        let cal = StudyCalendar(dayStartHour: 0, timeZone: ny)
        #expect(cal.dayKey(for: date("2026-12-22 00:00", ny)) == "2026-12-22")
        #expect(cal.dayKey(for: date("2026-12-21 23:59", ny)) == "2026-12-21")
    }

    @Test func daylightSavingDaysStillHaveOneBoundary() {
        // US clocks spring forward on 2026-03-08 at 2:00 and fall back on 2026-11-01 at 2:00.
        let cal = StudyCalendar(dayStartHour: 4, timeZone: ny)
        let spring = cal.startOfStudyDay(containing: date("2026-03-08 12:00", ny))
        #expect(spring == date("2026-03-08 04:00", ny))
        #expect(cal.startOfNextStudyDay(after: spring).timeIntervalSince(spring) == 24 * 3600)
        let fall = cal.startOfStudyDay(containing: date("2026-10-31 12:00", ny))
        #expect(cal.startOfNextStudyDay(after: fall).timeIntervalSince(fall) == 25 * 3600)
        #expect(cal.dayKey(for: date("2026-11-01 01:30", ny)) == "2026-10-31")
    }

    @Test func skippedStartHourUsesNextValidTime() {
        // A 2 am start hour doesn't exist on spring-forward day; the day starts at 3 am instead.
        let cal = StudyCalendar(dayStartHour: 2, timeZone: ny)
        #expect(cal.startOfStudyDay(containing: date("2026-03-08 12:00", ny)) == date("2026-03-08 03:00", ny))
    }

    @Test func currentZoneAppliesAfterTravel() {
        // 01:00 in Tokyo on Dec 23 is 11:00 on Dec 22 in New York.
        let tokyo = TimeZone(identifier: "Asia/Tokyo")!
        let moment = date("2026-12-23 01:00", tokyo)
        #expect(StudyCalendar(timeZone: tokyo).dayKey(for: moment) == "2026-12-22")
        #expect(StudyCalendar(timeZone: ny).dayKey(for: moment) == "2026-12-22")
        #expect(StudyCalendar(timeZone: tokyo).dayKey(for: date("2026-12-23 05:00", tokyo)) == "2026-12-23")
    }

    @Test func dayCountsUseStudyDays() {
        let cal = StudyCalendar(dayStartHour: 4, timeZone: ny)
        #expect(cal.studyDays(from: date("2026-12-21 23:00", ny), to: date("2026-12-22 03:00", ny)) == 0)
        #expect(cal.studyDays(from: date("2026-12-21 23:00", ny), to: date("2026-12-22 05:00", ny)) == 1)
        #expect(cal.studyDays(from: date("2026-12-25 12:00", ny), to: date("2026-12-22 12:00", ny)) == -3)
    }

    @Test func startHourIsClamped() {
        #expect(StudyCalendar(dayStartHour: 30).dayStartHour == 23)
        #expect(StudyCalendar(dayStartHour: -2).dayStartHour == 0)
    }
}
