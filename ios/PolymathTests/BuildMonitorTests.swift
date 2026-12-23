import Foundation
import PolymathCore
import PolymathData
import Testing
@testable import Polymath

/// BuildMonitor against the mock server, inside the app: following a build, the background poll, expired and
/// retried builds, Discard and Accept.
@MainActor @Suite struct BuildMonitorTests {
    private let brief = Brief(topic: "Organic chemistry", goal: "Pass the exam")

    private struct Fixture {
        let monitor: BuildMonitor
        let store: Store
        let environment: AppEnvironment
        let api: any APIClient
    }

    private func fixture(stageDuration: Duration = .zero) throws -> Fixture {
        let environment = AppEnvironment.mock(latency: .zero, stageDuration: stageDuration, connected: true,
                                              packageProvider: PolymathApp.bundledSamplePackage)
        let settings = environment.makeServerSettings()
        let creds = try #require(settings.savedCredentials)
        let store = Store(container: try Persistence.makeContainer(.inMemory))
        let monitor = BuildMonitor(environment: environment, credentials: { settings.savedCredentials }, store: store)
        return Fixture(monitor: monitor, store: store, environment: environment, api: environment.makeAPIClient(creds))
    }

    private func waitUntil(_ what: String, timeout: Duration = .seconds(10), _ condition: () -> Bool) async throws {
        let deadline = ContinuousClock.now + timeout
        while !condition() {
            guard ContinuousClock.now < deadline else {
                Issue.record("timed out waiting for \(what)")
                return
            }
            try await Task.sleep(for: .milliseconds(20))
        }
    }

    @Test func followingABuildStreamsItsStagesThenFetchesThePackage() async throws {
        let f = try fixture(stageDuration: .milliseconds(40))
        let id = try await f.api.startBuild(StartBuildRequest(brief: brief))
        let draft = f.store.createDraft(for: brief, jobID: id)
        f.monitor.follow(id)
        try await waitUntil("the package") { f.monitor.build(id)?.package != nil }
        let build = try #require(f.monitor.build(id))
        #expect(build.status == .succeeded && build.progress == 1)
        #expect(build.stages.allSatisfy { $0.status == .done || $0.status == .warning })
        #expect(build.warnings == ["2 videos unavailable; replaced"])
        #expect(build.lastEventID != nil, "kept for resuming with Last-Event-ID")
        let course = try #require(try f.monitor.accept(draft))
        #expect(course.status == .active && course.title == "Organic chemistry" && course.buildJobID == id)
        #expect(f.store.drafts().isEmpty && f.monitor.build(id) == nil)
    }

    @Test func backgroundRefreshPollsTheDraftsAndTellsEachOutcomeOnce() async throws {
        let f = try fixture()
        let id = try await f.api.startBuild(StartBuildRequest(brief: brief))
        f.store.createDraft(for: brief, jobID: id)
        await f.monitor.backgroundRefresh()
        #expect(f.monitor.build(id)?.status == .succeeded)
        #expect(!BuildNotifications.markTold(id, defaults: f.environment.defaults), "the outcome was already told")
    }

    @Test func aBuildGoneFromTheServerRemovesItsDraftAndSaysWhy() async throws {
        let f = try fixture()
        let draftID = f.store.createDraft(for: brief, jobID: "mock-gone").id
        f.monitor.started("mock-gone")
        try await waitUntil("the draft to expire") { f.monitor.expiredDrafts[draftID] != nil }
        #expect(f.monitor.expiredDrafts[draftID] == "Organic chemistry")
        #expect(f.store.drafts().isEmpty)
        f.monitor.forgetExpired(draftID)
        #expect(f.monitor.expiredDrafts.isEmpty)
    }

    /// A draft that arrived through iCloud from another iPhone, whose server token can see the build and this
    /// one's can't. Deleting it here would delete it there too, mid-build.
    @Test func aDraftSyncedFromAnotherDeviceIsKeptWhenThisServerDoesNotKnowIt() async throws {
        let f = try fixture()
        f.store.createDraft(for: brief, jobID: "mock-gone")
        f.monitor.followAll()
        try await waitUntil("the build to stop trying") {
            if case .failed = f.monitor.build("mock-gone")?.connection { true } else { false }
        }
        #expect(f.store.drafts().count == 1 && f.monitor.expiredDrafts.isEmpty)
    }

    @Test func retryFromTheFailedStageContinuesUnderTheNewJobID() async throws {
        let f = try fixture()
        let failing = Brief(topic: "Chemistry (fail)", goal: "g")
        let id = try await f.api.startBuild(StartBuildRequest(brief: failing))
        let draft = f.store.createDraft(for: failing, jobID: id)
        f.monitor.follow(id)
        try await waitUntil("the failure") { f.monitor.build(id)?.status == .failed }
        #expect(f.monitor.build(id)?.error?.stage == .writeModule)
        try await f.monitor.retry(draft)
        let retried = try #require(draft.buildJobID)
        #expect(retried != id && f.monitor.build(id) == nil)
        try await waitUntil("the retried build's package") { f.monitor.build(retried)?.package != nil }
    }

    @Test func discardDeletesTheDraftAndCancelsTheBuild() async throws {
        let f = try fixture(stageDuration: .seconds(60))
        let id = try await f.api.startBuild(StartBuildRequest(brief: brief))
        let draft = f.store.createDraft(for: brief, jobID: id)
        f.monitor.follow(id)
        try await waitUntil("the build to start") { f.monitor.build(id)?.status == .running }
        f.monitor.discard(draft)
        #expect(f.store.drafts().isEmpty && f.monitor.build(id) == nil)
        var status: BuildJobStatus?
        for _ in 0..<100 where status != .cancelled {
            status = try? await f.api.job(id).status
            try await Task.sleep(for: .milliseconds(20))
        }
        #expect(status == .cancelled, "DELETE /v1/builds/{id} was sent")
    }
}
