import Foundation

/// Everything the planner needs, as values. Built by Store from SwiftData; the planner never sees a ModelContext.
public struct StudySnapshot: Sendable, Hashable {
    public struct CardItem: Sendable, Hashable {
        public var id: UUID
        public var courseID: UUID
        public var state: CardState
        public var isSuspended: Bool
        /// The card's lesson is complete, so a new card may be introduced.
        public var lessonComplete: Bool
        /// Position in the course, so new cards are introduced in lesson order.
        public var order: Int

        public init(id: UUID, courseID: UUID, state: CardState, isSuspended: Bool = false, lessonComplete: Bool = true,
                    order: Int = 0) {
            self.id = id
            self.courseID = courseID
            self.state = state
            self.isSuspended = isSuspended
            self.lessonComplete = lessonComplete
            self.order = order
        }
    }

    public struct LessonItem: Sendable, Hashable {
        public var id: UUID
        public var title: String
        public var estMinutes: Int
        public var isComplete: Bool
        public var hasContent: Bool
        public var quizID: UUID?
        public var quizQuestionCount: Int
        /// The lesson quiz has been taken at least once (lesson quizzes don't gate, so once is enough).
        public var quizTaken: Bool

        public init(id: UUID, title: String = "", estMinutes: Int, isComplete: Bool = false, hasContent: Bool = true,
                    quizID: UUID? = nil, quizQuestionCount: Int = 0, quizTaken: Bool = false) {
            self.id = id
            self.title = title
            self.estMinutes = estMinutes
            self.isComplete = isComplete
            self.hasContent = hasContent
            self.quizID = quizID
            self.quizQuestionCount = quizQuestionCount
            self.quizTaken = quizTaken
        }
    }

    public struct ModuleItem: Sendable, Hashable {
        public var id: UUID
        public var state: ModuleState
        public var lessons: [LessonItem]
        public var gateQuizID: UUID?
        public var gateQuestionCount: Int
        public var gatePassed: Bool
        /// After a failed gate, the retake opens at this time (24 hours later).
        public var gateRetakeAvailableAt: Date?

        public init(id: UUID, state: ModuleState, lessons: [LessonItem], gateQuizID: UUID? = nil,
                    gateQuestionCount: Int = 10, gatePassed: Bool = false, gateRetakeAvailableAt: Date? = nil) {
            self.id = id
            self.state = state
            self.lessons = lessons
            self.gateQuizID = gateQuizID
            self.gateQuestionCount = gateQuestionCount
            self.gatePassed = gatePassed
            self.gateRetakeAvailableAt = gateRetakeAvailableAt
        }
    }

    public struct CourseItem: Sendable, Hashable {
        public var id: UUID
        public var title: String
        public var dailyMinutes: Int
        public var lastStudied: Date?
        public var targetDate: Date?
        public var modules: [ModuleItem]
        public var minutesStudiedToday: Double
        public var newCardsIntroducedToday: Int

        public init(id: UUID, title: String = "", dailyMinutes: Int = 20, lastStudied: Date? = nil,
                    targetDate: Date? = nil, modules: [ModuleItem], minutesStudiedToday: Double = 0,
                    newCardsIntroducedToday: Int = 0) {
            self.id = id
            self.title = title
            self.dailyMinutes = dailyMinutes
            self.lastStudied = lastStudied
            self.targetDate = targetDate
            self.modules = modules
            self.minutesStudiedToday = minutesStudiedToday
            self.newCardsIntroducedToday = newCardsIntroducedToday
        }

        /// Minutes of lessons and gates left in the course.
        public var remainingMinutes: Int {
            modules.reduce(0) { sum, m in
                sum + m.lessons.filter { !$0.isComplete }.reduce(0) { $0 + $1.estMinutes }
                    + (m.gatePassed ? 0 : ProgressMath.gateMinutes)
            }
        }
    }

    /// Active courses only.
    public var courses: [CourseItem]
    public var cards: [CardItem]
    public var dailyGoalMinutes: Int
    /// New cards per course per study day.
    public var newCardsPerDay: Int
    /// Average reviews per study day recently; sets the catch-up threshold.
    public var usualDailyReviews: Double
    /// Reviews already done today (counts against the catch-up quota).
    public var reviewsToday: Int
    /// The learner accepted a catch-up plan.
    public var catchUpActive: Bool
    public var calendar: StudyCalendar

    public init(courses: [CourseItem], cards: [CardItem], dailyGoalMinutes: Int = 20, newCardsPerDay: Int = 15,
                usualDailyReviews: Double = 0, reviewsToday: Int = 0, catchUpActive: Bool = false,
                calendar: StudyCalendar = StudyCalendar()) {
        self.courses = courses
        self.cards = cards
        self.dailyGoalMinutes = dailyGoalMinutes
        self.newCardsPerDay = newCardsPerDay
        self.usualDailyReviews = usualDailyReviews
        self.reviewsToday = reviewsToday
        self.catchUpActive = catchUpActive
        self.calendar = calendar
    }
}

public enum SessionItem: Hashable, Sendable {
    case review(cardID: UUID, courseID: UUID)
    case newCard(cardID: UUID, courseID: UUID)
    case lesson(lessonID: UUID, courseID: UUID)
    case lessonQuiz(quizID: UUID, lessonID: UUID, courseID: UUID)
    case gateQuiz(quizID: UUID, moduleID: UUID, courseID: UUID)

    public var courseID: UUID {
        switch self {
        case .review(_, let c), .newCard(_, let c), .lesson(_, let c), .lessonQuiz(_, _, let c), .gateQuiz(_, _, let c): c
        }
    }
}

/// Time estimates the planner budgets with.
public enum SessionTimes {
    public static let review: TimeInterval = 8
    public static let newCard: TimeInterval = 20
    public static let lessonQuizQuestion: TimeInterval = 30
    public static let gateQuestion: TimeInterval = 45
    /// Due reviews take at most this share of the session (all of it in a catch-up plan).
    public static let reviewShare = 0.6
    /// A lesson goes in when at least this share of it fits; the rest can be finished next time.
    public static let lessonFitShare = 0.75
    /// Room kept for new cards and lesson quizzes from finished lessons, at most this share of the session.
    public static let reserveShare = 0.3
}

/// Decides what one session contains. Deterministic and pure: the same snapshot and time give the same plan.
public struct SessionPlanner: Sendable {
    public init() {}

    public func plan(budgetMinutes: Int, now: Date, snapshot: StudySnapshot) -> [SessionItem] {
        let budget = TimeInterval(max(budgetMinutes, 0)) * 60
        var remaining = budget
        var items: [SessionItem] = []
        let catchUp = snapshot.catchUpActive

        // 1. Due reviews, interleaved across courses, up to 60% of the budget (all of it while catching up,
        //    up to the day's catch-up quota). Never reviews ahead of their due date.
        let due = dueReviews(snapshot, now: now, catchUp: catchUp)
        var reviewBudget = catchUp ? budget : budget * SessionTimes.reviewShare
        if catchUp, let plan = CatchUpPlan.make(dueCount: due.count, usualDailyReviews: snapshot.usualDailyReviews) {
            let quotaLeft = max(0, plan.reviewsPerDay - snapshot.reviewsToday)
            reviewBudget = min(reviewBudget, TimeInterval(quotaLeft) * SessionTimes.review)
        }
        for card in due where reviewBudget >= SessionTimes.review {
            items.append(.review(cardID: card.id, courseID: card.courseID))
            reviewBudget -= SessionTimes.review
            remaining -= SessionTimes.review
        }

        // A catch-up plan holds new lessons and new cards until the backlog is under control.
        if !catchUp {
            // Keep room for new cards and lesson quizzes from finished lessons (at most 30% of the session), so a
            // long lesson can't push them out day after day and stop reviews from ever starting.
            let pendingNew = TimeInterval(newCards(snapshot).count) * SessionTimes.newCard
            let pendingQuizzes = lessonQuizzes(snapshot).reduce(0) { $0 + $1.time }
            let reserve = min(pendingNew + pendingQuizzes, budget * SessionTimes.reserveShare)

            // 2. One lesson: courses behind their target date first, then courses under their share of today's
            //    goal, then the course studied longest ago.
            for course in lessonOrder(snapshot, now: now) {
                guard let lesson = nextLesson(in: course) else { continue }
                let minutes = TimeInterval(lesson.estMinutes) * 60
                if remaining - reserve >= minutes * SessionTimes.lessonFitShare {
                    items.append(.lesson(lessonID: lesson.id, courseID: course.id))
                    remaining = max(remaining - minutes, reserve)
                }
                break
            }

            // 3. New cards from completed lessons, within each course's daily cap, interleaved.
            for card in newCards(snapshot) where remaining >= SessionTimes.newCard {
                items.append(.newCard(cardID: card.id, courseID: card.courseID))
                remaining -= SessionTimes.newCard
            }
        }

        // 4. Lesson quizzes for completed lessons not yet quizzed, then gates whose module is finished.
        for pending in lessonQuizzes(snapshot) where remaining >= pending.time {
            items.append(pending.item)
            remaining -= pending.time
        }
        for course in snapshot.courses {
            for module in course.modules where Self.gateIsOpen(module, now: now) {
                let time = TimeInterval(module.gateQuestionCount) * SessionTimes.gateQuestion
                if let quiz = module.gateQuizID, remaining >= time {
                    items.append(.gateQuiz(quizID: quiz, moduleID: module.id, courseID: course.id))
                    remaining -= time
                }
            }
        }
        // 5. Time left over isn't filled with reviews ahead of schedule: the session just ends early.
        return items
    }

    /// Seconds the planner expects a plan to take.
    public static func estimatedSeconds(_ items: [SessionItem], snapshot: StudySnapshot) -> TimeInterval {
        let lessons = Dictionary(snapshot.courses.flatMap(\.modules).flatMap(\.lessons).map { ($0.id, $0) },
                                 uniquingKeysWith: { a, _ in a })
        let modules = Dictionary(snapshot.courses.flatMap(\.modules).map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        return items.reduce(0) { sum, item in
            switch item {
            case .review: sum + SessionTimes.review
            case .newCard: sum + SessionTimes.newCard
            case .lesson(let id, _): sum + TimeInterval(lessons[id]?.estMinutes ?? 0) * 60
            case .lessonQuiz(_, let id, _):
                sum + TimeInterval(lessons[id]?.quizQuestionCount ?? 0) * SessionTimes.lessonQuizQuestion
            case .gateQuiz(_, let id, _):
                sum + TimeInterval(modules[id]?.gateQuestionCount ?? 0) * SessionTimes.gateQuestion
            }
        }
    }

    /// A module's gate can be taken: every lesson done, not yet passed, and any retake wait is over.
    public static func gateIsOpen(_ module: StudySnapshot.ModuleItem, now: Date) -> Bool {
        module.state.isOpen && !module.gatePassed && module.gateQuizID != nil && !module.lessons.isEmpty
            && module.lessons.allSatisfy(\.isComplete)
            && (module.gateRetakeAvailableAt.map { now >= $0 } ?? true)
    }

    // MARK: Pieces

    func dueReviews(_ s: StudySnapshot, now: Date, catchUp: Bool) -> [StudySnapshot.CardItem] {
        let due = s.cards.filter { !$0.isSuspended && $0.state.phase != .new && ($0.state.due ?? .distantFuture) <= now }
        if catchUp {
            // Most overdue first, then the least stable.
            return due.sorted {
                let (a, b) = ($0.state.due ?? now, $1.state.due ?? now)
                if a != b { return a < b }
                if ($0.state.stability ?? 0) != ($1.state.stability ?? 0) { return ($0.state.stability ?? 0) < ($1.state.stability ?? 0) }
                return $0.id.uuidString < $1.id.uuidString
            }
        }
        return interleave(due, by: \.courseID, courseOrder: s.courses.map(\.id)) { a, b in
            let (da, db) = (a.state.due ?? now, b.state.due ?? now)
            return da != db ? da < db : a.id.uuidString < b.id.uuidString
        }
    }

    func lessonQuizzes(_ s: StudySnapshot) -> [(item: SessionItem, time: TimeInterval)] {
        s.courses.flatMap { course in
            course.modules.filter(\.state.isOpen).flatMap { module in
                module.lessons.compactMap { lesson -> (SessionItem, TimeInterval)? in
                    guard lesson.isComplete, !lesson.quizTaken, let quiz = lesson.quizID else { return nil }
                    return (.lessonQuiz(quizID: quiz, lessonID: lesson.id, courseID: course.id),
                            TimeInterval(lesson.quizQuestionCount) * SessionTimes.lessonQuizQuestion)
                }
            }
        }
    }

    func newCards(_ s: StudySnapshot) -> [StudySnapshot.CardItem] {
        var perCourse: [UUID: [StudySnapshot.CardItem]] = [:]
        for course in s.courses {
            let cap = max(0, s.newCardsPerDay - course.newCardsIntroducedToday)
            perCourse[course.id] = Array(s.cards
                .filter { $0.courseID == course.id && $0.state.phase == .new && !$0.isSuspended && $0.lessonComplete }
                .sorted { $0.order != $1.order ? $0.order < $1.order : $0.id.uuidString < $1.id.uuidString }
                .prefix(cap))
        }
        return roundRobin(s.courses.map { perCourse[$0.id] ?? [] })
    }

    func lessonOrder(_ s: StudySnapshot, now: Date) -> [StudySnapshot.CourseItem] {
        let shares = BudgetSplit.shares(goalMinutes: s.dailyGoalMinutes, courses: s.courses)
        return s.courses.sorted { a, b in
            let behindA = Pacing.isBehind(a, now: now, calendar: s.calendar)
            let behindB = Pacing.isBehind(b, now: now, calendar: s.calendar)
            if behindA != behindB { return behindA }
            let underA = a.minutesStudiedToday < (shares[a.id] ?? 0)
            let underB = b.minutesStudiedToday < (shares[b.id] ?? 0)
            if underA != underB { return underA }
            let (la, lb) = (a.lastStudied ?? .distantPast, b.lastStudied ?? .distantPast)
            return la != lb ? la < lb : a.id.uuidString < b.id.uuidString
        }
    }

    func nextLesson(in course: StudySnapshot.CourseItem) -> StudySnapshot.LessonItem? {
        guard let module = course.modules.first(where: { $0.state.isOpen && $0.state != .mastered }) else { return nil }
        return module.lessons.first { !$0.isComplete && $0.hasContent }
    }

    private func interleave<T>(_ items: [T], by key: KeyPath<T, UUID>, courseOrder: [UUID],
                               _ less: (T, T) -> Bool) -> [T] {
        let groups = Dictionary(grouping: items, by: { $0[keyPath: key] })
        let order = courseOrder + groups.keys.filter { !courseOrder.contains($0) }.sorted { $0.uuidString < $1.uuidString }
        return roundRobin(order.map { (groups[$0] ?? []).sorted(by: less) })
    }

    private func roundRobin<T>(_ lists: [[T]]) -> [T] {
        var out: [T] = []
        var index = 0
        while true {
            var added = false
            for list in lists where index < list.count {
                out.append(list[index])
                added = true
            }
            if !added { return out }
            index += 1
        }
    }
}

/// Several active courses share one daily goal, split in proportion to each course's minutes per day.
public enum BudgetSplit {
    public static func shares(goalMinutes: Int, courses: [StudySnapshot.CourseItem]) -> [UUID: Double] {
        let total = courses.reduce(0) { $0 + max($1.dailyMinutes, 0) }
        guard total > 0 else { return [:] }
        return Dictionary(uniqueKeysWithValues: courses.map {
            ($0.id, Double(goalMinutes) * Double(max($0.dailyMinutes, 0)) / Double(total))
        })
    }

    /// With more than three active courses, the app suggests pausing one.
    public static let suggestPausingAbove = 3
}

public enum Pacing {
    /// The course won't finish by its target date at its daily minutes.
    public static func isBehind(_ course: StudySnapshot.CourseItem, now: Date, calendar: StudyCalendar) -> Bool {
        guard let target = course.targetDate, course.dailyMinutes > 0 else { return false }
        let daysLeft = max(0, calendar.studyDays(from: now, to: target))
        let daysNeeded = Int((Double(course.remainingMinutes) / Double(course.dailyMinutes)).rounded(.up))
        return daysNeeded > daysLeft
    }
}

/// After a break, a backlog over three times the usual daily load is spread over several days.
public struct CatchUpPlan: Hashable, Sendable {
    public var backlog: Int
    public var reviewsPerDay: Int
    public var days: Int

    /// Usual load never counts as less than this, so a new learner's first big day doesn't look like a backlog.
    public static let minimumUsualLoad = 20.0

    public static func make(dueCount: Int, usualDailyReviews: Double) -> CatchUpPlan? {
        let usual = max(usualDailyReviews, minimumUsualLoad)
        guard Double(dueCount) > 3 * usual else { return nil }
        let perDay = Int((2 * usual).rounded(.up))
        return CatchUpPlan(backlog: dueCount, reviewsPerDay: perDay,
                           days: max(2, Int((Double(dueCount) / Double(perDay)).rounded(.up))))
    }

    /// The plan ends once what's due is back to about a normal day's load.
    public static func isUnderControl(dueCount: Int, usualDailyReviews: Double) -> Bool {
        Double(dueCount) <= 1.5 * max(usualDailyReviews, minimumUsualLoad)
    }
}
