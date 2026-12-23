import Foundation
import Testing
@testable import PolymathCore

private func client(_ handler: @escaping StubURLProtocol.Handler) throws -> LiveAPIClient {
    let creds = ServerCredentials(address: try ServerAddress("https://api.test"), token: "pm_secret")
    return LiveAPIClient(credentials: { creds }, session: StubURLProtocol.session(handler), clientVersion: "1.2.3")
}

private func json(_ data: Data?) throws -> [String: Any] {
    let body = try #require(data)
    return try #require(try JSONSerialization.jsonObject(with: body) as? [String: Any])
}

/// URLProtocol sees uploads as a stream, not `httpBody`.
private func body(_ request: URLRequest) -> Data? {
    if let body = request.httpBody { return body }
    guard let stream = request.httpBodyStream else { return nil }
    stream.open()
    defer { stream.close() }
    var data = Data()
    var buffer = [UInt8](repeating: 0, count: 4096)
    while stream.hasBytesAvailable {
        let n = stream.read(&buffer, maxLength: buffer.count)
        if n <= 0 { break }
        data.append(buffer, count: n)
    }
    return data
}

private let jobJSON = Data("""
{"id":"j_8f2","kind":"build","status":"needs_input","stage":"outline","progress":0.5,
 "stages":[{"name":"brief","label":"Reading your brief","status":"done"},
           {"name":"curriculum_map","label":"Mapping what to learn","status":"done"},
           {"name":"discover_sources","label":"Searching open textbooks, videos and papers","status":"done"},
           {"name":"verify_rank","label":"Checking and ranking sources","status":"warning","message":"2 videos unavailable; replaced"},
           {"name":"outline","label":"Outlining modules and lessons","status":"running"},
           {"name":"write_module","label":"Writing module 1"},
           {"name":"critic","label":"Reviewing the draft","status":"pending"},
           {"name":"package","label":"Packaging the course","status":"pending","message":null}],
 "queuePosition":null,
 "error":{"type":"budget_exceeded","title":"Build would exceed its token budget","detail":null,"stage":"outline"},
 "createdAt":"2026-12-23T10:00:00.123456Z","updatedAt":"2026-12-23T11:30:05+01:00"}
""".utf8)

@Suite struct BuilderAPITests {
    @Test func intakeTurnSendsTheConversationInCamelCase() async throws {
        let api = try client { request in
            #expect(request.httpMethod == "POST")
            #expect(request.url?.path() == "/v1/intake/turn")
            #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
            #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer pm_secret")
            let sent = try json(body(request))
            let messages = try #require(sent["messages"] as? [[String: Any]])
            #expect(messages.first?["role"] as? String == "user")
            #expect(messages.first?["text"] as? String == "Organic chemistry")
            let brief = try #require(sent["brief"] as? [String: Any])
            #expect(brief["dailyMinutes"] as? Int == 20)
            #expect(brief["targetDate"] as? String == "2027-06-30")
            #expect(brief["bookBudget"] as? String == "free_only")
            #expect(brief["topic"] == nil, "unset fields are left out")
            // A reply with only the required field: the rest take their defaults.
            return (200, Data(#"{"message":"Why do you want to learn it?","briefPatch":{"topic":"Organic chemistry","level":"beginner"}}"#.utf8))
        }
        let draft = BriefDraft(dailyMinutes: 20, targetDate: CalendarDate(year: 2027, month: 6, day: 30), bookBudget: .freeOnly)
        let turn = try await api.intakeTurn(IntakeRequest(messages: [ChatMessage(role: .user, text: "Organic chemistry")],
                                                          brief: draft))
        #expect(turn.message == "Why do you want to learn it?")
        #expect(turn.suggestedReplies.isEmpty && !turn.done && !turn.offerPlacement)
        #expect(turn.briefPatch == BriefDraft(topic: "Organic chemistry", level: .beginner))
    }

    @Test func startBuildPostsTheBriefAndReturnsTheJobID() async throws {
        let api = try client { request in
            #expect(request.httpMethod == "POST")
            #expect(request.url?.path() == "/v1/builds")
            let sent = try json(body(request))
            let brief = try #require(sent["brief"] as? [String: Any])
            #expect(brief["topic"] as? String == "Film photography")
            #expect(brief["formats"] as? [String] == ["read", "practice"])
            #expect(brief["placement"] as? [String: Any] != nil)
            #expect((brief["placement"] as? [String: Any])?["knownObjectiveIds"] as? [String] == ["o1"])
            #expect(sent["provider"] as? String == "anthropic")
            return (202, Data(#"{"jobId":"j_8f2"}"#.utf8))
        }
        let brief = Brief(topic: "Film photography", goal: "Shoot a roll", placement: PlacementResult(score: 0.6, knownObjectiveIDs: ["o1"]),
                          formats: [.read, .practice])
        #expect(try await api.startBuild(StartBuildRequest(brief: brief, provider: "anthropic")) == "j_8f2")
    }

    @Test func jobDecodesStagesStatusAndTimestamps() async throws {
        let api = try client { request in
            #expect(request.httpMethod == "GET")
            #expect(request.url?.path() == "/v1/builds/j_8f2")
            return (200, jobJSON)
        }
        let job = try await api.job("j_8f2")
        #expect(job.status == .needsInput && job.status.isSettled)
        #expect(job.stage == .outline)
        #expect(job.stages.map(\.name) == StageName.allCases)
        #expect(job.stages[3].status == .warning && job.stages[3].message == "2 videos unavailable; replaced")
        #expect(job.stages[5].status == .pending, "a missing status is pending")
        #expect(job.error?.type == "budget_exceeded" && job.error?.stage == .outline)
        #expect(abs(job.createdAt.timeIntervalSince1970 - 1_798_020_000.123) < 0.001)
        #expect(job.updatedAt.timeIntervalSince1970 == 1_798_021_805)
    }

    @Test func placementPackageCancelAndRetryUseTheirEndpoints() async throws {
        let sample = try Data(contentsOf: sampleCourseURL)
        let quiz = Data(#"{"id":"p","kind":"placement","passThreshold":0.8,"questions":[{"id":"q1","type":"mcq","prompt":"?","options":["a","b"],"answer":"a","explanation":"","objectiveId":"o1"}]}"#.utf8)
        let api = try client { request in
            switch (request.httpMethod ?? "", request.url?.path() ?? "") {
            case ("POST", "/v1/placement"): return (200, quiz)
            case ("GET", "/v1/builds/j_8f2/package"): return (200, sample)
            case ("DELETE", "/v1/builds/j_8f2"): return (204, Data())
            case ("POST", "/v1/builds/j_8f2/retry"): return (202, Data(#"{"jobId":"j_9a1"}"#.utf8))
            default: return (404, Data(#"{"type":"not_found","title":"Not found","status":404}"#.utf8))
            }
        }
        let placement = try await api.placement(PlacementRequest(brief: BriefDraft(topic: "Chemistry")))
        #expect(placement.kind == .placement && placement.questions.count == 1)
        let package = try await api.package(for: "j_8f2")
        #expect(package.course.title == "Intro Chemistry")
        try await api.cancelBuild("j_8f2")
        #expect(try await api.retryBuild("j_8f2") == "j_9a1")
    }

    @Test func unsupportedPackageVersionAsksForAnUpdate() async throws {
        var package = try JSONSerialization.jsonObject(with: Data(contentsOf: sampleCourseURL)) as! [String: Any]
        package["schemaVersion"] = 99
        let data = try JSONSerialization.data(withJSONObject: package)
        let api = try client { _ in (200, data) }
        await #expect(throws: APIError.clientOutdated(nil)) { try await api.package(for: "j_8f2") }
    }

    @Test func unsafeJobIDsAreRejectedBeforeAnyRequest() async throws {
        let api = try client { request in
            Issue.record("unexpected request to \(request.url?.absoluteString ?? "")")
            return (200, Data())
        }
        for id in ["", "..", "a/b", "../v1/admin", "j?x=1", "j 1"] {
            await #expect(throws: APIError.jobNotFound) { try await api.job(id) }
        }
    }

    private static func problem(_ type: String, _ status: Int, detail: String? = nil) -> Data {
        var body: [String: Any] = ["type": type, "title": "Title", "status": status]
        if let detail { body["detail"] = detail }
        if type == "invalid_brief" {
            body["errors"] = [["loc": ["body", "brief", "dailyMinutes"], "msg": "must be at least 5"],
                              ["loc": ["body", "brief", "formats", 0], "msg": "unknown format"]]
        }
        return try! JSONSerialization.data(withJSONObject: body)
    }

    @Test(arguments: [
        ("topic_declined", 422), ("capability_missing", 422), ("budget_exceeded", 409), ("job_not_found", 404),
        ("provider_unavailable", 503), ("stage_failed", 500), ("invalid_brief", 422),
    ])
    func mapsBuilderProblemTypes(type: String, status: Int) async throws {
        let api = try client { _ in (status, Self.problem(type, status, detail: "Why")) }
        do {
            _ = try await api.startBuild(StartBuildRequest(brief: Brief(topic: "x")))
            Issue.record("expected an error")
        } catch {
            switch (type, error) {
            case ("topic_declined", .topicDeclined(let p)): #expect(p.detail == "Why")
            case ("capability_missing", .capabilityMissing(let p)): #expect(p.status == 422)
            case ("budget_exceeded", .budgetExceeded(let p)): #expect(p.status == 409)
            case ("job_not_found", .jobNotFound): break
            case ("provider_unavailable", .providerUnavailable(let p)): #expect(p.status == 503)
            case ("stage_failed", .stageFailed(let p)): #expect(p.status == 500)
            case ("invalid_brief", .invalidBrief(let p)):
                #expect(p.errors?.map(\.field) == ["dailyMinutes", "formats"])
                #expect(p.errors?.first?.msg == "must be at least 5")
            default: Issue.record("\(type) mapped to \(error)")
            }
            #expect(!ConnectionFailure.api(error).message.isEmpty)
        }
    }

    @Test func malformedFieldErrorsDontHideTheProblem() throws {
        let data = Data(#"{"type":"invalid_brief","title":"t","status":422,"errors":"oops"}"#.utf8)
        let problem = try JSONDecoder().decode(Problem.self, from: data)
        #expect(problem.type == "invalid_brief" && problem.errors == nil)
    }
}

@Suite struct BuilderDTOTests {
    @Test func calendarDatesRoundTripAsYearMonthDay() throws {
        let date = try #require(CalendarDate("2027-02-28"))
        #expect(String(decoding: try JSONEncoder().encode(date), as: UTF8.self) == #""2027-02-28""#)
        #expect(try JSONDecoder().decode(CalendarDate.self, from: Data(#""2027-02-28""#.utf8)) == date)
        for bad in ["2027-02-30", "2027-2-28", "27-02-28", "2027-13-01", "2027-02-28T00:00:00Z", ""] {
            #expect(CalendarDate(bad) == nil, "\(bad)")
        }
        #expect(throws: DecodingError.self) { try JSONDecoder().decode(CalendarDate.self, from: Data(#""soon""#.utf8)) }
        let utc = TimeZone(identifier: "UTC")!
        #expect(CalendarDate(date.date(timeZone: utc), timeZone: utc) == date)
        #expect(CalendarDate(year: 2027, month: 1, day: 1)! < date)
    }

    @Test func timestampsInEveryFormPydanticWrites() throws {
        let base = 1_798_020_000.0  // 2026-12-23T10:00:00Z
        #expect(ISOTimestamp.parse("2026-12-23T10:00:00Z")?.timeIntervalSince1970 == base)
        #expect(ISOTimestamp.parse("2026-12-23T10:00:00")?.timeIntervalSince1970 == base, "no zone means UTC")
        #expect(ISOTimestamp.parse("2026-12-23T11:00:00+01:00")?.timeIntervalSince1970 == base)
        #expect(abs((ISOTimestamp.parse("2026-12-23T10:00:00.5Z")?.timeIntervalSince1970 ?? 0) - base - 0.5) < 0.001)
        #expect(abs((ISOTimestamp.parse("2026-12-23T10:00:00.123456+00:00")?.timeIntervalSince1970 ?? 0) - base - 0.123) < 0.001)
        #expect(ISOTimestamp.parse("yesterday") == nil)
    }

    @Test func briefFromADraftFillsDefaultsAndEncodesOnlyWhatsSet() throws {
        let brief = Brief(draft: BriefDraft(topic: "Latin", goal: "Read Caesar", dailyMinutes: 500, formats: []))
        #expect(brief.dailyMinutes == 240)
        #expect(brief.formats == [.read, .watch, .practice])
        #expect(brief.level == .beginner && brief.bookBudget == .freeOnly && brief.language == "en")
        let sent = try JSONSerialization.jsonObject(with: JSONEncoder().encode(brief)) as! [String: Any]
        #expect(sent["reason"] == nil && sent["targetDate"] == nil)
        #expect(Set(sent.keys) == ["topic", "scope", "goal", "level", "priorKnowledge", "dailyMinutes", "formats",
                                   "bookBudget", "language"])
        // The server's own defaults decode too.
        let decoded = try JSONDecoder().decode(Brief.self, from: Data(
            #"{"topic":"Latin","scope":"","goal":"g","level":"advanced","dailyMinutes":30,"formats":["read"],"targetDate":"2027-06-30"}"#.utf8))
        #expect(decoded.language == "en" && decoded.priorKnowledge.isEmpty && decoded.targetDate?.month == 6)
    }

    @Test func draftsMergeAndListWhatsMissing() {
        let draft = BriefDraft(topic: "Latin").merged(BriefDraft(goal: "Read Caesar", level: .beginner))
        #expect(draft.topic == "Latin" && draft.goal == "Read Caesar" && draft.level == .beginner)
        #expect(draft.missing == ["dailyMinutes", "formats", "scope"])
        #expect(BriefDraft().missing == ["topic", "goal", "level", "dailyMinutes", "formats", "scope"])
    }

    @Test func courseEstimates() {
        #expect(CourseEstimate.days(hours: 4, dailyMinutes: 20) == 12)
        #expect(CourseEstimate.weeks(hours: 4, dailyMinutes: 20) == 2)
        #expect(CourseEstimate.weeks(hours: 40, dailyMinutes: 30) == 12)
        #expect(CourseEstimate.weeks(hours: 0.5, dailyMinutes: 60) == 1)
        #expect(CourseEstimate.weeks(hours: 0, dailyMinutes: 20) == 0)
    }
}
