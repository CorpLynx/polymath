import Foundation
import Observation
import PolymathCore
import SwiftData

/// Every write to SwiftData goes through here, on the main actor. Screens read with @Query and call Store to
/// change things, so the rules (state machines, resume points, completion) live in one place.
@MainActor @Observable
public final class Store {
    public static let sampleOriginKey = "sample:intro-chemistry"

    public let context: ModelContext
    /// Kept alive here: a ModelContext doesn't retain its container, and models trap once it's gone.
    public let container: ModelContainer
    /// Set when a save fails, for the app-wide error banner.
    public private(set) var lastError: String?

    public init(container: ModelContainer) {
        self.container = container
        self.context = container.mainContext
    }

    // MARK: Sample course

    /// Imports the bundled sample course unless a copy already exists (here or synced from another device).
    @discardableResult
    public func importSampleCourseIfNeeded(from url: URL?) throws -> Course? {
        let key = Self.sampleOriginKey
        var existing = FetchDescriptor<Course>(predicate: #Predicate { $0.originKey == key })
        existing.fetchLimit = 1
        if let course = try context.fetch(existing).first { return course }
        guard let url else { return nil }
        let package = try CoursePackage.decode(from: Data(contentsOf: url))
        return try LivePackageImporter(status: .active, originKey: key).importPackage(package, into: context)
    }

    // MARK: Lookups

    public func course(id: UUID) -> Course? {
        var d = FetchDescriptor<Course>(predicate: #Predicate { $0.id == id })
        d.fetchLimit = 1
        return try? context.fetch(d).first
    }

    public func lesson(id: UUID) -> Lesson? {
        var d = FetchDescriptor<Lesson>(predicate: #Predicate { $0.id == id })
        d.fetchLimit = 1
        return try? context.fetch(d).first
    }

    /// The course opened most recently, for Continue.
    public func mostRecentCourse() -> Course? {
        let active = CourseStatus.active.rawValue
        var d = FetchDescriptor<Course>(predicate: #Predicate { $0.statusRaw == active },
                                        sortBy: [SortDescriptor(\.lastOpenedAt, order: .reverse),
                                                 SortDescriptor(\.createdAt, order: .reverse)])
        d.fetchLimit = 1
        return try? context.fetch(d).first
    }

    // MARK: Profile

    /// The single LearnerProfile, created on first use. Sync can produce duplicates; the oldest wins.
    public func profile() -> LearnerProfile {
        let all = (try? context.fetch(FetchDescriptor<LearnerProfile>(sortBy: [SortDescriptor(\.createdAt)]))) ?? []
        if let first = all.first {
            for duplicate in all.dropFirst() { context.delete(duplicate) }
            if all.count > 1 { save() }
            return first
        }
        let profile = LearnerProfile()
        context.insert(profile)
        save()
        return profile
    }

    public func studyCalendar() -> StudyCalendar {
        StudyCalendar(dayStartHour: profile().dayStartHour)
    }

    public func completeOnboarding(dailyGoalMinutes: Int, reminderMinuteOfDay: Int?) {
        let p = profile()
        p.dailyGoalMinutes = dailyGoalMinutes
        p.reminderMinuteOfDay = reminderMinuteOfDay
        p.dailyReminderEnabled = reminderMinuteOfDay != nil
        p.onboardingCompletedAt = .now
        save()
    }

    // MARK: Lessons

    /// Opening a lesson starts its module and makes it the course's resume point.
    public func didOpen(_ lesson: Lesson, at date: Date = .now) {
        lesson.lastOpenedAt = date
        if let module = lesson.module, module.state == .available {
            module.state = (try? module.state.transition(to: .inProgress)) ?? module.state
        }
        if let course = lesson.course {
            course.lastOpenedAt = date
            course.resumePoint = ResumePoint(lessonID: lesson.id, position: lesson.position)
        }
        save()
    }

    /// Saves the reading position (called debounced from the lesson view). Read lessons complete at 90% scroll.
    public func savePosition(_ lesson: Lesson, position: Double, at date: Date = .now) {
        let fraction = min(max(position, 0), 1)
        lesson.position = fraction
        if lesson.kind != .watch { lesson.progress = max(lesson.progress, fraction) }
        lesson.course?.resumePoint = ResumePoint(lessonID: lesson.id, position: fraction)
        lesson.course?.lastOpenedAt = date
        completeIfDone(lesson, at: date)
    }

    /// Saves how far through its video range a watch lesson has got. Watch lessons complete at 90%.
    public func saveWatchProgress(_ lesson: Lesson, fraction: Double, at date: Date = .now) {
        lesson.watchedFraction = max(lesson.watchedFraction, min(max(fraction, 0), 1))
        if lesson.kind == .watch { lesson.progress = max(lesson.progress, lesson.watchedFraction) }
        completeIfDone(lesson, at: date)
    }

    private func completeIfDone(_ lesson: Lesson, at date: Date) {
        if !lesson.isComplete, LessonCompletion.isComplete(kind: lesson.kind, scrollFraction: lesson.progress,
                                                           watchedFraction: lesson.watchedFraction) {
            markComplete(lesson, at: date)
        } else {
            save()
        }
    }

    public func markComplete(_ lesson: Lesson, at date: Date = .now) {
        guard lesson.completedAt == nil else { return }
        lesson.completedAt = date
        lesson.progress = 1
        let day = studyDay(for: date)
        day.lessonsCompleted += 1
        save()
    }

    public func markIncomplete(_ lesson: Lesson) {
        lesson.completedAt = nil
        save()
    }

    // MARK: Courses

    public func setStatus(_ course: Course, to status: CourseStatus) throws {
        course.lifecycle = try course.lifecycle.transition(to: status)
        save()
    }

    public func unarchive(_ course: Course) throws {
        course.lifecycle = try course.lifecycle.unarchived()
        save()
    }

    public func delete(_ course: Course) {
        context.delete(course)
        save()
    }

    // MARK: Study days

    /// Today's StudyDay row (by the learner's study-day boundary), created if needed.
    public func studyDay(for date: Date = .now) -> StudyDay {
        let calendar = studyCalendar()
        let key = calendar.dayKey(for: date)
        let descriptor = FetchDescriptor<StudyDay>(predicate: #Predicate { $0.dayKey == key })
        if let day = try? context.fetch(descriptor).first { return day }
        let day = StudyDay(dayKey: key, date: calendar.startOfStudyDay(containing: date))
        context.insert(day)
        return day
    }

    /// Sync can create two rows for the same day on different devices; merge them by summing. The row kept is
    /// the same on every device (lowest id), otherwise two devices could each delete the other's row.
    public func mergeDuplicateStudyDays() {
        guard let all = try? context.fetch(FetchDescriptor<StudyDay>()) else { return }
        var keep: [String: StudyDay] = [:]
        for day in all.sorted(by: { $0.id.uuidString < $1.id.uuidString }) {
            if let first = keep[day.dayKey] {
                first.minutes += day.minutes
                first.courseMinutes.merge(day.courseMinutes, uniquingKeysWith: +)
                first.cardsReviewed += day.cardsReviewed
                first.lessonsCompleted += day.lessonsCompleted
                first.sessionsCompleted += day.sessionsCompleted
                context.delete(day)
            } else {
                keep[day.dayKey] = day
            }
        }
        save()
    }

    /// Each device imports the sample course on first launch, so after sync there can be two. Keeps the oldest
    /// (the one with the learner's progress, normally); ties go to the lowest id so every device agrees.
    public func mergeDuplicateSampleCourses() {
        let key = Self.sampleOriginKey
        let descriptor = FetchDescriptor<Course>(predicate: #Predicate { $0.originKey == key })
        guard let all = try? context.fetch(descriptor), all.count > 1 else { return }
        let ordered = all.sorted { ($0.createdAt, $0.id.uuidString) < ($1.createdAt, $1.id.uuidString) }
        for duplicate in ordered.dropFirst() { context.delete(duplicate) }
        save()
    }

    /// Collapses what sync can duplicate: the profile, study days and the sample course. Runs on launch, on each
    /// return to the foreground and after changes arrive from iCloud.
    public func mergeSyncDuplicates() {
        _ = profile()
        mergeDuplicateStudyDays()
        mergeDuplicateSampleCourses()
    }

    // MARK: Saving

    public func save() {
        do {
            if context.hasChanges { try context.save() }
            // Only write when it changes: the root view reads it, and every write redraws the whole app.
            if lastError != nil { lastError = nil }
        } catch {
            lastError = String(localized: "Your changes couldn't be saved on this device.", bundle: .module)
        }
    }
}
