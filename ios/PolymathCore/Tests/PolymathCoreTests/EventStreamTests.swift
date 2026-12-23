import Foundation
import Synchronization
import Testing
@testable import PolymathCore

/// Counts connections and remembers each request, for the reconnect tests.
private final class Connections: Sendable {
    private let requests = Mutex<[URLRequest]>([])

    /// Records the request and returns its 0-based number.
    func record(_ request: URLRequest) -> Int {
        requests.withLock {
            $0.append(request)
            return $0.count - 1
        }
    }

    var all: [URLRequest] { requests.withLock { $0 } }
}

private let stage1 = #"{"jobId":"j_8f2","stage":"brief","status":"running","progress":0.0}"#
private let stage1Done = #"{"jobId":"j_8f2","stage":"brief","status":"done","progress":0.125}"#
private let done = #"{"jobId":"j_8f2","status":"succeeded"}"#

private func streamClient(idleTimeout: Duration = .seconds(30), maxAttempts: Int = 5,
                          _ handler: @escaping StubURLProtocol.StreamHandler) throws -> LiveEventStreamClient {
    let creds = ServerCredentials(address: try ServerAddress("https://api.test"), token: "pm_secret")
    return LiveEventStreamClient(credentials: { creds }, session: StubURLProtocol.streamingSession(handler),
                                 clientVersion: "1.2.3", idleTimeout: idleTimeout,
                                 reconnectDelay: .milliseconds(20), maxAttempts: maxAttempts)
}

private func collect(_ stream: AsyncThrowingStream<BuildEvent, any Error>) async throws -> [BuildEvent] {
    var events: [BuildEvent] = []
    for try await event in stream { events.append(event) }
    return events
}

@Suite struct SSEParserTests {
    private func parse(_ text: String) -> [ServerSentEvent] {
        var splitter = SSELineSplitter()
        var parser = SSEParser()
        return splitter.feed(Data(text.utf8)).compactMap { parser.feed(line: $0) }
    }

    @Test func parsesTheSpecExample() {
        let events = parse("""
        id: 42
        event: stage
        data: {"jobId":"j_8f2","stage":"discover_sources","status":"running","progress":0.35}

        event: warning
        data: {"jobId":"j_8f2","stage":"verify_rank","message":"2 videos unavailable; replaced"}


        """)
        #expect(events.count == 2)
        #expect(events[0] == ServerSentEvent(id: "42", event: "stage",
                                             data: #"{"jobId":"j_8f2","stage":"discover_sources","status":"running","progress":0.35}"#))
        // An event without its own id carries the last one.
        #expect(events[1].id == "42")
        #expect(events[1].event == "warning")
    }

    @Test func joinsMultiLineDataAndSkipsComments() {
        let events = parse(": ping\n\nevent: note\ndata: first\n: a comment between data lines\ndata:second\ndata:  third\n\n")
        #expect(events == [ServerSentEvent(id: nil, event: "note", data: "first\nsecond\n third")])
    }

    @Test func handlesCRLFAndCROnlyLineEndings() {
        #expect(parse("id: 1\r\ndata: a\r\n\r\nid: 2\rdata: b\r\r") == [
            ServerSentEvent(id: "1", event: "message", data: "a"),
            ServerSentEvent(id: "2", event: "message", data: "b"),
        ])
    }

    @Test func idWithoutDataIsKeptAndBlankBlocksDispatchNothing() {
        let events = parse("id: 5\n\n\n\ndata: x\n\nid\ndata: y\n\n")
        #expect(events.map(\.id) == ["5", nil], "an empty id resets it")
        #expect(events.map(\.data) == ["x", "y"])
    }

    @Test func buildEventsDecodeAndUnknownOnesAreSkipped() {
        let stage = BuildEvent(ServerSentEvent(id: "3", event: "stage", data: stage1))
        #expect(stage == .stage(StageEvent(jobID: "j_8f2", stage: .brief, status: .running, progress: 0), id: "3"))
        #expect(stage?.eventID == "3")
        let finished = BuildEvent(ServerSentEvent(id: "9", event: "done", data:
            #"{"jobId":"j","status":"failed","error":{"type":"stage_failed","title":"t","stage":"write_module"}}"#))
        #expect(finished == .done(DoneEvent(jobID: "j", status: .failed,
                                            error: JobError(type: "stage_failed", title: "t", stage: .writeModule)),
                                  id: "9"))
        #expect(BuildEvent(ServerSentEvent(id: nil, event: "message", data: "{}")) == nil)
        #expect(BuildEvent(ServerSentEvent(id: nil, event: "stage", data: "not json")) == nil)
    }
}

@Suite struct EventStreamTests {
    @Test func streamsEventsWithIdsIgnoresPingsAndFinishesAfterDone() async throws {
        let connections = Connections()
        let client = try streamClient { request in
            _ = connections.record(request)
            // The server keeps the connection open after done; the client stops by itself.
            return .init("""
            : ping

            id: 1
            event: stage
            data: \(stage1)

            : ping

            id: 2
            event: stage
            data: \(stage1Done)

            id: 3
            event: done
            data: \(done)


            """, hang: true)
        }
        let events = try await collect(client.buildEvents("j_8f2", lastEventID: nil))
        #expect(events.map(\.eventID) == ["1", "2", "3"])
        guard case .done(let finished, _) = events.last else { Issue.record("no done event"); return }
        #expect(finished.status == .succeeded)
        let request = try #require(connections.all.first)
        #expect(connections.all.count == 1)
        #expect(request.url?.absoluteString == "https://api.test/v1/builds/j_8f2/events")
        #expect(request.value(forHTTPHeaderField: "Accept") == "text/event-stream")
        #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer pm_secret")
        #expect(request.value(forHTTPHeaderField: "X-Client-Version") == "1.2.3")
        #expect(request.value(forHTTPHeaderField: "Last-Event-ID") == nil)
    }

    @Test func resumesFromTheGivenLastEventID() async throws {
        let connections = Connections()
        let client = try streamClient { request in
            _ = connections.record(request)
            return .init("id: 8\nevent: done\ndata: \(done)\n\n")
        }
        _ = try await collect(client.buildEvents("j_8f2", lastEventID: "7"))
        #expect(connections.all.first?.value(forHTTPHeaderField: "Last-Event-ID") == "7")
    }

    @Test func reconnectsWithLastEventIDAfterADroppedConnection() async throws {
        let connections = Connections()
        let client = try streamClient { request in
            switch connections.record(request) {
            case 0: return .init("id: 1\nevent: stage\ndata: \(stage1)\n\n")  // then the connection closes
            case 1: throw URLError(.networkConnectionLost)
            default: return .init("id: 2\nevent: stage\ndata: \(stage1Done)\n\nid: 3\nevent: done\ndata: \(done)\n\n")
            }
        }
        let events = try await collect(client.buildEvents("j_8f2", lastEventID: nil))
        #expect(events.map(\.eventID) == ["1", "2", "3"])
        let sent = connections.all.map { $0.value(forHTTPHeaderField: "Last-Event-ID") }
        #expect(sent == [nil, "1", "1"])
    }

    @Test func reconnectsAfterSilenceButPingsKeepTheConnection() async throws {
        let connections = Connections()
        let ping = Data(": ping\n\n".utf8)
        let client = try streamClient(idleTimeout: .milliseconds(300)) { request in
            switch connections.record(request) {
            case 0:
                // Pings every 100 ms for 0.6 s keep it open past the 300 ms idle limit, then it goes silent.
                var chunks: [(delay: TimeInterval, data: Data)] = [(0, Data("id: 7\nevent: stage\ndata: \(stage1)\n\n".utf8))]
                chunks += Array(repeating: (0.1, ping), count: 6)
                return .init(chunks: chunks, hang: true)
            default:
                return .init("id: 8\nevent: done\ndata: \(done)\n\n")
            }
        }
        let start = ContinuousClock.now
        let events = try await collect(client.buildEvents("j_8f2", lastEventID: nil))
        #expect(events.map(\.eventID) == ["7", "8"])
        #expect(connections.all.count == 2)
        #expect(connections.all[1].value(forHTTPHeaderField: "Last-Event-ID") == "7")
        #expect(ContinuousClock.now - start >= .milliseconds(800), "the pings kept the first connection")
    }

    @Test(arguments: [
        (404, "job_not_found", APIError.jobNotFound),
        (401, "unauthorized", APIError.unauthorized),
        (426, "client_outdated", APIError.clientOutdated("update")),
    ])
    func problemResponsesEndTheStream(status: Int, type: String, expected: APIError) async throws {
        let connections = Connections()
        let body = #"{"type":"\#(type)","title":"t","status":\#(status),"detail":"update"}"#
        let client = try streamClient { request in
            _ = connections.record(request)
            return .init(status: status, body)
        }
        await #expect(throws: expected) { _ = try await collect(client.buildEvents("j_8f2", lastEventID: nil)) }
        #expect(connections.all.count == 1, "no reconnect after a problem response")
    }

    @Test func givesUpAfterRepeatedConnectionFailures() async throws {
        let connections = Connections()
        let client = try streamClient(maxAttempts: 3) { request in
            _ = connections.record(request)
            throw URLError(.cannotConnectToHost)
        }
        await #expect { _ = try await collect(client.buildEvents("j_8f2", lastEventID: nil)) } throws: { error in
            if case APIError.unreachable = error { true } else { false }
        }
        #expect(connections.all.count == 3)
    }

    @Test func rejectsUnsafeJobIDsWithoutARequest() async throws {
        let connections = Connections()
        let client = try streamClient { request in
            _ = connections.record(request)
            return .init("")
        }
        await #expect(throws: APIError.jobNotFound) { _ = try await collect(client.buildEvents("../admin", lastEventID: nil)) }
        #expect(connections.all.isEmpty)
    }
}
