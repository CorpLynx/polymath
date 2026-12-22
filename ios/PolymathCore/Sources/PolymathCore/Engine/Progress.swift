import Foundation

/// Value snapshot of a course for progress math. Built from SwiftData models, but holds no references to them.
public struct CourseProgressSnapshot: Hashable, Sendable {
    public struct Lesson: Hashable, Sendable {
        public var id: String
        public var title: String
        public var estMinutes: Int
        public var isComplete: Bool

        public init(id: String, title: String = "", estMinutes: Int, isComplete: Bool) {
            self.id = id
            self.title = title
            self.estMinutes = estMinutes
            self.isComplete = isComplete
        }
    }

    public struct Module: Hashable, Sendable {
        public var id: String
        public var state: ModuleState
        public var lessons: [Lesson]
        public var gatePassed: Bool
        public var objectiveIDs: [String]
        /// Objectives whose gate questions were all answered correctly on the latest attempt.
        public var masteredObjectiveIDs: Set<String>

        public init(id: String, state: ModuleState, lessons: [Lesson], gatePassed: Bool = false,
                    objectiveIDs: [String] = [], masteredObjectiveIDs: Set<String> = []) {
            self.id = id
            self.state = state
            self.lessons = lessons
            self.gatePassed = gatePassed
            self.objectiveIDs = objectiveIDs
            self.masteredObjectiveIDs = masteredObjectiveIDs
        }
    }

    public var modules: [Module]

    public init(modules: [Module]) { self.modules = modules }
}

public enum ProgressMath {
    /// Each module's gate counts as this many minutes of progress.
    public static let gateMinutes = 10

    /// (minutes of completed lessons + 10 per passed gate) / (total lesson minutes + 10 per module), 0...1.
    public static func courseProgress(_ course: CourseProgressSnapshot) -> Double {
        var done = 0
        var total = 0
        for module in course.modules {
            total += gateMinutes + module.lessons.reduce(0) { $0 + $1.estMinutes }
            done += (module.gatePassed ? gateMinutes : 0)
                + module.lessons.filter(\.isComplete).reduce(0) { $0 + $1.estMinutes }
        }
        return total == 0 ? 0 : Double(done) / Double(total)
    }

    /// Share of the course's objectives answered correctly on each module's latest gate attempt, 0...1.
    public static func mastery(_ course: CourseProgressSnapshot) -> Double {
        let all = course.modules.flatMap(\.objectiveIDs)
        guard !all.isEmpty else { return 0 }
        let mastered = course.modules.reduce(0) { sum, m in
            sum + m.objectiveIDs.filter(m.masteredObjectiveIDs.contains).count
        }
        return Double(mastered) / Double(all.count)
    }

    /// The first unfinished lesson in the first open, unmastered module; nil when that module only needs its gate.
    public static func nextLesson(_ course: CourseProgressSnapshot) -> CourseProgressSnapshot.Lesson? {
        guard let module = course.modules.first(where: { $0.state.isOpen && $0.state != .mastered }) else {
            return nil
        }
        return module.lessons.first { !$0.isComplete }
    }

    /// Objectives that count as mastered after a gate attempt: every question on them was answered correctly.
    public static func masteredObjectives(answers: [(objectiveID: String, correct: Bool)]) -> Set<String> {
        var byObjective: [String: Bool] = [:]
        for answer in answers {
            byObjective[answer.objectiveID] = (byObjective[answer.objectiveID] ?? true) && answer.correct
        }
        return Set(byObjective.filter(\.value).keys)
    }

    /// Whole percent for display, never rounding up to 100 before the course is actually complete.
    public static func percent(_ fraction: Double) -> Int {
        let clamped = min(max(fraction, 0), 1)
        let rounded = Int((clamped * 100).rounded())
        return clamped < 1 && rounded == 100 ? 99 : rounded
    }
}

/// When a lesson's required activity is done (the spec's completion rule).
public enum LessonCompletion {
    public static let threshold = 0.9

    /// Read lessons complete at 90% scroll and watch lessons at 90% of the video. Practice and project lessons
    /// complete when their quiz is passed, and critique lessons when a critique is submitted (or Mark complete).
    public static func isComplete(kind: LessonKind, scrollFraction: Double, watchedFraction: Double) -> Bool {
        switch kind {
        case .read: scrollFraction >= threshold
        case .watch: watchedFraction >= threshold
        case .practice, .project, .critique: false
        }
    }
}
