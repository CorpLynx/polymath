import Foundation
import Synchronization

/// Server-sent event streams from the backend.
public protocol EventStreamClient: Sendable {
    /// GET /v1/builds/{id}/events, starting after `lastEventID` when given. The stream reconnects by itself after a
    /// dropped or silent connection and finishes after the `done` event.
    func buildEvents(_ id: JobID, lastEventID: String?) -> AsyncThrowingStream<BuildEvent, any Error>
}

/// One build event, with the SSE `id` it arrived with (resume from it with Last-Event-ID).
public enum BuildEvent: Hashable, Sendable {
    case stage(StageEvent, id: String?)
    case warning(WarningEvent, id: String?)
    case done(DoneEvent, id: String?)

    public var eventID: String? {
        switch self {
        case .stage(_, let id), .warning(_, let id), .done(_, let id): id
        }
    }

    /// The message as a build event; nil for event types this app doesn't know or data it can't read, which are
    /// skipped like any unknown SSE event.
    public init?(_ message: ServerSentEvent) {
        let data = Data(message.data.utf8)
        let decoder = JSONDecoder.api()
        switch message.event {
        case "stage":
            guard let event = try? decoder.decode(StageEvent.self, from: data) else { return nil }
            self = .stage(event, id: message.id)
        case "warning":
            guard let event = try? decoder.decode(WarningEvent.self, from: data) else { return nil }
            self = .warning(event, id: message.id)
        case "done":
            guard let event = try? decoder.decode(DoneEvent.self, from: data) else { return nil }
            self = .done(event, id: message.id)
        default:
            return nil
        }
    }
}

/// One dispatched `text/event-stream` message.
public struct ServerSentEvent: Hashable, Sendable {
    public var id: String?
    /// "message" when the stream gave no `event:` field.
    public var event: String
    /// The `data:` lines joined with newlines.
    public var data: String

    public init(id: String?, event: String, data: String) {
        self.id = id
        self.event = event
        self.data = data
    }
}

/// Interprets the lines of an event stream as the HTML standard describes: `field: value` lines, `:` comments
/// (the server's pings), several `data:` lines joined with newlines, and a blank line to dispatch.
public struct SSEParser: Sendable {
    /// The last `id:` seen; it carries over to later events that have none.
    public private(set) var lastEventID: String?
    private var type = ""
    private var data = ""
    private var hasData = false

    public init(lastEventID: String? = nil) { self.lastEventID = lastEventID }

    /// Feeds one line, without its line ending. Returns the message a blank line completes.
    public mutating func feed(line: String) -> ServerSentEvent? {
        if line.isEmpty { return dispatch() }
        if line.hasPrefix(":") { return nil }
        let field: Substring
        var value: Substring
        if let colon = line.firstIndex(of: ":") {
            field = line[..<colon]
            value = line[line.index(after: colon)...]
            if value.hasPrefix(" ") { value = value.dropFirst() }
        } else {
            field = line[...]
            value = ""
        }
        switch field {
        case "event":
            type = String(value)
        case "data":
            data.append(contentsOf: value)
            data.append("\n")
            hasData = true
        case "id":
            if !value.contains("\u{0}") { lastEventID = value.isEmpty ? nil : String(value) }
        default:
            break  // `retry:` and unknown fields
        }
        return nil
    }

    private mutating func dispatch() -> ServerSentEvent? {
        defer {
            type = ""
            data = ""
            hasData = false
        }
        guard hasData else { return nil }
        var payload = data
        if payload.hasSuffix("\n") { payload.removeLast() }
        return ServerSentEvent(id: lastEventID, event: type.isEmpty ? "message" : type, data: payload)
    }
}

/// Splits event-stream bytes into lines at LF, CR or CRLF.
public struct SSELineSplitter: Sendable {
    private var buffer: [UInt8] = []
    private var afterCR = false

    public init() {}

    /// The line this byte ends, if it ends one.
    public mutating func feed(_ byte: UInt8) -> String? {
        switch byte {
        case 0x0A:
            if afterCR {
                afterCR = false
                return nil
            }
            return takeLine()
        case 0x0D:
            afterCR = true
            return takeLine()
        default:
            afterCR = false
            buffer.append(byte)
            return nil
        }
    }

    /// Every line these bytes end.
    public mutating func feed(_ data: some Sequence<UInt8>) -> [String] {
        data.compactMap { feed($0) }
    }

    private mutating func takeLine() -> String {
        defer { buffer.removeAll(keepingCapacity: true) }
        return String(decoding: buffer, as: UTF8.self)
    }
}

/// Build events over `URLSession.bytes`. A connection that drops, or sends nothing for `idleTimeout` (the server
/// pings every 15 seconds, and pings count), is reopened with `Last-Event-ID`, so the server replays only what
/// was missed. After `maxAttempts` failed connections in a row the stream fails with the last error.
public struct LiveEventStreamClient: EventStreamClient {
    public typealias CredentialsProvider = LiveAPIClient.CredentialsProvider

    private let credentials: CredentialsProvider
    private let session: URLSession
    private let factory: RequestFactory
    private let idleTimeout: Duration
    private let reconnectDelay: Duration
    private let maxAttempts: Int

    public init(
        credentials: @escaping CredentialsProvider,
        session: URLSession = .shared,
        clientVersion: String = AppVersion.current,
        schemaVersion: Int = 1,
        idleTimeout: Duration = .seconds(30),
        reconnectDelay: Duration = .seconds(1),
        maxAttempts: Int = 5
    ) {
        self.credentials = credentials
        self.session = session
        self.factory = RequestFactory(clientVersion: clientVersion, schemaVersion: schemaVersion)
        self.idleTimeout = idleTimeout
        self.reconnectDelay = reconnectDelay
        self.maxAttempts = max(1, maxAttempts)
    }

    public func buildEvents(_ id: JobID, lastEventID: String?) -> AsyncThrowingStream<BuildEvent, any Error> {
        AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    try await run(id, lastEventID: lastEventID, continuation: continuation)
                    continuation.finish()
                } catch is CancellationError {
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    private enum Ending: Sendable { case done, closed, idle }

    /// What the reader, the idle watchdog and the reconnect loop share.
    private final class Connection: Sendable {
        private struct State {
            var lastEventID: String?
            var lastActivity = ContinuousClock.now
            var receivedBytes = false
        }

        private let state: Mutex<State>

        init(lastEventID: String?) { state = Mutex(State(lastEventID: lastEventID)) }

        var lastEventID: String? { state.withLock { $0.lastEventID } }
        var receivedBytes: Bool { state.withLock { $0.receivedBytes } }
        var idle: Duration { state.withLock { ContinuousClock.now - $0.lastActivity } }

        func opening() {
            state.withLock {
                $0.lastActivity = .now
                $0.receivedBytes = false
            }
        }

        func received() {
            state.withLock {
                $0.lastActivity = .now
                $0.receivedBytes = true
            }
        }

        func setLastEventID(_ id: String) { state.withLock { $0.lastEventID = id } }
    }

    private func run(_ id: JobID, lastEventID: String?,
                     continuation: AsyncThrowingStream<BuildEvent, any Error>.Continuation) async throws {
        let path = try RequestFactory.jobPath(id, "/events")
        let connection = Connection(lastEventID: lastEventID)
        var failures = 0
        while true {
            try Task.checkCancellation()
            connection.opening()
            var lastError: APIError?
            do {
                if try await connect(path, connection, continuation) == .done { return }
            } catch let error as APIError where error.isTransient {
                lastError = error
            }
            // A connection that delivered something was working: start counting again.
            failures = connection.receivedBytes ? 0 : failures + 1
            if failures >= maxAttempts {
                throw lastError ?? .unreachable(String(localized: "The server couldn't be reached.", bundle: .module))
            }
            try await Task.sleep(for: reconnectDelay * max(1, failures))
        }
    }

    private func connect(_ path: String, _ connection: Connection,
                         _ continuation: AsyncThrowingStream<BuildEvent, any Error>.Continuation) async throws -> Ending {
        guard let creds = await credentials() else { throw APIError.notConfigured }
        var request = try factory.make(creds, path: path, timeout: TimeInterval(idleTimeout.components.seconds) + 15,
                                       accept: "text/event-stream")
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
        if let last = connection.lastEventID { request.setValue(last, forHTTPHeaderField: "Last-Event-ID") }
        let finalRequest = request
        return try await withThrowingTaskGroup(of: Ending.self) { group in
            group.addTask { try await read(finalRequest, connection, continuation) }
            group.addTask { try await watch(connection) }
            defer { group.cancelAll() }
            return try await group.next() ?? .closed
        }
    }

    private func read(_ request: URLRequest, _ connection: Connection,
                      _ continuation: AsyncThrowingStream<BuildEvent, any Error>.Continuation) async throws -> Ending {
        do {
            let (bytes, response) = try await session.bytes(for: request)
            guard let http = response as? HTTPURLResponse else { throw APIError.unexpectedStatus(0) }
            guard (200..<300).contains(http.statusCode) else {
                var body = Data()
                for try await byte in bytes {
                    body.append(byte)
                    if body.count > 65_536 { break }
                }
                throw APIError.from(status: http.statusCode, body: body)
            }
            var splitter = SSELineSplitter()
            var parser = SSEParser(lastEventID: connection.lastEventID)
            for try await byte in bytes {
                connection.received()
                guard let line = splitter.feed(byte), let message = parser.feed(line: line) else { continue }
                if let id = message.id { connection.setLastEventID(id) }
                guard let event = BuildEvent(message) else { continue }
                continuation.yield(event)
                if case .done = event { return .done }
            }
            return .closed
        } catch let error as APIError {
            throw error
        } catch {
            if Task.isCancelled || error is CancellationError { throw CancellationError() }
            throw APIError.from(transport: error)
        }
    }

    /// Ends the connection once it has been silent for `idleTimeout`.
    private func watch(_ connection: Connection) async throws -> Ending {
        let tick = min(idleTimeout / 4, .seconds(1))
        while true {
            try await Task.sleep(for: tick)
            if connection.idle >= idleTimeout { return .idle }
        }
    }
}
