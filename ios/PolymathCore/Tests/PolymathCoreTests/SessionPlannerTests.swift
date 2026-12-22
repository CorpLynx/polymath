import Foundation
import Testing
@testable import PolymathCore

@Suite struct SessionPlannerTests {
    let now = Date(timeIntervalSince1970: 1_767_258_000)  // 2026-01-01 09:00 UTC
    let utc = StudyCalendar(dayStartHour: 4, timeZone: TimeZone(identifier: "UTC")!)
    let planner = SessionPlanner()

    func id(_ n: Int) -> UUID { UUID(uuidString: String(format: "00000000-0000-0000-0000-%012d", n))! }

    func due(_ n: Int, course: UUID, daysAgo: Double = 1, stability: Double = 5) -> StudySnapshot.CardItem {
        .init(id: id(n), courseID: course,
              state: CardState(phase: .review, stability: stability, difficulty: 5, due: now.addingTimeInterval(-daysAgo * 86_400),
                               lastReview: now.addingTimeInterval(-10 * 86_400), reps: 3))
    }

    func newCard(_ n: Int, course: UUID, order: Int = 0, lessonComplete: Bool = true) -> StudySnapshot.CardItem {
        .init(id: id(n), courseID: course, state: .new, lessonComplete: lessonComplete, order: order)
    }

    func course(_ n: Int, lessons: [StudySnapshot.LessonItem], last: Date? = nil, daily: Int = 20,
                target: Date? = nil, gate: Bool = true, studiedToday: Double = 0, newToday: Int = 0) -> StudySnapshot.CourseItem {
        .init(id: id(n), title: "C\(n)", dailyMinutes: daily, lastStudied: last, targetDate: target,
              modules: [.init(id: id(n * 100), state: .inProgress, lessons: lessons, gateQuizID: gate ? id(n * 100 + 1) : nil,
                              gateQuestionCount: 10)],
              minutesStudiedToday: studiedToday, newCardsIntroducedToday: newToday)
    }

    func lesson(_ n: Int, minutes: Int = 15, done: Bool = false, quiz: Bool = false, taken: Bool = false) -> StudySnapshot.LessonItem {
        .init(id: id(n), title: "L\(n)", estMinutes: minutes, isComplete: done, quizID: quiz ? id(n + 5000) : nil,
              quizQuestionCount: quiz ? 4 : 0, quizTaken: taken)
    }

    func count(_ items: [SessionItem], _ kind: String) -> Int {
        items.filter {
            switch $0 {
            case .review: kind == "review"
            case .newCard: kind == "new"
            case .lesson: kind == "lesson"
            case .lessonQuiz: kind == "lessonQuiz"
            case .gateQuiz: kind == "gate"
            }
        }.count
    }

    @Test func reviewsUseAtMost60PercentOfTheBudget() {
        let c = course(1, lessons: [lesson(10)])
        let cards = (0..<300).map { due($0 + 1000, course: c.id) }
        let plan = planner.plan(budgetMinutes: 20, now: now, snapshot: .init(courses: [c], cards: cards, calendar: utc))
        // 20 min × 60% = 720 s / 8 s = 90 reviews.
        #expect(count(plan, "review") == 90)
        #expect(plan.prefix(90).allSatisfy { if case .review = $0 { true } else { false } }, "reviews come first")
    }

    @Test func notYetDueAndNewCardsAreNotReviews() {
        let c = course(1, lessons: [])
        var future = due(1, course: c.id)
        future.state.due = now.addingTimeInterval(3600)
        let plan = planner.plan(budgetMinutes: 20, now: now, snapshot: .init(courses: [c], cards: [future], calendar: utc))
        #expect(count(plan, "review") == 0, "no reviews ahead of schedule")
    }

    @Test func reviewsInterleaveAcrossCourses() {
        let a = course(1, lessons: []), b = course(2, lessons: [])
        let cards = (0..<4).map { due($0 + 10, course: a.id) } + (0..<4).map { due($0 + 20, course: b.id) }
        let plan = planner.plan(budgetMinutes: 10, now: now, snapshot: .init(courses: [a, b], cards: cards, calendar: utc))
        let courses = plan.prefix(8).map(\.courseID)
        #expect(courses == [a.id, b.id, a.id, b.id, a.id, b.id, a.id, b.id])
    }

    @Test func oneLessonFromTheCourseStudiedLongestAgo() {
        let a = course(1, lessons: [lesson(10), lesson(11)], last: now.addingTimeInterval(-3600))
        let b = course(2, lessons: [lesson(20)], last: now.addingTimeInterval(-86_400 * 3))
        let plan = planner.plan(budgetMinutes: 25, now: now, snapshot: .init(courses: [a, b], cards: [], calendar: utc))
        #expect(plan.filter { if case .lesson = $0 { true } else { false } } == [.lesson(lessonID: id(20), courseID: b.id)])
    }

    @Test func lessonIsSkippedWhenItDoesntFit() {
        let c = course(1, lessons: [lesson(10, minutes: 25)])
        let plan = planner.plan(budgetMinutes: 10, now: now, snapshot: .init(courses: [c], cards: [], calendar: utc))
        #expect(count(plan, "lesson") == 0)
        // 75% of a 25-minute lesson fits in 19 minutes.
        let fits = planner.plan(budgetMinutes: 19, now: now, snapshot: .init(courses: [c], cards: [], calendar: utc))
        #expect(count(fits, "lesson") == 1)
    }

    @Test func newCardsOnlyFromCompletedLessonsWithinTheDailyCap() {
        let c = course(1, lessons: [lesson(10, done: true), lesson(11)], newToday: 10)
        let cards = (0..<20).map { newCard($0 + 100, course: c.id, order: $0) }
            + (0..<5).map { newCard($0 + 200, course: c.id, lessonComplete: false) }
        let plan = planner.plan(budgetMinutes: 60, now: now, snapshot: .init(courses: [c], cards: cards, newCardsPerDay: 15, calendar: utc))
        // 15 per day, 10 already introduced: 5 more, the first five in lesson order.
        let introduced = plan.compactMap { if case .newCard(let card, _) = $0 { card } else { nil } }
        #expect(introduced == (100..<105).map(id))
    }

    @Test func lessonQuizAfterItsLessonAndGateOnlyWhenModuleIsDone() {
        let partial = course(1, lessons: [lesson(10, done: true, quiz: true), lesson(11)])
        let p1 = planner.plan(budgetMinutes: 60, now: now, snapshot: .init(courses: [partial], cards: [], calendar: utc))
        #expect(count(p1, "lessonQuiz") == 1)
        #expect(count(p1, "gate") == 0, "gate waits for every lesson")

        let finished = course(1, lessons: [lesson(10, done: true, quiz: true, taken: true), lesson(11, done: true)])
        let p2 = planner.plan(budgetMinutes: 60, now: now, snapshot: .init(courses: [finished], cards: [], calendar: utc))
        #expect(count(p2, "lessonQuiz") == 0, "a taken quiz isn't repeated")
        #expect(count(p2, "gate") == 1)
        #expect(p2.last == .gateQuiz(quizID: id(101), moduleID: id(100), courseID: id(1)))
    }

    @Test func newCardsAndQuizStillFitBesideALongLesson() {
        // A 20-minute session, a finished lesson with 9 new cards and a 4-question quiz, and a 20-minute next lesson.
        let c = course(1, lessons: [lesson(10, done: true, quiz: true), lesson(11, minutes: 20)])
        let cards = (0..<9).map { newCard($0 + 100, course: c.id, order: $0) }
        let plan = planner.plan(budgetMinutes: 20, now: now, snapshot: .init(courses: [c], cards: cards, calendar: utc))
        #expect(count(plan, "lesson") == 1, "15 of the lesson's 20 minutes fit after the 5-minute reserve")
        #expect(count(plan, "new") == 9)
        #expect(count(plan, "lessonQuiz") == 1)
        // The reserve is capped at 30%: with 200 new cards waiting, a 15-minute lesson still gets in.
        let many = (0..<200).map { newCard($0 + 1000, course: c.id, order: $0) }
        var withShort = c
        withShort.modules[0].lessons[1].estMinutes = 15
        let p2 = planner.plan(budgetMinutes: 20, now: now, snapshot: .init(courses: [withShort], cards: many, newCardsPerDay: 200, calendar: utc))
        #expect(count(p2, "lesson") == 1)
        #expect(count(p2, "new") == 18, "the 6-minute reserve: 18 cards at 20 s")
    }

    @Test func failedGateWaits24Hours() {
        var c = course(1, lessons: [lesson(10, done: true)])
        c.modules[0].gateRetakeAvailableAt = now.addingTimeInterval(3600)
        #expect(count(planner.plan(budgetMinutes: 60, now: now, snapshot: .init(courses: [c], cards: [], calendar: utc)), "gate") == 0)
        #expect(count(planner.plan(budgetMinutes: 60, now: now.addingTimeInterval(7200),
                                   snapshot: .init(courses: [c], cards: [], calendar: utc)), "gate") == 1)
    }

    @Test func gateThatDoesntFitIsLeftOut() {
        let c = course(1, lessons: [lesson(10, done: true)])
        // 10 questions × 45 s = 7.5 minutes.
        #expect(count(planner.plan(budgetMinutes: 7, now: now, snapshot: .init(courses: [c], cards: [], calendar: utc)), "gate") == 0)
        #expect(count(planner.plan(budgetMinutes: 8, now: now, snapshot: .init(courses: [c], cards: [], calendar: utc)), "gate") == 1)
    }

    @Test func sessionEndsEarlyInsteadOfReviewingAhead() {
        let c = course(1, lessons: [])
        let plan = planner.plan(budgetMinutes: 30, now: now, snapshot: .init(courses: [c], cards: [due(1, course: c.id)], calendar: utc))
        #expect(plan == [.review(cardID: id(1), courseID: c.id)])
        #expect(SessionPlanner.estimatedSeconds(plan, snapshot: .init(courses: [c], cards: [], calendar: utc)) == 8)
    }

    @Test func zeroBudgetPlansNothing() {
        let c = course(1, lessons: [lesson(10)])
        #expect(planner.plan(budgetMinutes: 0, now: now, snapshot: .init(courses: [c], cards: [due(1, course: c.id)], calendar: utc)).isEmpty)
    }

    @Test func planIsDeterministic() {
        let a = course(1, lessons: [lesson(10)]), b = course(2, lessons: [lesson(20)])
        let cards = (0..<40).map { due($0 + 300, course: $0 % 2 == 0 ? a.id : b.id, daysAgo: Double($0 % 7)) }
        let snapshot = StudySnapshot(courses: [a, b], cards: cards.shuffled(), calendar: utc)
        let first = planner.plan(budgetMinutes: 20, now: now, snapshot: snapshot)
        var reordered = snapshot
        reordered.cards.shuffle()
        #expect(planner.plan(budgetMinutes: 20, now: now, snapshot: reordered) == first)
    }

    // MARK: Several courses

    @Test func dailyGoalSplitsByEachCoursesMinutes() {
        let shares = BudgetSplit.shares(goalMinutes: 30, courses: [course(1, lessons: [], daily: 20), course(2, lessons: [], daily: 10)])
        #expect(shares[id(1)] == 20 && shares[id(2)] == 10)
        #expect(BudgetSplit.shares(goalMinutes: 30, courses: []).isEmpty)
    }

    @Test func courseBehindItsTargetDateGetsTheLessonFirst() {
        let onTrack = course(1, lessons: [lesson(10)], last: .distantPast)
        // 15 minutes left at 20 a day needs 1 day, but the target was yesterday.
        let behind = course(2, lessons: [lesson(20)], last: now, target: now.addingTimeInterval(-86_400))
        #expect(Pacing.isBehind(behind, now: now, calendar: utc))
        #expect(!Pacing.isBehind(onTrack, now: now, calendar: utc))
        let plan = planner.plan(budgetMinutes: 20, now: now, snapshot: .init(courses: [onTrack, behind], cards: [], calendar: utc))
        #expect(plan.contains(.lesson(lessonID: id(20), courseID: behind.id)))
    }

    @Test func courseUnderItsShareOfTodaysGoalComesBeforeOneThatsMetIt() {
        // Both on track; course 1 studied longest ago but already did its 10 minutes today.
        let met = course(1, lessons: [lesson(10)], last: .distantPast, daily: 10, studiedToday: 12)
        let under = course(2, lessons: [lesson(20)], last: now, daily: 10, studiedToday: 0)
        let plan = planner.plan(budgetMinutes: 20, now: now, snapshot: .init(courses: [met, under], cards: [], dailyGoalMinutes: 20, calendar: utc))
        #expect(plan.contains(.lesson(lessonID: id(20), courseID: under.id)))
    }

    @Test func dueReviewsAreNeverDroppedForNewMaterial() {
        let c = course(1, lessons: [lesson(10, minutes: 10)], target: now.addingTimeInterval(-86_400))
        let cards = (0..<30).map { due($0 + 400, course: c.id) }
        let plan = planner.plan(budgetMinutes: 15, now: now, snapshot: .init(courses: [c], cards: cards, calendar: utc))
        #expect(count(plan, "review") == 30, "30 × 8 s fits in 60% of 15 minutes")
        #expect(count(plan, "lesson") == 1)
    }

    // MARK: Catch-up

    @Test func catchUpPlanAppearsAboveThreeTimesTheUsualLoad() {
        #expect(CatchUpPlan.make(dueCount: 60, usualDailyReviews: 20) == nil)
        let plan = CatchUpPlan.make(dueCount: 200, usualDailyReviews: 30)
        #expect(plan == CatchUpPlan(backlog: 200, reviewsPerDay: 60, days: 4))
        #expect(CatchUpPlan.make(dueCount: 61, usualDailyReviews: 0) != nil, "a new learner's usual load counts as 20")
        #expect(CatchUpPlan.isUnderControl(dueCount: 30, usualDailyReviews: 20))
        #expect(!CatchUpPlan.isUnderControl(dueCount: 31, usualDailyReviews: 20))
    }

    @Test func catchUpHoldsNewMaterialAndTakesMostOverdueLeastStableFirst() {
        let c = course(1, lessons: [lesson(10, done: false)])
        var cards = (0..<200).map { due($0 + 1000, course: c.id, daysAgo: 1, stability: 10) }
        cards.append(due(1, course: c.id, daysAgo: 30, stability: 10))
        cards.append(due(2, course: c.id, daysAgo: 30, stability: 1))
        cards += (0..<10).map { newCard($0 + 3000, course: c.id) }
        let snapshot = StudySnapshot(courses: [c], cards: cards, usualDailyReviews: 20, reviewsToday: 0, catchUpActive: true, calendar: utc)
        let plan = planner.plan(budgetMinutes: 25, now: now, snapshot: snapshot)
        #expect(count(plan, "lesson") == 0 && count(plan, "new") == 0)
        #expect(Array(plan.prefix(2)) == [.review(cardID: id(2), courseID: c.id), .review(cardID: id(1), courseID: c.id)])
        // Quota: 2 × usual 20 = 40 reviews a day.
        #expect(count(plan, "review") == 40)
        var later = snapshot
        later.reviewsToday = 35
        #expect(count(planner.plan(budgetMinutes: 25, now: now, snapshot: later), "review") == 5)
    }
}
