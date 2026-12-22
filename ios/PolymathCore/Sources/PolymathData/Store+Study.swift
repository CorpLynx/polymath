import Foundation
import PolymathCore
import SwiftData

/// The study engine's writes: reviews, quizzes and gates, study time, streaks, cards and highlights.
extension Store {
    // MARK: Lookups

    public func card(id: UUID) -> Card? {
        var d = FetchDescriptor<Card>(predicate: #Predicate { $0.id == id })
        d.fetchLimit = 1
        return try? context.fetch(d).first
    }

    public func quiz(id: UUID) -> Quiz? {
        var d = FetchDescriptor<Quiz>(predicate: #Predicate { $0.id == id })
        d.fetchLimit = 1
        return try? context.fetch(d).first
    }

    /// Every lesson and gate quiz in active and completed courses, in course order.
    public func allQuizzes() -> [Quiz] {
        let courses = (try? context.fetch(FetchDescriptor<Course>(sortBy: [SortDescriptor(\.createdAt)]))) ?? []
        return courses.filter { $0.status == .active || $0.status == .completed }.flatMap { course in
            course.orderedModules.flatMap { m in m.orderedLessons.compactMap(\.quiz) + (m.gateQuiz.map { [$0] } ?? []) }
        }
    }

    public func reviewLogs(since date: Date) -> [ReviewLogDTO] {
        let logs = (try? context.fetch(FetchDescriptor<ReviewLog>(predicate: #Predicate { $0.reviewedAt >= date }))) ?? []
        return logs.map {
            ReviewLogDTO(rating: Rating(rawValue: $0.rating) ?? .good, reviewedAt: $0.reviewedAt,
                         elapsedDays: Int($0.elapsedDays), scheduledDays: $0.scheduledDays,
                         phaseBefore: CardPhase(rawValue: $0.phaseBeforeRaw) ?? .review, durationMs: $0.durationMs)
        }
    }

    public func studyDays(since dayKey: String) -> [StudyDay] {
        (try? context.fetch(FetchDescriptor<StudyDay>(predicate: #Predicate { $0.dayKey >= dayKey },
                                                     sortBy: [SortDescriptor(\.dayKey)]))) ?? []
    }

    // MARK: Snapshot

    public func activeCourses() -> [Course] {
        let active = CourseStatus.active.rawValue
        return (try? context.fetch(FetchDescriptor<Course>(predicate: #Predicate { $0.statusRaw == active },
                                                          sortBy: [SortDescriptor(\.createdAt)]))) ?? []
    }

    /// Value snapshot of every active course for the planner, stats and Today.
    public func studySnapshot(now: Date = .now) -> StudySnapshot {
        let profile = profile()
        let calendar = studyCalendar()
        let today = studyDay(for: now)
        let todayKey = today.dayKey
        let newToday = newCardsIntroduced(dayKey: todayKey)
        let courses = activeCourses()
        var cards: [StudySnapshot.CardItem] = []
        let items = courses.map { course in
            var order = 0
            let modules = course.orderedModules.map { module in
                let lessons = module.orderedLessons.map { lesson in
                    for card in lesson.cards ?? [] {
                        cards.append(.init(id: card.id, courseID: course.id, state: card.schedulingState,
                                           isSuspended: card.isSuspended, lessonComplete: lesson.isComplete, order: order))
                        order += 1
                    }
                    return StudySnapshot.LessonItem(
                        id: lesson.id, title: lesson.title, estMinutes: lesson.estMinutes, isComplete: lesson.isComplete,
                        hasContent: lesson.hasContent && module.state.isOpen, quizID: lesson.quiz?.id,
                        quizQuestionCount: lesson.quiz?.questions.count ?? 0,
                        quizTaken: !(lesson.quiz?.attempts ?? []).isEmpty)
                }
                return StudySnapshot.ModuleItem(
                    id: module.id, state: module.state, lessons: lessons, gateQuizID: module.gateQuiz?.id,
                    gateQuestionCount: module.gateQuiz.map { $0.questionCount ?? $0.questions.count } ?? 0,
                    gatePassed: module.gatePassedAt != nil, gateRetakeAvailableAt: gateRetakeTime(module))
            }
            return StudySnapshot.CourseItem(
                id: course.id, title: course.title, dailyMinutes: course.dailyMinutes, lastStudied: course.lastOpenedAt,
                targetDate: course.targetDate, modules: modules,
                minutesStudiedToday: today.courseMinutes[course.id.uuidString] ?? 0,
                newCardsIntroducedToday: newToday[course.id] ?? 0)
        }
        return StudySnapshot(courses: items, cards: cards, dailyGoalMinutes: profile.dailyGoalMinutes,
                             newCardsPerDay: profile.newCardsPerDay, usualDailyReviews: usualDailyReviews(now: now),
                             reviewsToday: today.cardsReviewed, catchUpActive: profile.catchUpStartedAt != nil,
                             calendar: calendar)
    }

    /// How long today's session should be: what's left of the daily goal, at least 10 minutes, at most the cap.
    public func sessionBudgetMinutes(now: Date = .now) -> Int {
        let p = profile()
        let left = Double(p.dailyGoalMinutes) - studyDay(for: now).minutes
        return Int(min(Double(p.sessionCapMinutes), max(10, left.rounded(.up))))
    }

    public func planSession(now: Date = .now) -> (items: [SessionItem], snapshot: StudySnapshot) {
        let snapshot = studySnapshot(now: now)
        return (SessionPlanner().plan(budgetMinutes: sessionBudgetMinutes(now: now), now: now, snapshot: snapshot), snapshot)
    }

    private func newCardsIntroduced(dayKey: String) -> [UUID: Int] {
        let new = CardPhase.new.rawValue
        let logs = (try? context.fetch(FetchDescriptor<ReviewLog>(
            predicate: #Predicate { $0.dayKey == dayKey && $0.phaseBeforeRaw == new }))) ?? []
        var counts: [UUID: Int] = [:]
        for log in logs {
            if let id = log.card?.lesson?.module?.course?.id { counts[id, default: 0] += 1 }
        }
        return counts
    }

    /// Average reviews per day over the last 14 study days that had reviews.
    public func usualDailyReviews(now: Date = .now) -> Double {
        let calendar = studyCalendar()
        guard let start = DayKey.adding(-14, to: calendar.dayKey(for: now)) else { return 0 }
        let todayKey = calendar.dayKey(for: now)
        let days = (try? context.fetch(FetchDescriptor<StudyDay>(
            predicate: #Predicate { $0.dayKey >= start && $0.dayKey < todayKey && $0.cardsReviewed > 0 }))) ?? []
        guard !days.isEmpty else { return 0 }
        return Double(days.reduce(0) { $0 + $1.cardsReviewed }) / Double(days.count)
    }

    // MARK: Reviews

    public static let scheduler = FSRSScheduler()

    /// Rates a card: updates its FSRS state, writes a ReviewLog and counts it toward today.
    @discardableResult
    public func review(_ card: Card, rating: Rating, durationMs: Int?, at now: Date = .now) -> CardState {
        let (next, log) = Self.scheduler.review(card.schedulingState, rating: rating, at: now)
        card.schedulingState = next
        let entry = ReviewLog()
        entry.rating = rating.rawValue
        entry.reviewedAt = now
        entry.elapsedDays = Double(log.elapsedDays)
        entry.scheduledDays = log.scheduledDays
        entry.durationMs = durationMs ?? 0
        entry.phaseBeforeRaw = log.phaseBefore.rawValue
        entry.dayKey = studyCalendar().dayKey(for: now)
        entry.card = card
        context.insert(entry)
        studyDay(for: now).cardsReviewed += 1
        if let course = card.lesson?.course { course.lastOpenedAt = now }
        endCatchUpIfUnderControl(now: now)
        save()
        return next
    }

    public func previewIntervals(_ card: Card, at now: Date = .now) -> [Rating: TimeInterval] {
        Self.scheduler.preview(card.schedulingState, at: now)
    }

    public func dueCards(courseID: UUID? = nil, now: Date = .now) -> [Card] {
        let courses = courseID.flatMap { course(id: $0) }.map { [$0] } ?? activeCourses()
        return courses.flatMap(\.allCards).filter { $0.isDue(at: now) }.sorted { ($0.due ?? now) < ($1.due ?? now) }
    }

    // MARK: Catch-up

    public func catchUpOffer(now: Date = .now) -> CatchUpPlan? {
        guard profile().catchUpStartedAt == nil else { return nil }
        return CatchUpPlan.make(dueCount: dueCards(now: now).count, usualDailyReviews: usualDailyReviews(now: now))
    }

    public func startCatchUp(at now: Date = .now) {
        profile().catchUpStartedAt = now
        save()
    }

    public func endCatchUpIfUnderControl(now: Date = .now) {
        let p = profile()
        guard p.catchUpStartedAt != nil,
              CatchUpPlan.isUnderControl(dueCount: dueCards(now: now).count, usualDailyReviews: usualDailyReviews(now: now))
        else { return }
        p.catchUpStartedAt = nil
    }

    // MARK: Quizzes and gates

    /// The questions for a new attempt: every lesson-quiz question, or a gate's sample from its pool.
    public func questions(for quiz: Quiz, seed: UInt64 = UInt64.random(in: 0...UInt64.max)) -> [QuizQuestion] {
        quiz.kind == .gate ? GateSampler.sample(quiz.questions, count: quiz.questionCount, seed: seed) : quiz.questions
    }

    public func latestAttempt(_ quiz: Quiz) -> QuizAttempt? {
        (quiz.attempts ?? []).max { $0.takenAt < $1.takenAt }
    }

    /// Saves an attempt and applies its consequences: a passed gate masters the module and opens the next one
    /// (finishing the course after the last); a passed quiz completes a practice or project lesson.
    @discardableResult
    public func recordAttempt(_ quiz: Quiz, answers: [AnswerRecord], at now: Date = .now) -> QuizResult {
        let module = quiz.module ?? quiz.lesson?.module
        let order = module?.objectives.map(\.id) ?? []
        let result = QuizScoring.score(answers, kind: quiz.kind, passThreshold: quiz.passThreshold, objectiveOrder: order)
        let attempt = QuizAttempt()
        attempt.score = result.score
        attempt.answers = answers
        attempt.takenAt = now
        attempt.passed = result.passed
        attempt.missedObjectiveIDs = result.missedObjectiveIDs
        attempt.quiz = quiz
        context.insert(attempt)

        if quiz.kind == .gate, let module {
            module.masteredObjectiveIDs = module.objectives.map(\.id).filter(result.masteredObjectiveIDs.contains)
            module.masteryScore = module.objectives.isEmpty ? 0
                : Double(module.masteredObjectiveIDs.count) / Double(module.objectives.count)
            if result.passed { passGate(module, at: now) }
        } else if quiz.kind == .lesson, result.passed, let lesson = quiz.lesson,
                  [.practice, .project].contains(lesson.kind) {
            markComplete(lesson, at: now)
        }
        save()
        return result
    }

    /// Until a failed gate's 24-hour wait is over, the time it ends.
    public func gateRetakeTime(_ module: Module) -> Date? {
        guard module.gatePassedAt == nil, let quiz = module.gateQuiz, let last = latestAttempt(quiz), !last.passed
        else { return nil }
        return last.takenAt.addingTimeInterval(QuizScoring.retakeWait)
    }

    private func passGate(_ module: Module, at now: Date) {
        if module.state == .available { module.state = (try? module.state.transition(to: .inProgress)) ?? module.state }
        module.state = (try? module.state.transition(to: .mastered)) ?? module.state
        module.gatePassedAt = now
        guard let course = module.course else { return }
        let modules = course.orderedModules
        if let next = modules.first(where: { $0.order == module.order + 1 }), next.state == .locked {
            next.state = (try? next.state.transition(to: .available)) ?? next.state
        }
        if modules.allSatisfy({ $0.gatePassedAt != nil }), course.status == .active {
            course.lifecycle = (try? course.lifecycle.transition(to: .completed)) ?? course.lifecycle
        }
    }

    /// An inline "Check yourself" answer in a lesson.
    public func recordCheck(_ lesson: Lesson, objectiveID: String, correct: Bool, at now: Date = .now) {
        guard !objectiveID.isEmpty else { return }
        lesson.checkResults.append(CheckRecord(objectiveID: objectiveID, correct: correct, answeredAt: now))
        save()
    }

    // MARK: Study time, sessions, streaks

    public func addStudyTime(seconds: TimeInterval, courseID: UUID?, at now: Date = .now) {
        guard seconds > 0 else { return }
        let day = studyDay(for: now)
        day.minutes += seconds / 60
        if let courseID { day.courseMinutes[courseID.uuidString, default: 0] += seconds / 60 }
        save()
    }

    public func completeSession(at now: Date = .now) {
        studyDay(for: now).sessionsCompleted += 1
        save()
    }

    public func streak(now: Date = .now) -> Streak {
        let days = (try? context.fetch(FetchDescriptor<StudyDay>())) ?? []
        let studied = Set(days.filter { $0.minutes >= 1 || $0.cardsReviewed > 0 || $0.lessonsCompleted > 0 }.map(\.dayKey))
        return Streak.compute(studiedDays: studied, today: studyCalendar().dayKey(for: now))
    }

    public func reminderInputs(now: Date = .now) -> ReminderPlanner.Inputs {
        let p = profile()
        let today = studyDay(for: now)
        let streak = streak(now: now)
        return ReminderPlanner.Inputs(
            reminderMinuteOfDay: p.reminderMinuteOfDay, dailyReminderEnabled: p.dailyReminderEnabled,
            streakReminderEnabled: p.streakReminderEnabled, sessionDoneToday: today.sessionsCompleted > 0,
            studiedToday: streak.studiedToday, streak: streak.current, cardsDue: dueCards(now: now).count,
            nextLessonTitle: mostRecentCourse()?.nextLesson?.title)
    }

    // MARK: Cards

    @discardableResult
    public func addCard(to lesson: Lesson, front: String, back: String, type: CardType = .basic) -> Card {
        let card = Card()
        card.front = front
        card.back = back
        card.typeRaw = type.rawValue
        card.lesson = lesson
        context.insert(card)
        save()
        return card
    }

    public func setSuspended(_ card: Card, _ suspended: Bool) {
        card.isSuspended = suspended
        save()
    }

    // MARK: Highlights

    @discardableResult
    public func addHighlight(lesson: Lesson, anchor: TextAnchor, color: HighlightColor = .yellow, note: String? = nil) -> Highlight {
        let h = Highlight()
        h.lessonID = lesson.id
        h.anchor = anchor
        h.colorRaw = color.rawValue
        h.note = note
        context.insert(h)
        save()
        return h
    }

    public func highlights(lessonID: UUID) -> [Highlight] {
        let id: UUID? = lessonID
        return (try? context.fetch(FetchDescriptor<Highlight>(predicate: #Predicate { $0.lessonID == id },
                                                             sortBy: [SortDescriptor(\.createdAt)]))) ?? []
    }

    public func highlights(course: Course) -> [Highlight] {
        let ids = Set(course.allLessons.map(\.id))
        let all = (try? context.fetch(FetchDescriptor<Highlight>(sortBy: [SortDescriptor(\.createdAt)]))) ?? []
        return all.filter { $0.lessonID.map(ids.contains) ?? false }
    }

    public func deleteHighlight(_ h: Highlight) {
        context.delete(h)
        save()
    }
}
