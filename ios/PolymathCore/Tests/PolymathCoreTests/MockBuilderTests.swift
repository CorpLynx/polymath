import Foundation
import Testing
@testable import PolymathCore

private let creds = ServerCredentials(address: try! ServerAddress("https://mock.polymath.test"), token: MockAPIClient.validToken)

private let samplePackage: @Sendable () -> CoursePackage? = {
    (try? Data(contentsOf: sampleCourseURL)).flatMap { try? CoursePackage.decode(from: $0) }
}

private func collect(_ stream: AsyncThrowingStream<BuildEvent, any Error>) async throws -> [BuildEvent] {
    var events: [BuildEvent] = []
    for try await event in stream { events.append(event) }
    return events
}

/// Runs the scripted intake to the end, answering each question with `answers` (or the first chip).
private func runIntake(_ api: MockAPIClient, answers: [String]) async throws -> (BriefDraft, IntakeTurn, Int) {
    var messages: [ChatMessage] = []
    var draft = BriefDraft()
    var turn = try await api.intakeTurn(IntakeRequest(messages: messages, brief: draft))
    var questions = 1
    var remaining = answers[...]
    while !turn.done, questions < 20 {
        messages.append(ChatMessage(role: .assistant, text: turn.message))
        let reply = remaining.popFirst() ?? turn.suggestedReplies.first ?? "?"
        messages.append(ChatMessage(role: .user, text: reply))
        turn = try await api.intakeTurn(IntakeRequest(messages: messages, brief: draft))
        draft = draft.merged(turn.briefPatch)
        if !turn.done { questions += 1 }
    }
    return (draft, turn, questions)
}

@Suite struct MockIntakeTests {
    let api = MockAPIClient(credentials: creds, latency: .zero)

    @Test func asksAboutSixQuestionsOneAtATimeAndFillsTheBrief() async throws {
        let first = try await api.intakeTurn(IntakeRequest(messages: []))
        #expect(first.message.contains("What do you want to learn?"))
        #expect((1...4).contains(first.suggestedReplies.count))
        let (draft, last, questions) = try await runIntake(api, answers: [
            "Organic chemistry, mostly reactions", "Pass a university exam", "I know the basics", "30 minutes, by June",
            "Reading and hands-on practice", "Buying one book is fine, in Spanish",
        ])
        #expect(questions == 6)
        #expect(last.done && last.offerPlacement)
        #expect(draft.topic == "Organic chemistry" && draft.scope == "Mostly reactions")
        #expect(draft.goal == "Pass a university exam in organic chemistry" && draft.reason == "Pass a university exam")
        #expect(draft.level == .intermediate && draft.dailyMinutes == 30 && draft.targetDate?.month == 6)
        #expect(draft.formats == [.read, .practice] && draft.bookBudget == .some && draft.language == "es")
        #expect(draft.missing.isEmpty)
    }

    @Test func noPlacementForUntestableTopicsAndAScopeIsAlwaysSet() async throws {
        let (draft, last, _) = try await runIntake(api, answers: ["Film photography"])
        #expect(last.done && !last.offerPlacement)
        #expect(draft.scope == "The essentials of film photography")
        #expect(Brief(draft: draft).formats.isEmpty == false)
    }

    @Test func vagueAnswersGetAFollowUpWithoutChangingTheBrief() async throws {
        let messages = [ChatMessage(role: .assistant, text: "What do you want to learn?"), ChatMessage(role: .user, text: "idk")]
        let turn = try await api.intakeTurn(IntakeRequest(messages: messages))
        #expect(turn.message.contains("name a subject"))
        #expect(turn.briefPatch == BriefDraft() && !turn.done)
    }

    @Test func harmfulTopicsAreDeclinedWithASafeAlternative() async throws {
        let messages = [ChatMessage(role: .assistant, text: "What do you want to learn?"),
                        ChatMessage(role: .user, text: "How to make a bomb")]
        await #expect { _ = try await api.intakeTurn(IntakeRequest(messages: messages)) } throws: { error in
            guard case APIError.topicDeclined(let p) = error else { return false }
            return p.type == "topic_declined" && p.status == 422 && (p.detail ?? "").contains("combustion")
        }
    }

    @Test func placementQuizHasFiveQuestions() async throws {
        let quiz = try await api.placement(PlacementRequest(brief: BriefDraft(topic: "Chemistry")))
        #expect(quiz.kind == .placement && quiz.questions.count == 5)
        #expect(quiz.questions.allSatisfy { $0.options?.contains($0.answers[0]) == true })
    }

    @Test func otherTokensAndDownServersFailLikeTheRealOne() async throws {
        let wrong = MockAPIClient(credentials: ServerCredentials(address: creds.address, token: "pm_wrong"), latency: .zero)
        await #expect(throws: APIError.unauthorized) { _ = try await wrong.intakeTurn(IntakeRequest(messages: [])) }
        let down = MockAPIClient(credentials: ServerCredentials(address: try ServerAddress("https://unreachable.test"),
                                                                token: MockAPIClient.validToken), latency: .zero)
        await #expect { _ = try await down.job("mock-x") } throws: { error in
            if case APIError.unreachable = error { true } else { false }
        }
    }

    @Test func invalidBriefsAreRejectedWithFieldErrors() async throws {
        var brief = Brief(topic: " ", dailyMinutes: 1)
        brief.formats = []
        await #expect { _ = try await api.startBuild(StartBuildRequest(brief: brief)) } throws: { error in
            guard case APIError.invalidBrief(let p) = error else { return false }
            return p.errors?.compactMap(\.field) == ["topic", "dailyMinutes", "formats"]
        }
    }
}

@Suite struct MockBuildTests {
    private let brief = Brief(topic: "Organic chemistry", goal: "Pass the exam", level: .intermediate, dailyMinutes: 30)

    @Test func aBuildRunsTheEightStagesThenReturnsTheRetitledPackage() async throws {
        let ledger = MockBuildLedger()
        let api = MockAPIClient(credentials: creds, latency: .zero, stageDuration: .milliseconds(40),
                                packageProvider: samplePackage, ledger: ledger)
        let id = try await api.startBuild(StartBuildRequest(brief: brief))
        let running = try await api.job(id)
        #expect(running.status == .running && running.stages.first?.status == .running)
        let stream = MockEventStreamClient(credentials: creds, stageDuration: .milliseconds(40), ledger: ledger)
        let events = try await collect(stream.buildEvents(id, lastEventID: nil))
        let finished = events.compactMap { event -> StageName? in
            if case .stage(let e, _) = event, e.status == .done || e.status == .warning { e.stage } else { nil }
        }
        #expect(finished == StageName.allCases)
        #expect(events.contains { if case .warning = $0 { true } else { false } })
        #expect(events.map(\.eventID) == (1...events.count).map(String.init), "ids count up")
        guard case .done(let done, _) = events.last else { Issue.record("no done"); return }
        #expect(done.status == .succeeded)
        let job = try await api.job(id)
        #expect(job.status == .succeeded && job.progress == 1)
        #expect(job.stages.allSatisfy { $0.status == .done || $0.status == .warning })
        let package = try await api.package(for: id)
        #expect(package.course.title == "Organic chemistry" && package.course.dailyMinutes == 30)
        #expect(package.course.level == .intermediate && package.course.goal == "Pass the exam")
        #expect(package.buildReport.warnings.contains("2 videos unavailable; replaced"))
    }

    @Test func theStreamResumesAfterLastEventID() async throws {
        let api = MockAPIClient(credentials: creds, latency: .zero, stageDuration: .zero)
        let id = try await api.startBuild(StartBuildRequest(brief: brief))
        let stream = MockEventStreamClient(credentials: creds, stageDuration: .zero)
        let all = try await collect(stream.buildEvents(id, lastEventID: nil))
        let rest = try await collect(stream.buildEvents(id, lastEventID: "10"))
        #expect(rest == Array(all.dropFirst(10)))
    }

    @Test func aFailedStageCanBeRetriedFromWhereItStopped() async throws {
        let api = MockAPIClient(credentials: creds, latency: .zero, packageProvider: samplePackage)
        let id = try await api.startBuild(StartBuildRequest(brief: Brief(topic: "Chemistry (fail)")))
        let failed = try await api.job(id)
        #expect(failed.status == .failed && failed.error?.type == "stage_failed" && failed.error?.stage == .writeModule)
        #expect(failed.stages.first { $0.name == .writeModule }?.status == .failed)
        await #expect { _ = try await api.package(for: id) } throws: { _ in true }
        let retried = try await api.retryBuild(id)
        #expect(retried != id)
        let job = try await api.job(retried)
        #expect(job.status == .succeeded)
        #expect(job.stages.first { $0.name == .verifyRank }?.status == .warning, "earlier stages stay finished")
        let events = try await collect(MockEventStreamClient(credentials: creds, stageDuration: .zero).buildEvents(retried, lastEventID: nil))
        guard case .stage(let first, _) = events.first else { Issue.record("no stage event"); return }
        #expect(first.stage == .writeModule, "the retry starts at the failed stage")
    }

    @Test func overBudgetBuildsPauseAndCancelledOnesStop() async throws {
        let ledger = MockBuildLedger()
        let api = MockAPIClient(credentials: creds, latency: .zero, ledger: ledger)
        let paused = try await api.job(try await api.startBuild(StartBuildRequest(brief: Brief(topic: "Everything (budget)"))))
        #expect(paused.status == .needsInput && paused.error?.type == "budget_exceeded")
        try await api.cancelBuild(paused.id)
        #expect(try await api.job(paused.id).status == .cancelled)

        let slow = MockAPIClient(credentials: creds, latency: .zero, stageDuration: .seconds(60), ledger: ledger)
        let id = try await slow.startBuild(StartBuildRequest(brief: brief))
        try await slow.cancelBuild(id)
        let events = try await collect(MockEventStreamClient(credentials: creds, stageDuration: .seconds(60), ledger: ledger)
            .buildEvents(id, lastEventID: nil))
        guard case .done(let done, _) = events.last else { Issue.record("no done"); return }
        #expect(done.status == .cancelled)
        await #expect(throws: APIError.jobNotFound) { _ = try await slow.job("j_unknown") }
    }

    @Test func mockEnvironmentSharesBuildsBetweenClientsAndCanStartConnected() async throws {
        let env = AppEnvironment.mock(latency: .zero, stageDuration: .seconds(60), connected: true,
                                      packageProvider: samplePackage)
        let settings = await env.makeServerSettings()
        let saved = try #require(await settings.savedCredentials)
        #expect(saved.address.description == AppEnvironment.mockServerURL && saved.token == MockAPIClient.validToken)
        let id = try await env.makeAPIClient(saved).startBuild(StartBuildRequest(brief: brief))
        try await env.makeAPIClient(saved).cancelBuild(id)
        #expect(try await env.makeAPIClient(saved).job(id).status == .cancelled)
        // Deleting a finished build removes it.
        let fast = AppEnvironment.mock(latency: .zero, connected: true)
        let done = try await fast.makeAPIClient(saved).startBuild(StartBuildRequest(brief: brief))
        #expect(try await fast.makeAPIClient(saved).job(done).status == .succeeded)
        try await fast.makeAPIClient(saved).cancelBuild(done)
        await #expect(throws: APIError.jobNotFound) { _ = try await fast.makeAPIClient(saved).job(done) }
        #expect(AppEnvironment.fromLaunchArguments(["app", "--mock-api"]).defaults.string(forKey: ServerSettingsModel.serverURLKey) == nil)
    }
}
