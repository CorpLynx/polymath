import Foundation
import PolymathCore
@testable import PolymathData
import SwiftData
import Testing

@MainActor @Suite struct StudyStoreTests {
    let now = Date(timeIntervalSince1970: 1_767_258_000)  // 2026-01-01 09:00 UTC

    func setup() throws -> (Store, Course) {
        let (store, _) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        return (store, course)
    }

    func allRight(_ questions: [QuizQuestion]) -> [AnswerRecord] {
        questions.map { AnswerRecord(questionID: $0.id, objectiveID: $0.objectiveID, response: $0.answers, correct: true) }
    }

    @Test func reviewUpdatesTheCardWritesALogAndCountsToday() throws {
        let (store, course) = try setup()
        let card = try #require(course.allCards.first)
        #expect(card.phase == .new && card.stability == nil)
        let preview = store.previewIntervals(card, at: now)
        #expect(preview[.again] == 60 && preview[.good] == 600)
        store.review(card, rating: .good, durationMs: 4000, at: now)
        #expect(card.phase == .learning && card.step == 1 && card.reps == 1)
        #expect(card.due == now.addingTimeInterval(600))
        let logs = card.reviewLogs ?? []
        #expect(logs.count == 1 && logs[0].rating == 3 && logs[0].phaseBeforeRaw == "new" && logs[0].durationMs == 4000)
        #expect(store.studyDay(for: now).cardsReviewed == 1)
        #expect(store.dueCards(now: now.addingTimeInterval(601)).map(\.id) == [card.id])
    }

    @Test func snapshotCountsNewCardsIntroducedTodayPerCourse() throws {
        let (store, course) = try setup()
        for card in course.allCards.prefix(3) { store.review(card, rating: .good, durationMs: nil, at: now) }
        let snapshot = store.studySnapshot(now: now.addingTimeInterval(60))
        #expect(snapshot.courses.first?.newCardsIntroducedToday == 3)
        #expect(snapshot.cards.count == 62)
        #expect(snapshot.cards.filter { $0.state.phase == .new }.count == 59)
    }

    @Test func planForAFreshCourseIsTheFirstLesson() throws {
        let (store, _) = try setup()
        let (items, _) = store.planSession(now: now)
        // Nothing to review or introduce yet: the session is the first lesson.
        #expect(items.count == 1)
        guard case .lesson(let id, _) = items[0] else { Issue.record("expected a lesson"); return }
        #expect(store.lesson(id: id)?.title == "What matter is made of")
    }

    @Test func afterALessonItsCardsAndQuizArePlanned() throws {
        let (store, course) = try setup()
        // A 45-minute session: the 20-minute next lesson, then the new cards and the quiz fit too.
        store.completeOnboarding(dailyGoalMinutes: 45, reminderMinuteOfDay: nil)
        store.profile().sessionCapMinutes = 45
        store.markComplete(course.allLessons[0], at: now)
        let (items, _) = store.planSession(now: now.addingTimeInterval(60))
        let kinds = items.map { item -> String in
            switch item {
            case .lesson: "lesson"
            case .newCard: "new"
            case .lessonQuiz: "quiz"
            default: "other"
            }
        }
        #expect(kinds.first == "lesson")
        #expect(kinds.filter { $0 == "new" }.count == 9, "the nine cards of the finished lesson")
        #expect(kinds.contains("quiz"))
    }

    @Test func passingAGateMastersTheModuleAndOpensTheNext() throws {
        let (store, course) = try setup()
        let m1 = course.orderedModules[0], m2 = course.orderedModules[1]
        let gate = try #require(m1.gateQuiz)
        let questions = store.questions(for: gate, seed: 42)
        #expect(questions.count == 10)
        #expect(Set(questions.map(\.objectiveID)).count == 5, "every objective is covered")
        let result = store.recordAttempt(gate, answers: allRight(questions), at: now)
        #expect(result.passed)
        #expect(m1.state == .mastered && m1.gatePassedAt == now && m1.masteryScore == 1)
        #expect(m2.state == .available)
        #expect(course.mastery > 0 && course.status == .active)
    }

    @Test func failingAGateShowsMissedObjectivesAndWaits24Hours() throws {
        let (store, course) = try setup()
        let m1 = course.orderedModules[0]
        let gate = try #require(m1.gateQuiz)
        let questions = store.questions(for: gate, seed: 7)
        var answers = allRight(questions)
        for i in answers.indices where answers[i].objectiveID == "chem-m1-o4" { answers[i].correct = false }
        let result = store.recordAttempt(gate, answers: answers, at: now)
        #expect(!result.passed)
        #expect(result.missedObjectiveIDs == ["chem-m1-o4"])
        #expect(store.latestAttempt(gate)?.missedObjectiveIDs == ["chem-m1-o4"])
        #expect(m1.state != .mastered && course.orderedModules[1].state == .locked)
        #expect(store.gateRetakeTime(m1) == now.addingTimeInterval(24 * 3600))
        #expect(m1.masteredObjectiveIDs.count == 4)
    }

    @Test func passingEveryGateCompletesTheCourse() throws {
        let (store, course) = try setup()
        for module in course.orderedModules {
            guard let gate = module.gateQuiz else {
                // Module 3 is pending in the sample; give it a one-question gate to finish the course.
                let quiz = Quiz()
                quiz.kindRaw = QuizKind.gate.rawValue
                quiz.questions = [QuizQuestion(id: "x", type: .mcq, prompt: "p", options: ["a", "b"], answers: ["a"],
                                               explanation: "e", objectiveID: module.objectives[0].id)]
                module.gateQuiz = quiz
                store.recordAttempt(quiz, answers: allRight(quiz.questions), at: now)
                continue
            }
            store.recordAttempt(gate, answers: allRight(store.questions(for: gate, seed: 1)), at: now)
        }
        #expect(course.status == .completed)
        #expect(course.orderedModules.allSatisfy { $0.state == .mastered })
    }

    @Test func passingAPracticeLessonsQuizCompletesIt() throws {
        let (store, course) = try setup()
        let practice = try #require(course.allLessons.first { $0.kind == .practice })
        let quiz = try #require(practice.quiz)
        store.recordAttempt(quiz, answers: allRight(quiz.questions), at: now)
        #expect(practice.isComplete)
    }

    @Test func studyTimeAndStreak() throws {
        let (store, course) = try setup()
        store.addStudyTime(seconds: 90, courseID: course.id, at: now)
        store.addStudyTime(seconds: 30, courseID: course.id, at: now)
        let day = store.studyDay(for: now)
        #expect(day.minutes == 2 && day.courseMinutes[course.id.uuidString] == 2)
        #expect(store.streak(now: now).current == 1)
        store.addStudyTime(seconds: 120, courseID: course.id, at: now.addingTimeInterval(86_400))
        #expect(store.streak(now: now.addingTimeInterval(86_400)).current == 2)
        #expect(store.streak(now: now.addingTimeInterval(86_400 * 3)).current == 0, "two missed days, no freezes")
    }

    @Test func sessionBudgetIsWhatsLeftOfTheGoalWithinBounds() throws {
        let (store, course) = try setup()
        store.completeOnboarding(dailyGoalMinutes: 30, reminderMinuteOfDay: nil)
        #expect(store.sessionBudgetMinutes(now: now) == 25, "capped at the 25-minute session limit")
        store.addStudyTime(seconds: 15 * 60, courseID: course.id, at: now)
        #expect(store.sessionBudgetMinutes(now: now) == 15)
        store.addStudyTime(seconds: 30 * 60, courseID: course.id, at: now)
        #expect(store.sessionBudgetMinutes(now: now) == 10, "never less than 10 minutes")
    }

    @Test func catchUpIsOfferedAfterABreakAndEndsWhenUnderControl() throws {
        let (store, course) = try setup()
        // 62 cards reviewed long ago and all overdue: more than 3 × the minimum usual load of 20.
        for card in course.allCards {
            store.review(card, rating: .easy, durationMs: nil, at: now.addingTimeInterval(-86_400 * 60))
        }
        let offer = try #require(store.catchUpOffer(now: now))
        #expect(offer.backlog == 62 && offer.reviewsPerDay == 40 && offer.days == 2)
        store.startCatchUp(at: now)
        #expect(store.studySnapshot(now: now).catchUpActive)
        #expect(store.catchUpOffer(now: now) == nil)
        for card in store.dueCards(now: now).prefix(40) { store.review(card, rating: .good, durationMs: nil, at: now) }
        #expect(store.profile().catchUpStartedAt == nil, "22 left is under 1.5 × 20")
    }

    @Test func inlineChecksAndHandMadeCardsAndHighlights() throws {
        let (store, course) = try setup()
        let lesson = course.allLessons[0]
        store.recordCheck(lesson, objectiveID: "chem-m1-o1", correct: false, at: now)
        #expect(lesson.checkResults == [CheckRecord(objectiveID: "chem-m1-o1", correct: false, answeredAt: now)])
        let card = store.addCard(to: lesson, front: "What is a mixture?", back: "Two or more substances that keep their identities.")
        #expect(card.phase == .new && lesson.cards?.contains { $0.id == card.id } == true)
        store.setSuspended(card, true)
        #expect(!card.isDue(at: .distantFuture))
        let h = store.addHighlight(lesson: lesson, anchor: TextAnchor(start: 10, end: 20, quote: "Matter is "), note: "key idea")
        #expect(store.highlights(lessonID: lesson.id).map(\.id) == [h.id])
        #expect(store.highlights(course: course).first?.note == "key idea")
        store.deleteHighlight(h)
        #expect(store.highlights(course: course).isEmpty)
    }

    @Test func reminderInputsReflectToday() throws {
        let (store, course) = try setup()
        store.completeOnboarding(dailyGoalMinutes: 20, reminderMinuteOfDay: 19 * 60)
        var inputs = store.reminderInputs(now: now)
        #expect(!inputs.sessionDoneToday && !inputs.studiedToday && inputs.nextLessonTitle == "What matter is made of")
        store.addStudyTime(seconds: 300, courseID: course.id, at: now)
        store.completeSession(at: now)
        inputs = store.reminderInputs(now: now)
        #expect(inputs.sessionDoneToday && inputs.studiedToday && inputs.streak == 1)
    }
}
