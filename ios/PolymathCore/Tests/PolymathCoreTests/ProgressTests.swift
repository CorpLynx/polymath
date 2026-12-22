import Testing
@testable import PolymathCore

@Suite struct ProgressTests {
    typealias L = CourseProgressSnapshot.Lesson
    typealias M = CourseProgressSnapshot.Module

    @Test func formulaCountsLessonMinutesAndGates() {
        // Module 1: 15 + 20 done, gate passed. Module 2: 25 not done.
        let course = CourseProgressSnapshot(modules: [
            M(id: "m1", state: .mastered, lessons: [L(id: "a", estMinutes: 15, isComplete: true),
                                                    L(id: "b", estMinutes: 20, isComplete: true)], gatePassed: true),
            M(id: "m2", state: .available, lessons: [L(id: "c", estMinutes: 25, isComplete: false)]),
        ])
        // (35 + 10) / (60 + 20) = 0.5625
        #expect(ProgressMath.courseProgress(course) == 45.0 / 80.0)
        #expect(ProgressMath.percent(ProgressMath.courseProgress(course)) == 56)
    }

    @Test func emptyAndCompleteCourses() {
        #expect(ProgressMath.courseProgress(CourseProgressSnapshot(modules: [])) == 0)
        let done = CourseProgressSnapshot(modules: [
            M(id: "m", state: .mastered, lessons: [L(id: "a", estMinutes: 10, isComplete: true)], gatePassed: true),
        ])
        #expect(ProgressMath.courseProgress(done) == 1)
        #expect(ProgressMath.percent(1) == 100)
    }

    @Test func percentNeverShows100BeforeTheEnd() {
        #expect(ProgressMath.percent(0.996) == 99)
        #expect(ProgressMath.percent(0.004) == 0)
        #expect(ProgressMath.percent(1.4) == 100)
        #expect(ProgressMath.percent(-1) == 0)
    }

    @Test func masteryIsShareOfObjectivesFromLatestGates() {
        let course = CourseProgressSnapshot(modules: [
            M(id: "m1", state: .mastered, lessons: [], gatePassed: true,
              objectiveIDs: ["o1", "o2", "o3", "o4"], masteredObjectiveIDs: ["o1", "o2", "o3"]),
            M(id: "m2", state: .inProgress, lessons: [], objectiveIDs: ["o5", "o6", "o7", "o8"],
              masteredObjectiveIDs: ["o5", "not-an-objective"]),
        ])
        #expect(ProgressMath.mastery(course) == 4.0 / 8.0)
    }

    @Test func objectiveIsMasteredOnlyIfEveryQuestionOnItWasRight() {
        let mastered = ProgressMath.masteredObjectives(answers: [
            ("o1", true), ("o1", true), ("o2", true), ("o2", false), ("o3", false),
        ])
        #expect(mastered == ["o1"])
    }

    @Test func nextLessonIsFirstUnfinishedInFirstOpenModule() {
        let course = CourseProgressSnapshot(modules: [
            M(id: "m1", state: .mastered, lessons: [L(id: "a", estMinutes: 10, isComplete: true)], gatePassed: true),
            M(id: "m2", state: .inProgress, lessons: [L(id: "b", estMinutes: 10, isComplete: true),
                                                     L(id: "c", estMinutes: 10, isComplete: false)]),
            M(id: "m3", state: .locked, lessons: [L(id: "d", estMinutes: 10, isComplete: false)]),
        ])
        #expect(ProgressMath.nextLesson(course)?.id == "c")
        var allDone = course
        allDone.modules[1].lessons[1].isComplete = true
        #expect(ProgressMath.nextLesson(allDone) == nil)  // only the gate is left
    }

    @Test(arguments: [
        (LessonKind.read, 0.9, 0.0, true), (.read, 0.89, 1.0, false),
        (.watch, 0.0, 0.9, true), (.watch, 1.0, 0.5, false),
        (.practice, 1.0, 1.0, false), (.project, 1.0, 1.0, false), (.critique, 1.0, 1.0, false),
    ])
    func completionRule(kind: LessonKind, scroll: Double, watched: Double, complete: Bool) {
        #expect(LessonCompletion.isComplete(kind: kind, scrollFraction: scroll, watchedFraction: watched) == complete)
    }
}
