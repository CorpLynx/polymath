import CoreData
import Foundation
import PolymathCore
@testable import PolymathData
import SwiftData
import Testing

let sampleCourseURL = URL(filePath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    .appending(path: "Polymath/Resources/SampleCourse.json")

@MainActor
func makeStore() throws -> (Store, ModelContainer) {
    let container = try Persistence.makeContainer(.inMemory)
    return (Store(container: container), container)
}

/// CloudKit's rules for SwiftData models, checked against the Core Data model SwiftData generates.
@Suite struct CloudKitRulesTests {
    let model = NSManagedObjectModel.makeManagedObjectModel(for: SchemaV1.models)

    @Test func everyAttributeIsOptionalOrDefaulted() throws {
        let model = try #require(model)
        var problems: [String] = []
        for entity in model.entities {
            for attribute in entity.attributesByName.values
            where !attribute.isOptional && attribute.defaultValue == nil {
                problems.append("\(entity.name ?? "?").\(attribute.name)")
            }
        }
        #expect(problems.isEmpty, "needs a default or Optional: \(problems.sorted())")
    }

    @Test func everyRelationshipIsOptionalWithAnInverseAndNoDeny() throws {
        let model = try #require(model)
        for entity in model.entities {
            for rel in entity.relationshipsByName.values {
                let name = "\(entity.name ?? "?").\(rel.name)"
                #expect(rel.isOptional, "\(name) must be optional")
                #expect(rel.inverseRelationship != nil, "\(name) needs an inverse")
                #expect(rel.deleteRule != .denyDeleteRule, "\(name) can't use .deny")
            }
        }
    }

    @Test func noUniqueConstraints() throws {
        let model = try #require(model)
        for entity in model.entities {
            #expect(entity.uniquenessConstraints.isEmpty, "\(entity.name ?? "?") has a unique constraint")
        }
    }

    @Test func largeBlobsUseExternalStorage() throws {
        let model = try #require(model)
        let image = try #require(model.entitiesByName["CritiqueSubmission"]?.attributesByName["image"])
        #expect(image.allowsExternalBinaryDataStorage)
    }

    @Test func schemaHasEveryEntityFromTheSpec() throws {
        let names = Set(try #require(model).entities.compactMap(\.name))
        #expect(names == ["Course", "Module", "Lesson", "Source", "Card", "ReviewLog", "Quiz", "QuizAttempt",
                          "TutorThread", "TutorMessage", "CritiqueSubmission", "StudyDay", "Highlight",
                          "LearnerProfile", "FeedbackReport"])
    }
}

@MainActor @Suite struct ImportTests {
    @Test func importsTheSampleCourse() throws {
        let (store, container) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        #expect(course.title == "Intro Chemistry")
        #expect(course.status == .active)
        #expect(course.orderedModules.map(\.state) == [.available, .locked, .locked])
        #expect(course.orderedModules.map(\.contentStatus) == [.ready, .ready, .pending])
        #expect(course.allLessons.count == 11)
        #expect(course.allCards.count == 62)
        #expect(course.orderedSources.first?.packageID == "openstax-chem2e")

        // Read everything back through a fresh context, as after a relaunch.
        let fresh = ModelContext(container)
        let reloaded = try #require(try fresh.fetch(FetchDescriptor<Course>()).first)
        let gate = try #require(reloaded.orderedModules[0].gateQuiz)
        #expect(gate.kind == .gate && gate.questionCount == 10 && gate.questions.count == 20)
        #expect(gate.questions[0].answers == ["Carbon dioxide, CO₂"])
        let lesson = reloaded.orderedModules[0].orderedLessons[1]
        #expect(lesson.title == "Atomic structure and isotopes")
        #expect(lesson.sourceRefs.first == SourceRef(sourceID: "openstax-chem2e", locator: "§2.3"))
        #expect(lesson.quiz?.questions.count == 4)
        #expect(lesson.bodyMarkdown?.contains("```check") == true)
        #expect(reloaded.orderedModules[0].objectives.count == 5)
        #expect(reloaded.source(packageID: "openstax-chem2e")?.url(for: "§2.3")?.absoluteString
                == "https://openstax.org/books/chemistry-2e/pages/2-3-atomic-structure-and-symbolism")
    }

    @Test func importsTheLatinFixtureWithTypedCards() throws {
        let (_, container) = try makeStore()
        let url = sampleCourseURL.deletingLastPathComponent().appending(path: "SampleLatin.json")
        let course = try LivePackageImporter().importPackage(try CoursePackage.decode(from: Data(contentsOf: url)),
                                                             into: container.mainContext)
        #expect(course.language == "la" && course.allLessons.count == 2)
        let typed = course.allCards.filter { $0.type == .typed }
        #expect(typed.count >= 10)
        // Typed answers ignore macrons: "puellas" is right for "puellās".
        let form = try #require(typed.first { $0.back == "puellās" })
        #expect(AnswerChecker.matches("puellas", form.back))
        #expect(course.allLessons[1].bodyMarkdown?.contains("```gloss") == true)
    }

    @Test func importsOnlyOnce() throws {
        let (store, container) = try makeStore()
        let first = try store.importSampleCourseIfNeeded(from: sampleCourseURL)
        let second = try store.importSampleCourseIfNeeded(from: sampleCourseURL)
        #expect(first?.id == second?.id)
        #expect(try container.mainContext.fetchCount(FetchDescriptor<Course>()) == 1)
    }

    @Test func freshCourseProgressAndNextLesson() throws {
        let (store, _) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        #expect(course.progress == 0)
        #expect(course.mastery == 0)
        #expect(course.nextLesson?.title == "What matter is made of")
        #expect(course.resumeTarget?.lesson.title == "What matter is made of")
    }
}

@MainActor @Suite struct StoreTests {
    @Test func openingAndReadingAdvancesProgressAndResumePoint() throws {
        let (store, _) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        let lesson = course.allLessons[0]  // read, 15 minutes
        store.didOpen(lesson)
        #expect(course.orderedModules[0].state == .inProgress)
        #expect(course.resumePoint?.lessonID == lesson.id)

        store.savePosition(lesson, position: 0.4)
        #expect(course.resumePoint == ResumePoint(lessonID: lesson.id, position: 0.4))
        #expect(lesson.position == 0.4)
        #expect(!lesson.isComplete)

        store.savePosition(lesson, position: 0.3)  // scrolling back keeps the furthest point
        #expect(lesson.progress == 0.4)

        store.savePosition(lesson, position: 0.92)  // past 90%: complete
        #expect(lesson.isComplete)
        // (15 + 0) / (65 + 55 + 95 + 30)
        #expect(abs(course.progress - 15.0 / 245.0) < 1e-9)
        #expect(course.nextLesson?.title == "Atomic structure and isotopes")
        #expect(course.resumeTarget?.lesson.title == "Atomic structure and isotopes")
        #expect(store.studyDay().lessonsCompleted == 1)
    }

    @Test func practiceLessonsNeedMarkComplete() throws {
        let (store, _) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        let practice = try #require(course.allLessons.first { $0.kind == .practice })
        store.savePosition(practice, position: 1)
        #expect(!practice.isComplete)
        store.markComplete(practice)
        #expect(practice.isComplete)
        store.markIncomplete(practice)
        #expect(!practice.isComplete)
    }

    @Test func watchLessonsCompleteFromTheVideoNotTheScroll() throws {
        let (store, _) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        let watch = try #require(course.allLessons.first { $0.kind == .watch })
        store.savePosition(watch, position: 1)
        #expect(!watch.isComplete && watch.progress == 0)
        store.saveWatchProgress(watch, fraction: 0.5)
        store.saveWatchProgress(watch, fraction: 0.2)  // rewinding keeps the furthest point
        #expect(watch.watchedFraction == 0.5 && watch.progress == 0.5)
        store.saveWatchProgress(watch, fraction: 0.95)
        #expect(watch.isComplete)
    }

    @Test func courseStatusFollowsTheStateMachine() throws {
        let (store, _) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        try store.setStatus(course, to: .paused)
        try store.setStatus(course, to: .archived)
        #expect(course.status == .archived)
        #expect(throws: InvalidTransition.self) { try store.setStatus(course, to: .active) }
        try store.unarchive(course)
        #expect(course.status == .paused)
    }

    @Test func profileIsASingleRow() throws {
        let (store, container) = try makeStore()
        let a = store.profile()
        container.mainContext.insert(LearnerProfile())  // a duplicate, as sync might create
        try container.mainContext.save()
        #expect(store.profile().id == a.id)
        #expect(try container.mainContext.fetchCount(FetchDescriptor<LearnerProfile>()) == 1)
        store.completeOnboarding(dailyGoalMinutes: 30, reminderMinuteOfDay: 19 * 60)
        #expect(a.dailyGoalMinutes == 30 && a.reminderMinuteOfDay == 1140 && a.onboardingCompletedAt != nil)
    }

    @Test func duplicateStudyDaysMergeBySumming() throws {
        let (store, container) = try makeStore()
        let ctx = container.mainContext
        let a = StudyDay(dayKey: "2026-12-21"), b = StudyDay(dayKey: "2026-12-21"), c = StudyDay(dayKey: "2026-12-22")
        a.minutes = 10; b.minutes = 5; b.cardsReviewed = 7
        a.courseMinutes = ["x": 10]; b.courseMinutes = ["x": 2, "y": 3]; b.sessionsCompleted = 1
        [a, b, c].forEach(ctx.insert)
        try ctx.save()
        store.mergeDuplicateStudyDays()
        let days = try ctx.fetch(FetchDescriptor<StudyDay>(sortBy: [SortDescriptor(\.dayKey)]))
        #expect(days.map(\.dayKey) == ["2026-12-21", "2026-12-22"])
        #expect(days[0].minutes == 15 && days[0].cardsReviewed == 7 && days[0].sessionsCompleted == 1)
        #expect(days[0].courseMinutes == ["x": 12, "y": 3])
    }

    /// Two devices that see the same pair of rows must keep the same one, or each deletes the other's.
    @Test func everyDeviceKeepsTheSameStudyDay() throws {
        let ids = [UUID(), UUID()]
        var kept: [UUID] = []
        for order in [ids, ids.reversed()] {
            let (store, container) = try makeStore()
            for id in order {
                let day = StudyDay(dayKey: "2026-12-21")
                day.id = id
                container.mainContext.insert(day)
            }
            try container.mainContext.save()
            store.mergeDuplicateStudyDays()
            kept += try container.mainContext.fetch(FetchDescriptor<StudyDay>()).map(\.id)
        }
        #expect(kept.count == 2 && kept[0] == kept[1])
        #expect(kept[0] == ids.min { $0.uuidString < $1.uuidString })
    }

    @Test func aSecondSampleCourseFromSyncIsRemovedKeepingTheOldest() throws {
        let (store, container) = try makeStore()
        let ctx = container.mainContext
        let local = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        let package = try CoursePackage.decode(from: Data(contentsOf: sampleCourseURL))
        let synced = try LivePackageImporter(status: .active, originKey: Store.sampleOriginKey)
            .importPackage(package, into: ctx)
        synced.createdAt = local.createdAt.addingTimeInterval(-86_400)  // imported a day earlier elsewhere
        try ctx.save()
        let lessonsPerCopy = local.allLessons.count
        store.mergeSyncDuplicates()
        let courses = try ctx.fetch(FetchDescriptor<Course>())
        #expect(courses.map(\.id) == [synced.id])
        #expect(try ctx.fetchCount(FetchDescriptor<Lesson>()) == lessonsPerCopy)
        store.mergeSyncDuplicates()  // nothing left to merge
        #expect(try ctx.fetchCount(FetchDescriptor<Course>()) == 1)
    }

    @Test func deletingACourseRemovesItsContent() throws {
        let (store, container) = try makeStore()
        let course = try #require(try store.importSampleCourseIfNeeded(from: sampleCourseURL))
        store.delete(course)
        let ctx = container.mainContext
        #expect(try ctx.fetchCount(FetchDescriptor<Course>()) == 0)
        #expect(try ctx.fetchCount(FetchDescriptor<Lesson>()) == 0)
        #expect(try ctx.fetchCount(FetchDescriptor<Card>()) == 0)
        #expect(try ctx.fetchCount(FetchDescriptor<Quiz>()) == 0)
    }

    @Test func storeFallsBackToApplicationSupportWithoutAnAppGroup() throws {
        let url = try Persistence.storeURL(PersistenceConfiguration(appGroupID: "group.not.entitled"))
        #expect(url.lastPathComponent == "Polymath.store")
        #expect(url.path(percentEncoded: false).contains("Application Support"))
    }

    @Test func coursePackagesDroppedIntoTheImportFolderBecomeCoursesOnce() throws {
        let (store, container) = try makeStore()
        let folder = FileManager.default.temporaryDirectory.appending(path: "import-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        let inbox = try Store.importFolder(documents: folder)
        let data = try Data(contentsOf: sampleCourseURL)
        try data.write(to: inbox.appending(path: "chemistry.json"))
        try Data("not a course".utf8).write(to: inbox.appending(path: "broken.json"))
        let first = store.importPackages(in: inbox)
        #expect(first.imported == ["Intro Chemistry"] && first.failed == ["broken.json"])
        #expect(FileManager.default.fileExists(atPath: inbox.appending(path: "Failed/broken.json").path()))
        #expect(!FileManager.default.fileExists(atPath: inbox.appending(path: "chemistry.json").path()))
        try data.write(to: inbox.appending(path: "again.json"))
        let second = store.importPackages(in: inbox)
        #expect(second.imported.isEmpty && second.skipped == ["again.json"])
        let courses = try container.mainContext.fetch(FetchDescriptor<Course>())
        #expect(courses.count == 1 && courses[0].status == .active && courses[0].originKey?.hasPrefix("import:") == true)
    }
}
