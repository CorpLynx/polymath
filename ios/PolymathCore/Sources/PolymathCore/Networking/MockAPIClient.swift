import Foundation
import Synchronization

/// Offline stand-in for the backend, used by previews, UI tests and the app's `--mock-api` launch mode.
///
/// `validToken` connects and lists Claude. Any other token is rejected as unauthorized. A host containing
/// "unreachable" fails as if the server were down.
///
/// The course builder is scripted (`MockIntake`): about six questions, one at a time, with reply chips; harmful
/// topics are declined; chemistry-like topics get a placement offer. A build runs the eight stages one after
/// another, `stageDuration` each, and its package is `packageProvider()` retitled after the brief's topic. Mock
/// job IDs encode the build itself, so a build survives an app relaunch like a real one. Two topic markers make
/// the failure paths reachable: "(fail)" fails the write_module stage (Retry resumes from it), "(budget)" pauses
/// the build at outline over budget.
public struct MockAPIClient: APIClient {
    public static let validToken = "pm_demo"

    public var credentials: ServerCredentials
    public var latency: Duration
    /// How long each build stage runs. Zero (the default when `latency` is zero) finishes a build at once.
    public var stageDuration: Duration
    public var packageProvider: @Sendable () -> CoursePackage?
    public var ledger: MockBuildLedger

    public init(credentials: ServerCredentials, latency: Duration = .milliseconds(300), stageDuration: Duration? = nil,
                packageProvider: @escaping @Sendable () -> CoursePackage? = { nil },
                ledger: MockBuildLedger = MockBuildLedger()) {
        self.credentials = credentials
        self.latency = latency
        self.stageDuration = stageDuration ?? (latency == .zero ? .zero : .seconds(1))
        self.packageProvider = packageProvider
        self.ledger = ledger
    }

    public func health() async throws(APIError) {
        try? await Task.sleep(for: latency)
        if credentials.address.url.host()?.contains("unreachable") == true {
            throw .unreachable(String(localized: "The server refused the connection.", bundle: .module))
        }
    }

    public func providers() async throws(APIError) -> [ProviderInfo] {
        guard credentials.token == Self.validToken else { throw .unauthorized }
        return [.sampleClaude]
    }

    // MARK: Course builder

    public func intakeTurn(_ request: IntakeRequest) async throws(APIError) -> IntakeTurn {
        try await checkServer()
        return try MockIntake.turn(request)
    }

    public func placement(_ request: PlacementRequest) async throws(APIError) -> QuizDTO {
        try await checkServer()
        return MockIntake.placementQuiz(for: request.brief)
    }

    public func startBuild(_ request: StartBuildRequest) async throws(APIError) -> JobID {
        try await checkServer()
        let brief = request.brief
        var problems: [FieldProblem] = []
        if brief.topic.trimmingCharacters(in: .whitespaces).isEmpty {
            problems.append(FieldProblem(loc: ["brief", "topic"], msg: "Enter what the course is about."))
        }
        if !Brief.dailyMinutesRange.contains(brief.dailyMinutes) {
            problems.append(FieldProblem(loc: ["brief", "dailyMinutes"], msg: "Choose 5 to 240 minutes a day."))
        }
        if brief.formats.isEmpty {
            problems.append(FieldProblem(loc: ["brief", "formats"], msg: "Choose at least one format."))
        }
        guard problems.isEmpty else {
            throw .invalidBrief(Problem(type: "invalid_brief", title: "The brief has invalid fields", status: 422,
                                        errors: problems))
        }
        return MockJob(brief: brief, start: .now).id
    }

    public func job(_ id: JobID) async throws(APIError) -> JobDTO {
        try await checkServer()
        guard let job = MockJob(id: id) else { throw .jobNotFound }
        let timeline = MockTimeline(job: job, id: id, stageDuration: stageDuration)
        let cancelledAt = ledger.cancelledAt(id)
        // DELETE cancels a build that's still going and deletes a finished one.
        if let cancelledAt, [.succeeded, .failed].contains(timeline.state(at: cancelledAt, cancelledAt: nil).status) {
            throw .jobNotFound
        }
        return timeline.state(at: .now, cancelledAt: cancelledAt)
    }

    public func package(for id: JobID) async throws(APIError) -> CoursePackage {
        let state = try await job(id)
        guard state.status == .succeeded, let job = MockJob(id: id) else {
            throw .server(Problem(type: "invalid_request", title: "The build hasn't finished", status: 409))
        }
        guard var package = packageProvider() else {
            throw .server(Problem(type: "internal_error", title: "Something went wrong on the server", status: 500))
        }
        package.course.title = MockIntake.displayTitle(job.topic)
        package.course.subject = job.topic
        if !job.goal.isEmpty { package.course.goal = job.goal }
        package.course.level = job.level
        package.course.dailyMinutes = job.minutes
        package.buildReport.warnings.append(MockTimeline.warningMessage)
        return package
    }

    public func cancelBuild(_ id: JobID) async throws(APIError) {
        try await checkServer()
        guard MockJob(id: id) != nil else { throw .jobNotFound }
        ledger.cancel(id)
    }

    public func retryBuild(_ id: JobID) async throws(APIError) -> JobID {
        let state = try await job(id)
        guard state.status == .failed, let job = MockJob(id: id),
              let failed = state.stages.firstIndex(where: { $0.status == .failed })
        else {
            throw .server(Problem(type: "invalid_request", title: "Only a failed build can be retried", status: 409))
        }
        return job.retried(from: failed, at: .now).id
    }

    private func checkServer() async throws(APIError) {
        try? await Task.sleep(for: latency)
        if credentials.address.url.host()?.contains("unreachable") == true {
            throw .unreachable(String(localized: "The server refused the connection.", bundle: .module))
        }
        guard credentials.token == Self.validToken else { throw .unauthorized }
    }
}

/// What mock clients share beyond the job ID itself: which builds were cancelled, and when.
public final class MockBuildLedger: Sendable {
    private let cancelled = Mutex<[JobID: Date]>([:])

    public init() {}

    public func cancel(_ id: JobID, at date: Date = .now) {
        cancelled.withLock { if $0[id] == nil { $0[id] = date } }
    }

    public func cancelledAt(_ id: JobID) -> Date? { cancelled.withLock { $0[id] } }
}

/// Mock build events, replayed on the same timeline `MockAPIClient.job` reports.
public struct MockEventStreamClient: EventStreamClient {
    public var credentials: ServerCredentials
    public var stageDuration: Duration
    public var ledger: MockBuildLedger

    public init(credentials: ServerCredentials, stageDuration: Duration = .seconds(1),
                ledger: MockBuildLedger = MockBuildLedger()) {
        self.credentials = credentials
        self.stageDuration = stageDuration
        self.ledger = ledger
    }

    public func buildEvents(_ id: JobID, lastEventID: String?) -> AsyncThrowingStream<BuildEvent, any Error> {
        let credentials = credentials, stageDuration = stageDuration, ledger = ledger
        return AsyncThrowingStream { continuation in
            let task = Task {
                if credentials.address.url.host()?.contains("unreachable") == true {
                    continuation.finish(throwing: APIError.unreachable(
                        String(localized: "The server refused the connection.", bundle: .module)))
                    return
                }
                guard credentials.token == MockAPIClient.validToken else {
                    continuation.finish(throwing: APIError.unauthorized)
                    return
                }
                guard let job = MockJob(id: id) else {
                    continuation.finish(throwing: APIError.jobNotFound)
                    return
                }
                let timeline = MockTimeline(job: job, id: id, stageDuration: stageDuration)
                let after = Int(lastEventID ?? "") ?? 0
                let cancelled = BuildEvent.done(DoneEvent(jobID: id, status: .cancelled),
                                                id: String(timeline.entries.count + 1))
                for (index, entry) in timeline.entries.enumerated() where index + 1 > after {
                    // Wait for the event in short steps, so a cancel shows up promptly.
                    while entry.at > .now {
                        if ledger.cancelledAt(id) != nil {
                            continuation.yield(cancelled)
                            continuation.finish()
                            return
                        }
                        let wait = min(entry.at.timeIntervalSinceNow, 0.25)
                        do { try await Task.sleep(for: .seconds(max(wait, 0))) } catch {
                            continuation.finish()
                            return
                        }
                    }
                    if let cancelledAt = ledger.cancelledAt(id), cancelledAt <= entry.at {
                        continuation.yield(cancelled)
                        break
                    }
                    continuation.yield(entry.event)
                }
                continuation.finish()
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }
}

extension ProviderInfo {
    public static let sampleClaude = ProviderInfo(
        name: "anthropic",
        displayName: "Claude",
        isDefault: true,
        models: ["planner": "claude-sonnet-5-5", "writer": "claude-sonnet-5-5",
                 "fast": "claude-haiku-5-5", "vision": "claude-sonnet-5-5"],
        capabilities: ProviderCapabilities(vision: true, webSearch: true, jsonSchema: true, tools: true,
                                           streaming: true, maxContext: 200_000)
    )
}
