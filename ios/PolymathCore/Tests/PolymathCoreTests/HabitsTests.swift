import Foundation
import Testing
@testable import PolymathCore

@Suite struct StreakTests {
    func days(_ keys: String...) -> Set<String> { Set(keys) }
    func run(from start: String, count: Int) -> Set<String> {
        Set((0..<count).compactMap { DayKey.adding($0, to: start) })
    }

    @Test func consecutiveDays() {
        #expect(Streak.compute(studiedDays: run(from: "2026-12-18", count: 4), today: "2026-12-21").current == 4)
        #expect(Streak.compute(studiedDays: [], today: "2026-12-21").current == 0)
    }

    @Test func todayNotStudiedYetKeepsYesterdaysStreak() {
        let s = Streak.compute(studiedDays: run(from: "2026-12-18", count: 3), today: "2026-12-21")
        #expect(s.current == 3 && !s.studiedToday)
    }

    @Test func missedDayWithoutAFreezeResets() {
        let s = Streak.compute(studiedDays: days("2026-12-17", "2026-12-18", "2026-12-20", "2026-12-21"), today: "2026-12-21")
        #expect(s.current == 2)
    }

    @Test func sevenDaysEarnAFreezeThatSavesAMissedDay() {
        var studied = run(from: "2026-12-01", count: 7)  // Dec 1-7: earns a freeze
        studied.formUnion(run(from: "2026-12-09", count: 3))  // Dec 8 missed
        let s = Streak.compute(studiedDays: studied, today: "2026-12-11")
        #expect(s.current == 10)
        #expect(s.frozenDays == ["2026-12-08"])
        #expect(s.freezes == 0)
    }

    @Test func freezesCapAtTwo() {
        let s = Streak.compute(studiedDays: run(from: "2026-11-01", count: 28), today: "2026-11-28")
        #expect(s.freezes == 2)
    }

    @Test func twoMissedDaysUseTwoFreezes() {
        var studied = run(from: "2026-11-01", count: 14)  // two freezes
        studied.formUnion(run(from: "2026-11-17", count: 1))  // Nov 15-16 missed
        let s = Streak.compute(studiedDays: studied, today: "2026-11-17")
        #expect(s.current == 15 && s.freezes == 0)
        // A third missed day ends it.
        let broken = Streak.compute(studiedDays: run(from: "2026-11-01", count: 14).union(["2026-11-18"]), today: "2026-11-18")
        #expect(broken.current == 1)
    }

    @Test func dayKeyArithmeticCrossesMonthsAndLeapDays() {
        #expect(DayKey.adding(1, to: "2028-02-28") == "2028-02-29")
        #expect(DayKey.adding(1, to: "2026-12-31") == "2027-01-01")
    }
}

@Suite struct ActiveTimeClockTests {
    let t0 = Date(timeIntervalSince1970: 1_000_000)

    @Test func countsTimeBetweenInteractionsUpToTwoMinutes() {
        var clock = ActiveTimeClock()
        #expect(clock.interaction(at: t0) == 0)
        #expect(clock.interaction(at: t0 + 30) == 30)
        #expect(clock.interaction(at: t0 + 30 + 600) == 120, "ten idle minutes count as two")
    }

    @Test func accrueFlushesWithoutDoubleCounting() {
        var clock = ActiveTimeClock()
        clock.interaction(at: t0)
        #expect(clock.accrue(to: t0 + 50) == 50)
        #expect(clock.accrue(to: t0 + 300) == 70, "stops at two minutes after the last interaction")
        #expect(clock.accrue(to: t0 + 400) == 0)
        #expect(clock.interaction(at: t0 + 500) == 0, "already counted to the idle limit")
    }

    @Test func pauseStopsTheClock() {
        var clock = ActiveTimeClock()
        clock.interaction(at: t0)
        #expect(clock.pause(at: t0 + 20) == 20)
        #expect(clock.interaction(at: t0 + 3600) == 0, "time in the background doesn't count")
        #expect(clock.interaction(at: t0 + 3610) == 10)
    }
}

@Suite struct ReminderPlannerTests {
    let ny = TimeZone(identifier: "America/New_York")!

    func at(_ s: String) -> Date {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = ny
        f.dateFormat = "yyyy-MM-dd HH:mm"
        return f.date(from: s)!
    }

    func inputs(done: Bool = false, studied: Bool = false, streak: Int = 5) -> ReminderPlanner.Inputs {
        .init(reminderMinuteOfDay: 19 * 60, sessionDoneToday: done, studiedToday: studied, streak: streak, cardsDue: 12,
              nextLessonTitle: "The mole")
    }

    @Test func reminderAndStreakWarningWhenNothingDoneYet() {
        let plan = ReminderPlanner.plan(now: at("2026-12-22 10:00"), inputs: inputs(), timeZone: ny)
        let today = plan.filter { $0.fireDate < at("2026-12-23 00:00") }
        #expect(today.map(\.kind) == [.dailyReminder, .streakAtRisk])
        #expect(today[0].fireDate == at("2026-12-22 19:00") && today[1].fireDate == at("2026-12-22 20:00"))
        #expect(today[0].body == "12 cards to review, then The mole.")
        #expect(today[1].body.contains("5-day streak"))
    }

    @Test func nothingTodayOnceTheSessionIsDone() {
        let plan = ReminderPlanner.plan(now: at("2026-12-22 10:00"), inputs: inputs(done: true, studied: true), timeZone: ny)
        #expect(plan.allSatisfy { $0.fireDate >= at("2026-12-23 00:00") })
        #expect(plan.map(\.kind) == [.dailyReminder, .streakAtRisk], "tomorrow is still scheduled")
    }

    @Test func noStreakWarningWithoutAStreak() {
        let plan = ReminderPlanner.plan(now: at("2026-12-22 10:00"), inputs: inputs(streak: 0), timeZone: ny)
        #expect(!plan.contains { $0.kind == .streakAtRisk && $0.fireDate < at("2026-12-23 00:00") })
    }

    @Test func neverMoreThanTwoADayAndNothingInThePast() {
        for hour in ["06:00", "19:30", "21:00"] {
            let plan = ReminderPlanner.plan(now: at("2026-12-22 \(hour)"), inputs: inputs(), timeZone: ny)
            let byDay = Dictionary(grouping: plan) { Calendar.current.dateComponents(in: ny, from: $0.fireDate).day! }
            #expect(byDay.values.allSatisfy { $0.count <= 2 })
            #expect(plan.allSatisfy { $0.fireDate > at("2026-12-22 \(hour)") })
        }
    }

    @Test func togglesTurnEachKindOff() {
        var i = inputs()
        i.dailyReminderEnabled = false
        i.streakReminderEnabled = false
        #expect(ReminderPlanner.plan(now: at("2026-12-22 10:00"), inputs: i, timeZone: ny).isEmpty)
        i.dailyReminderEnabled = true
        i.reminderMinuteOfDay = nil
        #expect(ReminderPlanner.plan(now: at("2026-12-22 10:00"), inputs: i, timeZone: ny).isEmpty)
    }
}

@Suite struct QuizEngineTests {
    func q(_ id: String, _ type: QuestionType, objective: String, answers: [String], options: [String]? = nil) -> QuizQuestion {
        QuizQuestion(id: id, type: type, prompt: "p", options: options, answers: answers, explanation: "e", objectiveID: objective)
    }

    @Test(arguments: [
        ("10", "10", true), (" 10. ", "10", true), ("69.72", "69.72 amu", true), ("69.7", "69.72 amu", true),
        ("69.72 AMU", "69.72 amu", true), ("70.1", "69.72 amu", false), ("69.72 kg", "69.72 amu", false),
        ("Rōma", "Roma", true), ("ROMA", "roma", true), ("−2", "-2", true), ("two", "2", false),
    ])
    func shortAnswers(given: String, expected: String, ok: Bool) {
        #expect(AnswerChecker.matches(given, expected) == ok)
    }

    @Test func choiceQuestions() {
        let mcq = q("1", .mcq, objective: "o", answers: ["b"], options: ["a", "b"])
        #expect(AnswerChecker.check(mcq, response: ["b"]) == true)
        #expect(AnswerChecker.check(mcq, response: ["a"]) == false)
        let multi = q("2", .multiSelect, objective: "o", answers: ["a", "c"], options: ["a", "b", "c"])
        #expect(AnswerChecker.check(multi, response: ["c", "a"]) == true)
        #expect(AnswerChecker.check(multi, response: ["a"]) == false)
        let order = q("3", .ordering, objective: "o", answers: ["x", "y", "z"], options: ["z", "x", "y"])
        #expect(AnswerChecker.check(order, response: ["x", "y", "z"]) == true)
        #expect(AnswerChecker.check(order, response: ["y", "x", "z"]) == false)
        #expect(AnswerChecker.check(q("4", .workedProblem, objective: "o", answers: ["s"]), response: []) == nil)
    }

    func record(_ objective: String, _ correct: Bool) -> AnswerRecord {
        AnswerRecord(questionID: UUID().uuidString, objectiveID: objective, response: [], correct: correct)
    }

    @Test func gatePassNeeds80PercentAndOneRightPerObjective() {
        let objectives = ["o1", "o2", "o3"]
        // 9/10 but o3's only question is wrong: fails.
        let a = (0..<9).map { record($0 < 5 ? "o1" : "o2", true) } + [record("o3", false)]
        let failed = QuizScoring.score(a, kind: .gate, passThreshold: 0.8, objectiveOrder: objectives)
        #expect(failed.score == 0.9 && !failed.passed)
        #expect(failed.missedObjectiveIDs == ["o3"])
        // 8/10 with every objective right at least once: passes, and o2 isn't mastered (one miss).
        let b = [record("o1", true), record("o1", true), record("o1", true), record("o2", true), record("o2", false),
                 record("o2", true), record("o3", true), record("o3", true), record("o3", true), record("o1", false)]
        let passed = QuizScoring.score(b, kind: .gate, passThreshold: 0.8, objectiveOrder: objectives)
        #expect(passed.passed && passed.score == 0.8)
        #expect(passed.masteredObjectiveIDs == ["o3"])
        #expect(passed.missedObjectiveIDs == ["o1", "o2"])
        // 7/10 fails on score alone.
        let c = Array(b.prefix(7)) + [record("o1", false), record("o2", false), record("o3", false)]
        #expect(!QuizScoring.score(c, kind: .gate, passThreshold: 0.8, objectiveOrder: objectives).passed)
    }

    @Test func lessonQuizIgnoresPerObjectiveRule() {
        let r = QuizScoring.score([record("o1", true), record("o1", true), record("o1", true), record("o1", true), record("o2", false)],
                                  kind: .lesson, passThreshold: 0.8, objectiveOrder: ["o1", "o2"])
        #expect(r.passed)
    }

    @Test func gateSampleCoversEveryObjectiveAndIsReproducible() {
        let pool = (0..<20).map { i in
            q("g\(i)", i % 4 == 0 ? .shortAnswer : .mcq, objective: "o\(i % 5)", answers: ["a"], options: i % 4 == 0 ? nil : ["a", "b"])
        }
        for seed in UInt64(1)...30 {
            let s = GateSampler.sample(pool, count: 10, seed: seed)
            #expect(s.count == 10)
            #expect(Set(s.map(\.objectiveID)) == ["o0", "o1", "o2", "o3", "o4"])
            #expect(Set(s.map(\.id)).count == 10, "no duplicates")
            #expect(Set(s.map(\.type)).count == 2, "mixed types")
            #expect(GateSampler.sample(pool, count: 10, seed: seed).map(\.id) == s.map(\.id))
        }
        #expect(GateSampler.sample(pool, count: nil, seed: 1).count == 20)
    }

    @Test func forecastAndRetention() {
        let now = Date(timeIntervalSince1970: 1_767_258_000)
        let cal = StudyCalendar(dayStartHour: 4, timeZone: TimeZone(identifier: "UTC")!)
        let cards = [
            CardState(phase: .review, due: now.addingTimeInterval(-86_400)),  // overdue: today
            CardState(phase: .review, due: now.addingTimeInterval(3600)),  // today
            CardState(phase: .learning, due: now.addingTimeInterval(86_400)),  // tomorrow
            CardState(phase: .review, due: now.addingTimeInterval(86_400 * 6)),
            CardState(phase: .review, due: now.addingTimeInterval(86_400 * 9)),  // beyond 7 days
            CardState.new,
        ]
        #expect(StudyStats.forecast(cards, from: now, days: 7, calendar: cal) == [2, 1, 0, 0, 0, 0, 1])
        func log(_ r: Rating, _ p: CardPhase) -> ReviewLogDTO {
            ReviewLogDTO(rating: r, reviewedAt: now, elapsedDays: 1, scheduledDays: 1, phaseBefore: p)
        }
        #expect(StudyStats.retention([log(.good, .review), log(.again, .review), log(.hard, .review), log(.easy, .review),
                                      log(.again, .learning)]) == 0.75)
        #expect(StudyStats.retention([log(.good, .new)]) == nil)
    }
}
