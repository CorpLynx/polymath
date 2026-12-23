import Foundation
import PolymathCore

// Typed views over the raw-string fields, sorted relationship accessors, and value snapshots for pure logic.

extension Course {
    public var level: Level {
        get { Level(rawValue: levelRaw) ?? .beginner }
        set { levelRaw = newValue.rawValue }
    }

    public var lifecycle: CourseLifecycle {
        get {
            CourseLifecycle(status: CourseStatus(rawValue: statusRaw) ?? .active,
                            statusBeforeArchive: statusBeforeArchiveRaw.flatMap(CourseStatus.init(rawValue:)))
        }
        set {
            statusRaw = newValue.status.rawValue
            statusBeforeArchiveRaw = newValue.statusBeforeArchive?.rawValue
        }
    }

    public var status: CourseStatus { lifecycle.status }

    /// The placement check's result, from the brief or the package.
    public var placement: PlacementResult? {
        get { placementResult.map { PlacementResult(score: $0.score, knownObjectiveIDs: $0.knownObjectiveIDs) } }
        set { placementResult = newValue.map(PlacementRecord.init) }
    }

    public var orderedModules: [Module] { (modules ?? []).sorted { $0.order < $1.order } }
    public var orderedSources: [Source] { (sources ?? []).sorted { ($0.isCore ? 0 : 1, $0.title) < ($1.isCore ? 0 : 1, $1.title) } }
    public var allLessons: [Lesson] { orderedModules.flatMap(\.orderedLessons) }
    public var allCards: [Card] { allLessons.flatMap { $0.cards ?? [] } }

    public func source(packageID: String) -> Source? { sources?.first { $0.packageID == packageID } }
    public func lesson(id: UUID) -> Lesson? { allLessons.first { $0.id == id } }

    public var progressSnapshot: CourseProgressSnapshot {
        CourseProgressSnapshot(modules: orderedModules.map(\.progressSnapshot))
    }

    public var progress: Double { ProgressMath.courseProgress(progressSnapshot) }
    public var mastery: Double { ProgressMath.mastery(progressSnapshot) }

    /// The lesson Continue and Next point at.
    public var nextLesson: Lesson? {
        guard let next = ProgressMath.nextLesson(progressSnapshot) else { return nil }
        return allLessons.first { $0.packageID == next.id }
    }

    /// Where Resume goes: the saved resume point if its lesson still exists, else the next lesson from the start.
    public var resumeTarget: (lesson: Lesson, position: Double)? {
        if let point = resumePoint, let lesson = lesson(id: point.lessonID), !lesson.isArchived,
           lesson.completedAt == nil {
            return (lesson, point.position)
        }
        return nextLesson.map { ($0, $0.position) }
    }
}

extension Module {
    public var state: ModuleState {
        get { ModuleState(rawValue: stateRaw) ?? .locked }
        set { stateRaw = newValue.rawValue }
    }

    public var contentStatus: ContentStatus {
        get { ContentStatus(rawValue: contentStatusRaw) ?? .pending }
        set { contentStatusRaw = newValue.rawValue }
    }

    public var orderedLessons: [Lesson] {
        (lessons ?? []).filter { !$0.isArchived }.sorted { $0.order < $1.order }
    }

    public var totalMinutes: Int { orderedLessons.reduce(0) { $0 + $1.estMinutes } }

    public var progressSnapshot: CourseProgressSnapshot.Module {
        CourseProgressSnapshot.Module(
            id: packageID, state: state,
            lessons: orderedLessons.map {
                .init(id: $0.packageID, title: $0.title, estMinutes: $0.estMinutes, isComplete: $0.isComplete)
            },
            gatePassed: gatePassedAt != nil,
            objectiveIDs: objectives.map(\.id),
            masteredObjectiveIDs: Set(masteredObjectiveIDs)
        )
    }
}

extension Lesson {
    public var kind: LessonKind {
        get { LessonKind(rawValue: kindRaw) ?? .read }
        set { kindRaw = newValue.rawValue }
    }

    public var isComplete: Bool { completedAt != nil }
    public var course: Course? { module?.course }
    public var hasContent: Bool { bodyMarkdown != nil }

    /// The lesson after this one in the course, skipping archived lessons.
    public var nextInCourse: Lesson? {
        guard let lessons = course?.allLessons, let index = lessons.firstIndex(where: { $0.id == id }),
              index + 1 < lessons.count
        else { return nil }
        return lessons[index + 1]
    }
}

extension Source {
    public var kind: SourceKind { SourceKind(rawValue: kindRaw) ?? .article }
    public var provider: SourceProvider { SourceProvider(rawValue: providerRaw) ?? .web }
    public var access: SourceAccess { SourceAccess(rawValue: accessRaw) ?? .freeFullText }

    /// The most specific link for a locator: its section URL, else the source's own URL.
    public func url(for locator: String?) -> URL? {
        if let locator, let section = sectionURLs[locator], let url = URL(string: section) { return url }
        return url.flatMap(URL.init(string:))
    }
}

extension Card {
    public var type: CardType { CardType(rawValue: typeRaw) ?? .basic }
    public var phase: CardPhase { CardPhase(rawValue: stateRaw) ?? .new }
    public func isDue(at date: Date) -> Bool { !isSuspended && phase != .new && (due ?? .distantFuture) <= date }

    /// The scheduling fields as a value, for the scheduler and planner.
    public var schedulingState: CardState {
        get {
            CardState(phase: phase, step: step, stability: stability, difficulty: difficulty, due: due,
                      lastReview: lastReview, reps: reps, lapses: lapses)
        }
        set {
            stateRaw = newValue.phase.rawValue
            step = newValue.step
            stability = newValue.stability
            difficulty = newValue.difficulty
            due = newValue.due
            lastReview = newValue.lastReview
            reps = newValue.reps
            lapses = newValue.lapses
        }
    }
}

extension Quiz {
    public var kind: QuizKind { QuizKind(rawValue: kindRaw) ?? .lesson }
}
