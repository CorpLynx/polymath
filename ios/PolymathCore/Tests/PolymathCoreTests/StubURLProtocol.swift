import Foundation

/// Answers URLSession requests from a per-session handler, so tests never touch the network.
final class StubURLProtocol: URLProtocol, @unchecked Sendable {
    typealias Handler = @Sendable (URLRequest) throws -> (Int, Data)
    typealias StreamHandler = @Sendable (URLRequest) throws -> StubStream

    /// A response delivered in pieces, for event streams: each chunk after its delay. With `hang` the connection
    /// stays open (silent) after the last chunk until the client cancels it.
    struct StubStream: Sendable {
        var status = 200
        var chunks: [(delay: TimeInterval, data: Data)]
        var hang = false

        init(status: Int = 200, chunks: [(delay: TimeInterval, data: Data)], hang: Bool = false) {
            self.status = status
            self.chunks = chunks
            self.hang = hang
        }

        init(status: Int = 200, _ body: String, hang: Bool = false) {
            self.init(status: status, chunks: [(0, Data(body.utf8))], hang: hang)
        }
    }

    private enum Stub {
        case whole(Handler)
        case stream(StreamHandler)
    }

    nonisolated(unsafe) private static var handlers: [String: Stub] = [:]
    private static let lock = NSLock()
    private let stateLock = NSLock()
    private var stopped = false

    /// A session whose requests go to `handler`. Each session gets its own id so parallel tests don't collide.
    static func session(_ handler: @escaping Handler) -> URLSession { make(.whole(handler)) }

    /// A session whose responses arrive in timed chunks (see `StubStream`).
    static func streamingSession(_ handler: @escaping StreamHandler) -> URLSession { make(.stream(handler)) }

    private static func make(_ stub: Stub) -> URLSession {
        let id = UUID().uuidString
        lock.withLock { handlers[id] = stub }
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubURLProtocol.self]
        config.httpAdditionalHeaders = ["X-Stub-ID": id]
        return URLSession(configuration: config)
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let id = request.value(forHTTPHeaderField: "X-Stub-ID") ?? ""
        switch Self.lock.withLock({ Self.handlers[id] }) {
        case .none:
            client?.urlProtocol(self, didFailWithError: URLError(.unknown))
        case .whole(let handler):
            do {
                let (status, body) = try handler(request)
                respond(status: status, contentType: "application/json")
                client?.urlProtocol(self, didLoad: body)
                client?.urlProtocolDidFinishLoading(self)
            } catch {
                client?.urlProtocol(self, didFailWithError: error)
            }
        case .stream(let handler):
            do {
                let stream = try handler(request)
                respond(status: stream.status, contentType: "text/event-stream")
                deliver(stream.chunks[...], hang: stream.hang)
            } catch {
                client?.urlProtocol(self, didFailWithError: error)
            }
        }
    }

    override func stopLoading() {
        stateLock.withLock { stopped = true }
    }

    private func respond(status: Int, contentType: String) {
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
                                       headerFields: ["Content-Type": contentType])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
    }

    private func deliver(_ chunks: ArraySlice<(delay: TimeInterval, data: Data)>, hang: Bool) {
        guard let next = chunks.first else {
            if !hang, !stateLock.withLock({ stopped }) { client?.urlProtocolDidFinishLoading(self) }
            return
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + next.delay) { [self] in
            guard !stateLock.withLock({ stopped }) else { return }
            client?.urlProtocol(self, didLoad: next.data)
            deliver(chunks.dropFirst(), hang: hang)
        }
    }
}
