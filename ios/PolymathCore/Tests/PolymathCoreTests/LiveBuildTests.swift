import Foundation
import Testing
@testable import PolymathCore

/// A whole course build through the app's real client against a mock-mode backend (api-mock, FakeProvider):
/// start, stream events, resume with Last-Event-ID, fetch and decode the package, delete. Runs only when asked:
///   POLYMATH_IT_URL=http://192.168.254.39:8001 POLYMATH_IT_TOKEN=pm_… POLYMATH_IT_BUILD=1 swift test
@Suite(.enabled(if: ProcessInfo.processInfo.environment["POLYMATH_IT_BUILD"] != nil))
struct LiveBuildTests {
    @Test func aBuildRunsEndToEndAgainstTheServer() async throws {
        let env = ProcessInfo.processInfo.environment
        let creds = ServerCredentials(address: try ServerAddress(env["POLYMATH_IT_URL"] ?? ""),
                                      token: env["POLYMATH_IT_TOKEN"] ?? "")
        let api = LiveAPIClient(credentials: { creds })
        let brief = Brief(topic: "Beginner Latin", scope: "First declension to simple sentences",
                          goal: "Read Caesar", formats: [.read, .practice])
        let id = try await api.startBuild(StartBuildRequest(brief: brief))
        #expect(id.hasPrefix("j_"))

        var events: [BuildEvent] = []
        for try await event in LiveEventStreamClient(credentials: { creds }).buildEvents(id, lastEventID: nil) {
            events.append(event)
            if case .done = event { break }
        }
        guard case .done(let done, let doneID) = events.last else { Issue.record("no done event"); return }
        #expect(done.status == .succeeded)
        let stages = Set(events.compactMap { if case .stage(let e, _) = $0 { e.stage } else { nil } })
        #expect(stages == Set(StageName.allCases))

        // Reconnecting after event 5 replays only what came later.
        var replayed: [String] = []
        for try await event in LiveEventStreamClient(credentials: { creds }).buildEvents(id, lastEventID: "5") {
            if case .stage(_, let eid) = event, let eid { replayed.append(eid) }
            if case .done(_, let eid) = event { replayed.append(eid ?? ""); break }
        }
        #expect(replayed.first.flatMap(Int.init) == 6 && replayed.last == doneID)

        let job = try await api.job(id)
        #expect(job.status == .succeeded && job.progress == 1)
        let package = try await api.package(for: id)
        #expect(package.modules.count >= 4)
        #expect(package.modules[0].lessons.allSatisfy { $0.bodyMarkdown != nil })
        #expect(package.modules[0].gateQuiz != nil)
        try await api.cancelBuild(id)
        await #expect(throws: APIError.jobNotFound) { _ = try await api.job(id) }
    }
}
