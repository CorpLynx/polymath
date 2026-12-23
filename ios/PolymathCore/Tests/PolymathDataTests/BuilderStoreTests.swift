import Foundation
import PolymathCore
@testable import PolymathData
import SwiftData
import Testing

@MainActor @Suite struct BuilderStoreTests {
    private let brief = Brief(topic: "Organic chemistry", goal: "Pass the exam", level: .intermediate,
                              placement: PlacementResult(score: 0.6, knownObjectiveIDs: ["chem-m1-o1"]),
                              dailyMinutes: 30, targetDate: CalendarDate(year: 2027, month: 6, day: 30))

    @Test func aStartedBuildIsADraftWithItsJobID() throws {
        let (store, _) = try makeStore()
        let draft = store.createDraft(for: brief, jobID: "j_1")
        #expect(draft.status == .draft && draft.buildJobID == "j_1")
        #expect(draft.title == "Organic chemistry" && draft.dailyMinutes == 30 && draft.level == .intermediate)
        #expect(draft.targetDate.map { CalendarDate($0) } == brief.targetDate)
        #expect(store.drafts().map(\.id) == [draft.id])
        #expect(store.course(buildJobID: "j_1")?.id == draft.id)
        #expect(store.activeCourses().isEmpty, "drafts stay out of Today and Study")
        store.updateBuildJob(draft, to: "j_2")
        #expect(store.course(buildJobID: "j_2")?.id == draft.id && store.course(buildJobID: "j_1") == nil)
    }

    @Test func acceptImportsAnActiveCourseAndRemovesTheDraft() throws {
        let (store, _) = try makeStore()
        let draft = store.createDraft(for: brief, jobID: "j_1")
        var package = try CoursePackage.decode(from: Data(contentsOf: sampleCourseURL))
        package.course.title = "Organic chemistry"
        let course = try store.accept(draft, package: package)
        #expect(course.status == .active && course.title == "Organic chemistry")
        #expect(course.originKey == nil, "not the sample course")
        #expect(course.buildJobID == "j_1" && course.targetDate != nil)
        #expect(course.placement?.knownObjectiveIDs == ["chem-m1-o1"])
        #expect(course.orderedModules.count == 3 && course.allLessons.count == 11)
        #expect(store.drafts().isEmpty)
        #expect(store.course(buildJobID: "j_1")?.id == course.id)
        #expect(store.activeCourses().map(\.id) == [course.id])
    }

    @Test func aPackagesPlacementResultIsStored() throws {
        let (store, _) = try makeStore()
        var package = try CoursePackage.decode(from: Data(contentsOf: sampleCourseURL))
        package.placement = PlacementResult(score: 0.8, knownObjectiveIDs: ["chem-m1-o2"])
        let course = try LivePackageImporter(status: .active).importPackage(package, into: store.context)
        let id = course.id
        let fetched = try store.context.fetch(FetchDescriptor<Course>(predicate: #Predicate { $0.id == id })).first
        #expect(fetched?.placement == PlacementResult(score: 0.8, knownObjectiveIDs: ["chem-m1-o2"]))
    }

    @Test func discardingDeletesTheDraft() throws {
        let (store, _) = try makeStore()
        let draft = store.createDraft(for: brief, jobID: "j_1")
        store.delete(draft)
        #expect(store.drafts().isEmpty && store.course(buildJobID: "j_1") == nil)
    }

    @Test func draftsSurviveReopeningTheStore() throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "builder-\(UUID().uuidString).store")
        defer { try? Persistence.deleteStore(PersistenceConfiguration(storeURL: url)) }
        do {
            let store = Store(container: try Persistence.makeContainer(PersistenceConfiguration(storeURL: url)))
            store.createDraft(for: brief, jobID: "j_1")
        }
        let reopened = Store(container: try Persistence.makeContainer(PersistenceConfiguration(storeURL: url)))
        #expect(reopened.drafts().map(\.buildJobID) == ["j_1"])
    }
}
