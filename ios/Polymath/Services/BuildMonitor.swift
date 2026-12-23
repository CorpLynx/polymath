import Foundation
import Observation
import PolymathCore
import PolymathData
import UIKit

/// Follows every build in flight: fetches the job, then streams its events (resuming with Last-Event-ID), and
/// fetches the package once it succeeds. There's one monitor for the app, so the progress screen, the Drafts
/// grid and the background check share one connection per build.
///
/// A build in flight is a draft Course holding the job ID (Store+Builder), so it survives relaunches; the stage
/// states here are only a cache of the server's, rebuilt from GET /v1/builds/{id} whenever a build is followed.
@MainActor @Observable
final class BuildMonitor {
    struct Build: Equatable {
        enum Connection: Equatable {
            case idle, connecting, live
            /// A transient failure; it tries again by itself.
            case reconnecting(String)
            /// Stopped trying; the screen offers Retry.
            case failed(String)
            case notConfigured
        }

        var jobID: JobID
        /// nil until the job has been fetched once.
        var status: BuildJobStatus?
        var stages: [StageState] = StageState.initial
        var progress: Double = 0
        var warnings: [String] = []
        var error: JobError?
        var queuePosition: Int?
        var lastEventID: String?
        var connection: Connection = .idle
        var package: CoursePackage?
        var packageFailure: String?

        var isInFlight: Bool { !(status?.isSettled ?? false) }
        var currentStage: StageState? { stages.first { $0.status == .running } }
    }

    private(set) var builds: [JobID: Build] = [:]
    /// Drafts removed because the server no longer had their build, with their titles, so the screen can say why.
    private(set) var expiredDrafts: [UUID: String] = [:]

    /// The task following each build, with a token so a finished task never clears its replacement.
    private var tasks: [JobID: (token: UUID, task: Task<Void, Never>)] = [:]
    private let environment: AppEnvironment
    private let credentials: @MainActor () -> ServerCredentials?
    private let store: Store
    private var isInBackground = false
    private var backgroundTask: UIBackgroundTaskIdentifier = .invalid

    init(environment: AppEnvironment, credentials: @escaping @MainActor () -> ServerCredentials?, store: Store) {
        self.environment = environment
        self.credentials = credentials
        self.store = store
    }

    func build(_ jobID: JobID?) -> Build? { jobID.flatMap { builds[$0] } }

    // MARK: Following

    /// Starts following a build unless it's already followed or finished with its package in hand.
    func follow(_ jobID: JobID) {
        guard tasks[jobID] == nil, !pinned.contains(jobID) else { return }
        if let build = builds[jobID], build.status?.isSettled == true, build.status != .succeeded || build.package != nil {
            return
        }
        if builds[jobID] == nil { builds[jobID] = Build(jobID: jobID) }
        let token = UUID()
        let task = Task { [weak self] in
            await self?.run(jobID)
            self?.finished(jobID, token: token)
        }
        tasks[jobID] = (token, task)
    }

    /// Follows a build this iPhone just started or retried, and remembers that it started it.
    func started(_ jobID: JobID) {
        var ids = environment.defaults.stringArray(forKey: Self.startedHereKey) ?? []
        if !ids.contains(jobID) { ids.append(jobID) }
        environment.defaults.set(Array(ids.suffix(100)), forKey: Self.startedHereKey)
        follow(jobID)
    }

    /// Drafts sync through iCloud, but each device has its own server token, and the server only shows a token
    /// its own builds. So only the device that started a build may delete its draft when the server says it's gone;
    /// otherwise a second iPhone would delete the first one's draft mid-build.
    private static let startedHereKey = "builds.startedHere"

    private func wasStartedHere(_ jobID: JobID) -> Bool {
        environment.defaults.stringArray(forKey: Self.startedHereKey)?.contains(jobID) ?? false
    }

    private func finished(_ jobID: JobID, token: UUID) {
        if tasks[jobID]?.token == token { tasks[jobID] = nil }
    }

    /// Follows every draft's build (on launch and each return to the foreground).
    func followAll() {
        for draft in store.drafts() {
            if let id = draft.buildJobID { follow(id) }
        }
    }

    private func stop(_ jobID: JobID) {
        tasks.removeValue(forKey: jobID)?.task.cancel()
    }

    private func run(_ jobID: JobID) async {
        var failures = 0
        while !Task.isCancelled {
            guard let creds = credentials() else {
                update(jobID) { $0.connection = .notConfigured }
                return
            }
            let api = environment.makeAPIClient(creds)
            do {
                update(jobID) { if $0.connection != .live { $0.connection = .connecting } }
                let job = try await api.job(jobID)
                apply(job)
                if job.status.isSettled {
                    await settle(jobID, api: api)
                    return
                }
                update(jobID) { $0.connection = .live }
                let events = environment.makeEventStream(creds).buildEvents(jobID, lastEventID: builds[jobID]?.lastEventID)
                for try await event in events {
                    apply(event, to: jobID)
                    failures = 0
                }
                // The stream ends after `done`; the next turn fetches the job, which says how it ended.
            } catch is CancellationError {
                return
            } catch APIError.jobNotFound {
                if wasStartedHere(jobID) {
                    expire(jobID)
                } else {
                    update(jobID) {
                        $0.connection = .failed(String(localized: "This build was started on another device. Review it there."))
                    }
                }
                return
            } catch {
                let apiError = error as? APIError ?? .unreachable(String(localized: "The server couldn't be reached."))
                let message = Self.message(for: apiError)
                failures += 1
                guard apiError.isTransient, failures < 4 else {
                    update(jobID) { $0.connection = .failed(message) }
                    return
                }
                update(jobID) { $0.connection = .reconnecting(message) }
                try? await Task.sleep(for: .seconds(2 << failures))  // 4, 8, 16 seconds
            }
        }
    }

    private func apply(_ job: JobDTO) {
        update(job.id) { b in
            b.status = job.status
            b.stages = job.stages
            b.progress = job.progress
            b.error = job.error
            b.queuePosition = job.queuePosition
        }
    }

    private func apply(_ event: BuildEvent, to jobID: JobID) {
        update(jobID) { b in
            if let id = event.eventID { b.lastEventID = id }
            switch event {
            case .stage(let e, _):
                if let i = b.stages.firstIndex(where: { $0.name == e.stage }) {
                    b.stages[i].status = e.status
                    b.stages[i].message = e.message
                }
                b.progress = e.progress
                b.queuePosition = nil
                if !(b.status?.isSettled ?? false) { b.status = .running }
            case .warning(let e, _):
                if !b.warnings.contains(e.message) { b.warnings.append(e.message) }
            case .done(let e, _):
                b.status = e.status
                b.error = e.error
                if e.status == .succeeded { b.progress = 1 }
            }
        }
    }

    private func settle(_ jobID: JobID, api: any APIClient) async {
        update(jobID) { $0.connection = .idle }
        if builds[jobID]?.status == .succeeded, builds[jobID]?.package == nil {
            do {
                let package = try await api.package(for: jobID)
                update(jobID) {
                    $0.package = package
                    $0.packageFailure = nil
                }
            } catch {
                update(jobID) { $0.packageFailure = Self.message(for: error) }
            }
        }
        if let status = builds[jobID]?.status { await tellLearner(jobID, status: status) }
        endBackgroundTaskIfDone()
    }

    /// Removes a draft whose build the server no longer has (expired after 30 days, or deleted).
    private func expire(_ jobID: JobID) {
        builds[jobID] = nil
        guard let draft = store.course(buildJobID: jobID), draft.status == .draft else { return }
        expiredDrafts[draft.id] = draft.title
        store.delete(draft)
    }

    private func update(_ jobID: JobID, _ change: (inout Build) -> Void) {
        var build = builds[jobID] ?? Build(jobID: jobID)
        change(&build)
        if builds[jobID] != build { builds[jobID] = build }
    }

    private static func message(for error: APIError) -> String { ConnectionFailure.api(error).message }

    // MARK: Actions

    /// Retry from this stage: POST /v1/builds/{id}/retry resumes from the last finished stage, under a new job ID.
    func retry(_ draft: Course) async throws(APIError) {
        guard let jobID = draft.buildJobID else { return }
        guard let creds = credentials() else { throw .notConfigured }
        let newID = try await environment.makeAPIClient(creds).retryBuild(jobID)
        stop(jobID)
        let previous = builds.removeValue(forKey: jobID)
        store.updateBuildJob(draft, to: newID)
        var fresh = Build(jobID: newID)
        fresh.stages = previous?.stages ?? StageState.initial
        fresh.warnings = previous?.warnings ?? []
        fresh.status = .queued
        builds[newID] = fresh
        started(newID)
    }

    /// Follows a build again after it stopped trying, or fetches a package that failed to download.
    func reconnect(_ jobID: JobID) {
        stop(jobID)
        update(jobID) {
            $0.connection = .connecting
            $0.packageFailure = nil
        }
        follow(jobID)
    }

    /// Discard: deletes the draft here, then the build on the server (best effort: an unreachable server lets the
    /// build expire by itself).
    func discard(_ draft: Course) {
        let jobID = draft.buildJobID
        store.delete(draft)
        guard let jobID else { return }
        stop(jobID)
        builds[jobID] = nil
        guard let creds = credentials() else { return }
        let api = environment.makeAPIClient(creds)
        Task { try? await api.cancelBuild(jobID) }
    }

    /// Accept: imports the package as an active course and removes the draft.
    func accept(_ draft: Course) throws -> Course? {
        guard let jobID = draft.buildJobID, let package = builds[jobID]?.package else { return nil }
        let course = try store.accept(draft, package: package)
        stop(jobID)
        builds[jobID] = nil
        return course
    }

    func forgetExpired(_ draftID: UUID) { expiredDrafts[draftID] = nil }

    // MARK: Background

    private var hasBuildsInFlight: Bool {
        store.drafts().contains { draft in draft.buildJobID.map { builds[$0]?.isInFlight ?? true } ?? false }
    }

    /// Back in front: follow every build again (the stream may have died while suspended).
    func didBecomeActive() {
        isInBackground = false
        endBackgroundTask()
        followAll()
    }

    /// Leaving: keep the streams going for the few seconds iOS allows, and ask for a background refresh that polls
    /// the builds after that.
    func didEnterBackground() {
        isInBackground = true
        guard hasBuildsInFlight else { return }
        BuildBackground.scheduleRefresh()
        if backgroundTask == .invalid {
            backgroundTask = UIApplication.shared.beginBackgroundTask(withName: "Build progress") { [weak self] in
                self?.endBackgroundTask()
            }
        }
    }

    /// The BGAppRefreshTask: GET /v1/builds/{id} for every draft, tell the learner about any that finished, and
    /// ask for another refresh while some are still running.
    func backgroundRefresh() async {
        guard let creds = credentials() else { return }
        let api = environment.makeAPIClient(creds)
        var running = false
        for jobID in store.drafts().compactMap(\.buildJobID) {
            do {
                let job = try await api.job(jobID)
                apply(job)
                if job.status.isSettled {
                    await tellLearner(jobID, status: job.status)
                } else {
                    running = true
                }
            } catch .jobNotFound {
                continue
            } catch {
                running = true
            }
        }
        if running { BuildBackground.scheduleRefresh() }
    }

    /// Posts the build-finished notification when the app is in the background. Each build's outcome is told once;
    /// one the learner already saw in the app isn't notified later.
    private func tellLearner(_ jobID: JobID, status: BuildJobStatus) async {
        guard status != .cancelled, BuildNotifications.markTold(jobID, defaults: environment.defaults) else { return }
        guard isInBackground || UIApplication.shared.applicationState == .background else { return }
        guard store.profile().buildNotificationsEnabled else { return }
        await BuildNotifications.post(jobID: jobID, title: store.course(buildJobID: jobID)?.title ?? "", status: status)
    }

    private func endBackgroundTaskIfDone() {
        if !hasBuildsInFlight { endBackgroundTask() }
    }

    private func endBackgroundTask() {
        guard backgroundTask != .invalid else { return }
        UIApplication.shared.endBackgroundTask(backgroundTask)
        backgroundTask = .invalid
    }

    // MARK: Previews

    /// Builds set by `preview(_:)`, which are never followed.
    private var pinned: Set<JobID> = []

    /// Puts a build in a given state and keeps it there, without any network (previews).
    func preview(_ build: Build) {
        pinned.insert(build.jobID)
        builds[build.jobID] = build
    }
}
