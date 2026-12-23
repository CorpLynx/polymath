import Foundation
import PolymathCore
import SwiftData

// On-device schema, version 1. All learner data lives here and (once enabled) syncs through the user's private
// CloudKit database, so every model follows CloudKit's rules: every attribute optional or defaulted, every
// relationship optional with an inverse, no unique constraints, no .deny delete rules. CloudKitRulesTests checks
// this. Once a schema ships, never rename or delete a field: add a SchemaV2 with a migration stage instead.
//
// Enums are stored as raw strings (`statusRaw`) with typed accessors, because SwiftData predicates and CloudKit
// both handle plain strings reliably. Items from a course package keep the backend's stable `packageID`, used
// to merge updates; `id` is the local identity used in deep links and resume points.

public enum SchemaV1: VersionedSchema {
    public static let versionIdentifier = Schema.Version(1, 0, 0)

    public static var models: [any PersistentModel.Type] {
        [Course.self, Module.self, Lesson.self, Source.self, Card.self, ReviewLog.self, Quiz.self,
         QuizAttempt.self, TutorThread.self, TutorMessage.self, CritiqueSubmission.self, StudyDay.self,
         Highlight.self, LearnerProfile.self, FeedbackReport.self]
    }

    @Model public final class Course {
        public var id: UUID = UUID()
        /// Set for courses that must exist only once, such as the bundled sample ("sample:intro-chemistry").
        public var originKey: String?
        public var title: String = ""
        public var subject: String = ""
        public var goal: String = ""
        public var levelRaw: String = Level.beginner.rawValue
        public var statusRaw: String = CourseStatus.draft.rawValue
        public var statusBeforeArchiveRaw: String?
        public var dailyMinutes: Int = 20
        public var estimatedHours: Double = 0
        public var targetDate: Date?
        public var symbolName: String = "book.closed"
        public var accentHue: Double = 0.6
        public var language: String = "en"
        public var createdAt: Date = Date.now
        public var lastOpenedAt: Date?
        public var resumePoint: ResumePoint?
        public var buildJobID: String?
        public var packageVersion: Int = 1
        /// Use `placement` (ModelAccessors) to read and write it.
        public var placementResult: PlacementRecord?
        public var previousCourseID: UUID?
        public var nextCourseID: UUID?
        @Relationship(deleteRule: .cascade, inverse: \Module.course) public var modules: [Module]? = []
        @Relationship(deleteRule: .cascade, inverse: \Source.course) public var sources: [Source]? = []

        public init(title: String = "") { self.title = title }
    }

    @Model public final class Module {
        public var id: UUID = UUID()
        public var packageID: String = ""
        public var order: Int = 0
        public var title: String = ""
        public var summary: String = ""
        public var objectives: [Objective] = []
        public var stateRaw: String = ModuleState.locked.rawValue
        public var contentStatusRaw: String = ContentStatus.ready.rawValue
        public var masteryScore: Double = 0
        /// Objectives answered correctly on the latest gate attempt.
        public var masteredObjectiveIDs: [String] = []
        public var gatePassedAt: Date?
        public var course: Course?
        @Relationship(deleteRule: .cascade, inverse: \Lesson.module) public var lessons: [Lesson]? = []
        @Relationship(deleteRule: .cascade, inverse: \Quiz.module) public var gateQuiz: Quiz?

        public init() {}
    }

    @Model public final class Lesson {
        public var id: UUID = UUID()
        public var packageID: String = ""
        public var order: Int = 0
        public var title: String = ""
        public var kindRaw: String = LessonKind.read.rawValue
        public var estMinutes: Int = 15
        public var objectiveIDs: [String] = []
        public var bodyMarkdown: String?
        public var isAIWritten: Bool = true
        public var sourceRefs: [SourceRef] = []
        public var rubric: [RubricCriterion]?
        /// 0...1, the furthest the learner has got.
        public var progress: Double = 0
        /// Where they are now in the lesson text, as a scroll fraction.
        public var position: Double = 0
        /// Furthest point reached in the lesson's video, as a fraction of its range (watch lessons).
        public var watchedFraction: Double = 0
        public var completedAt: Date?
        public var lastOpenedAt: Date?
        /// Removed by a revision: hidden, with its history kept.
        public var isArchived: Bool = false
        /// Inline "Check yourself" results, kept for adaptation and the tutor's "recent misses".
        public var checkResults: [CheckRecord] = []
        public var module: Module?
        @Relationship(deleteRule: .cascade, inverse: \Card.lesson) public var cards: [Card]? = []
        @Relationship(deleteRule: .cascade, inverse: \Quiz.lesson) public var quiz: Quiz?
        @Relationship(deleteRule: .cascade, inverse: \TutorThread.lesson) public var tutorThread: TutorThread?
        @Relationship(deleteRule: .cascade, inverse: \CritiqueSubmission.lesson)
        public var critiques: [CritiqueSubmission]? = []

        public init() {}
    }

    @Model public final class Source {
        public var id: UUID = UUID()
        public var packageID: String = ""
        public var kindRaw: String = SourceKind.article.rawValue
        public var title: String = ""
        public var authors: [String] = []
        public var url: String?
        public var providerRaw: String = SourceProvider.web.rawValue
        public var accessRaw: String = SourceAccess.freeFullText.rawValue
        public var license: String?
        public var sections: [String] = []
        public var sectionURLs: [String: String] = [:]
        public var aiSummary: String = ""
        public var isCore: Bool = false
        /// Security-scoped bookmark for a file the user imported.
        public var fileBookmark: Data?
        public var course: Course?

        public init() {}
    }

    @Model public final class Card {
        public var id: UUID = UUID()
        public var packageID: String?
        public var front: String = ""
        public var back: String = ""
        public var typeRaw: String = CardType.basic.rawValue
        public var tags: [String] = []
        public var imageURL: String?
        public var isSuspended: Bool = false
        public var createdAt: Date = Date.now
        // FSRS scheduling state (see CardState in PolymathCore). Stability and difficulty are nil until the
        // first review.
        public var stateRaw: String = CardPhase.new.rawValue
        public var step: Int?
        public var stability: Double?
        public var difficulty: Double?
        public var due: Date?
        public var lastReview: Date?
        public var reps: Int = 0
        public var lapses: Int = 0
        public var lesson: Lesson?
        @Relationship(deleteRule: .cascade, inverse: \ReviewLog.card) public var reviewLogs: [ReviewLog]? = []

        public init() {}
    }

    @Model public final class ReviewLog {
        public var id: UUID = UUID()
        /// 1 again, 2 hard, 3 good, 4 easy.
        public var rating: Int = 3
        public var reviewedAt: Date = Date.now
        public var elapsedDays: Double = 0
        public var scheduledDays: Double = 0
        public var durationMs: Int = 0
        /// The card's phase before this review (new reviews count against the daily new-card cap).
        public var phaseBeforeRaw: String = CardPhase.review.rawValue
        /// Study day of the review ("yyyy-MM-dd"), for daily counts and stats.
        public var dayKey: String = ""
        public var card: Card?

        public init() {}
    }

    @Model public final class Quiz {
        public var id: UUID = UUID()
        public var packageID: String = ""
        public var kindRaw: String = QuizKind.lesson.rawValue
        public var passThreshold: Double = 0.8
        public var questionCount: Int?
        public var questions: [QuizQuestion] = []
        /// Set for lesson quizzes.
        public var lesson: Lesson?
        /// Set for gate quizzes.
        public var module: Module?
        @Relationship(deleteRule: .cascade, inverse: \QuizAttempt.quiz) public var attempts: [QuizAttempt]? = []

        public init() {}
    }

    @Model public final class QuizAttempt {
        public var id: UUID = UUID()
        public var score: Double = 0
        public var answers: [AnswerRecord] = []
        public var takenAt: Date = Date.now
        public var passed: Bool = false
        /// Objectives with a wrong answer, shown after a failed gate.
        public var missedObjectiveIDs: [String] = []
        public var quiz: Quiz?

        public init() {}
    }

    @Model public final class TutorThread {
        public var id: UUID = UUID()
        public var createdAt: Date = Date.now
        public var lesson: Lesson?
        @Relationship(deleteRule: .cascade, inverse: \TutorMessage.thread) public var messages: [TutorMessage]? = []

        public init() {}
    }

    @Model public final class TutorMessage {
        public var id: UUID = UUID()
        public var roleRaw: String = TutorRole.user.rawValue
        public var text: String = ""
        public var createdAt: Date = Date.now
        public var thread: TutorThread?

        public init() {}
    }

    @Model public final class CritiqueSubmission {
        public var id: UUID = UUID()
        @Attribute(.externalStorage) public var image: Data?
        /// Poetry or prose submissions.
        public var text: String?
        public var feedbackMarkdown: String = ""
        public var rubricScores: [String: Double] = [:]
        public var createdAt: Date = Date.now
        public var lesson: Lesson?

        public init() {}
    }

    /// One study day (see StudyCalendar). Duplicates from sync are merged by `dayKey`.
    @Model public final class StudyDay {
        /// Breaks ties when duplicates are merged, so every device keeps the same row.
        public var id: UUID = UUID()
        /// "yyyy-MM-dd" of the day the study day began.
        public var dayKey: String = ""
        public var date: Date = Date.now
        public var minutes: Double = 0
        /// Active minutes per course (Course.id as a string), for the stats.
        public var courseMinutes: [String: Double] = [:]
        public var cardsReviewed: Int = 0
        public var lessonsCompleted: Int = 0
        /// A full planned session was finished (the daily reminder skips days with one).
        public var sessionsCompleted: Int = 0

        public init(dayKey: String = "", date: Date = .now) {
            self.dayKey = dayKey
            self.date = date
        }
    }

    @Model public final class Highlight {
        public var id: UUID = UUID()
        public var lessonID: UUID?
        public var sourceID: UUID?
        public var anchor: TextAnchor?
        public var colorRaw: String = HighlightColor.yellow.rawValue
        public var note: String?
        public var createdAt: Date = Date.now

        public init() {}
    }

    /// The learner's settings. One row; duplicates after sync are collapsed by Store.
    @Model public final class LearnerProfile {
        public var id: UUID = UUID()
        public var createdAt: Date = Date.now
        public var dailyGoalMinutes: Int = 20
        public var dayStartHour: Int = StudyCalendar.defaultDayStartHour
        public var preferredFormats: [String] = []
        /// Minutes after midnight for the daily reminder; nil means no reminder.
        public var reminderMinuteOfDay: Int?
        public var dailyReminderEnabled: Bool = true
        public var streakReminderEnabled: Bool = true
        public var buildNotificationsEnabled: Bool = true
        public var providerPreference: String?
        public var newCardsPerDay: Int = 15
        public var sessionCapMinutes: Int = 25
        public var onboardingCompletedAt: Date?
        /// The learner accepted a catch-up plan after a break; ends when the backlog is under control.
        public var catchUpStartedAt: Date?

        public init() {}
    }

    @Model public final class FeedbackReport {
        public var id: UUID = UUID()
        public var itemID: String = ""
        public var itemKind: String = ""
        public var reasonRaw: String = FeedbackReason.unclear.rawValue
        public var text: String?
        public var promptVersion: String?
        public var createdAt: Date = Date.now
        public var sentAt: Date?

        public init() {}
    }
}

public typealias Course = SchemaV1.Course
public typealias Module = SchemaV1.Module
public typealias Lesson = SchemaV1.Lesson
public typealias Source = SchemaV1.Source
public typealias Card = SchemaV1.Card
public typealias ReviewLog = SchemaV1.ReviewLog
public typealias Quiz = SchemaV1.Quiz
public typealias QuizAttempt = SchemaV1.QuizAttempt
public typealias TutorThread = SchemaV1.TutorThread
public typealias TutorMessage = SchemaV1.TutorMessage
public typealias CritiqueSubmission = SchemaV1.CritiqueSubmission
public typealias StudyDay = SchemaV1.StudyDay
public typealias Highlight = SchemaV1.Highlight
public typealias LearnerProfile = SchemaV1.LearnerProfile
public typealias FeedbackReport = SchemaV1.FeedbackReport

public enum PolymathMigrationPlan: SchemaMigrationPlan {
    public static var schemas: [any VersionedSchema.Type] { [SchemaV1.self] }
    public static var stages: [MigrationStage] { [] }
}
