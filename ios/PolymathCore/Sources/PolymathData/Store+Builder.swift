import Foundation
import PolymathCore
import SwiftData

/// The course builder's writes. A build in flight is a draft Course (status `.draft`) holding the job ID, so it
/// shows under Drafts and survives relaunches until it's accepted or discarded.
extension Store {
    /// The draft for a build that just started.
    @discardableResult
    public func createDraft(for brief: Brief, jobID: JobID, at date: Date = .now) -> Course {
        let course = Course(title: brief.topic.trimmingCharacters(in: .whitespacesAndNewlines))
        course.subject = brief.topic
        course.goal = brief.goal
        course.level = brief.level
        course.dailyMinutes = brief.dailyMinutes
        course.targetDate = brief.targetDate?.date()
        course.language = brief.language
        course.placement = brief.placement
        course.symbolName = "sparkles"
        course.lifecycle = CourseLifecycle(status: .draft)
        course.buildJobID = jobID
        course.createdAt = date
        context.insert(course)
        save()
        return course
    }

    /// Drafts with a build, oldest first.
    public func drafts() -> [Course] {
        let draft = CourseStatus.draft.rawValue
        let d = FetchDescriptor<Course>(predicate: #Predicate { $0.statusRaw == draft && $0.buildJobID != nil },
                                        sortBy: [SortDescriptor(\.createdAt)])
        return (try? context.fetch(d)) ?? []
    }

    /// The course (draft or accepted) a build belongs to.
    public func course(buildJobID: JobID) -> Course? {
        var d = FetchDescriptor<Course>(predicate: #Predicate { $0.buildJobID == buildJobID },
                                        sortBy: [SortDescriptor(\.createdAt, order: .reverse)])
        d.fetchLimit = 1
        return try? context.fetch(d).first
    }

    /// A retried build continues under a new job ID.
    public func updateBuildJob(_ draft: Course, to jobID: JobID) {
        draft.buildJobID = jobID
        save()
    }

    /// Accept: imports the draft's package as an active course and removes the draft.
    @discardableResult
    public func accept(_ draft: Course, package: CoursePackage) throws -> Course {
        let course = try LivePackageImporter(status: .active).importPackage(package, into: context)
        course.buildJobID = draft.buildJobID
        course.targetDate = draft.targetDate
        if course.placement == nil { course.placement = draft.placement }
        context.delete(draft)
        save()
        return course
    }
}
