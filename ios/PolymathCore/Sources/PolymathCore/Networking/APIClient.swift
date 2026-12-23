import Foundation

/// Backend calls. M0 covers the connection check, M3 the course builder; the remaining calls in the spec's
/// `APIClient` are added with the milestones that use them.
public protocol APIClient: Sendable {
    func health() async throws(APIError)
    func providers() async throws(APIError) -> [ProviderInfo]

    // MARK: Course builder
    /// POST /v1/intake/turn: one turn of the builder conversation.
    func intakeTurn(_ request: IntakeRequest) async throws(APIError) -> IntakeTurn
    /// POST /v1/placement: a placement quiz for the brief so far.
    func placement(_ request: PlacementRequest) async throws(APIError) -> QuizDTO
    /// POST /v1/builds (202): starts a build from a confirmed brief.
    func startBuild(_ request: StartBuildRequest) async throws(APIError) -> JobID
    /// GET /v1/builds/{id}
    func job(_ id: JobID) async throws(APIError) -> JobDTO
    /// GET /v1/builds/{id}/package: the finished draft.
    func package(for id: JobID) async throws(APIError) -> CoursePackage
    /// DELETE /v1/builds/{id} (204): cancels a running build or deletes a finished one.
    func cancelBuild(_ id: JobID) async throws(APIError)
    /// POST /v1/builds/{id}/retry: resumes a failed build from its last finished stage.
    func retryBuild(_ id: JobID) async throws(APIError) -> JobID
}

/// Where the live client gets its server and token each call, so Settings changes apply without rebuilding it.
public struct ServerCredentials: Sendable, Equatable {
    public var address: ServerAddress
    public var token: String

    public init(address: ServerAddress, token: String) {
        self.address = address
        self.token = token
    }
}

/// The headers every backend request carries.
struct RequestFactory: Sendable {
    var clientVersion: String
    var schemaVersion: Int

    func make(_ creds: ServerCredentials, path: String, method: String = "GET", authorized: Bool = true,
              timeout: TimeInterval = 15, accept: String = "application/json") throws(APIError) -> URLRequest {
        var request = URLRequest(url: creds.address.endpoint(path), timeoutInterval: timeout)
        request.httpMethod = method
        request.setValue(accept, forHTTPHeaderField: "Accept")
        request.setValue(clientVersion, forHTTPHeaderField: "X-Client-Version")
        request.setValue(String(schemaVersion), forHTTPHeaderField: "X-Client-Schema")
        if authorized {
            guard !creds.token.isEmpty else { throw .unauthorized }
            request.setValue("Bearer \(creds.token)", forHTTPHeaderField: "Authorization")
        }
        return request
    }

    /// Job IDs come from the server, but also from deep links, so they're checked before going into a path.
    static func jobPath(_ id: JobID, _ suffix: String = "") throws(APIError) -> String {
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
        guard !id.isEmpty, id.count <= 512, id != ".", id != "..",
              id.unicodeScalars.allSatisfy(allowed.contains)
        else { throw .jobNotFound }
        return "/v1/builds/\(id)\(suffix)"
    }
}

public final class LiveAPIClient: APIClient {
    public typealias CredentialsProvider = @Sendable () async -> ServerCredentials?

    private let credentials: CredentialsProvider
    private let session: URLSession
    private let factory: RequestFactory

    public init(
        credentials: @escaping CredentialsProvider,
        session: URLSession = .shared,
        clientVersion: String = AppVersion.current,
        schemaVersion: Int = 1
    ) {
        self.credentials = credentials
        self.session = session
        self.factory = RequestFactory(clientVersion: clientVersion, schemaVersion: schemaVersion)
    }

    public func health() async throws(APIError) {
        _ = try await send("/health", authorized: false)
    }

    public func providers() async throws(APIError) -> [ProviderInfo] {
        try decode([ProviderInfo].self, from: try await send("/v1/providers"))
    }

    // MARK: Course builder

    /// AI calls can take a while; the server's own provider timeouts are shorter than this.
    private static let aiTimeout: TimeInterval = 120

    public func intakeTurn(_ request: IntakeRequest) async throws(APIError) -> IntakeTurn {
        try decode(IntakeTurn.self, from: try await send("/v1/intake/turn", method: "POST", body: request,
                                                         timeout: Self.aiTimeout))
    }

    public func placement(_ request: PlacementRequest) async throws(APIError) -> QuizDTO {
        try decode(QuizDTO.self, from: try await send("/v1/placement", method: "POST", body: request,
                                                      timeout: Self.aiTimeout))
    }

    public func startBuild(_ request: StartBuildRequest) async throws(APIError) -> JobID {
        try decode(JobCreated.self, from: try await send("/v1/builds", method: "POST", body: request, timeout: 30)).jobID
    }

    public func job(_ id: JobID) async throws(APIError) -> JobDTO {
        try decode(JobDTO.self, from: try await send(try RequestFactory.jobPath(id)))
    }

    public func package(for id: JobID) async throws(APIError) -> CoursePackage {
        let data = try await send(try RequestFactory.jobPath(id, "/package"), timeout: 60)
        do {
            return try CoursePackage.decode(from: data)
        } catch CoursePackage.DecodingProblem.unsupportedSchemaVersion(_) {
            throw .clientOutdated(nil)
        } catch {
            throw .decoding(String(describing: error))
        }
    }

    public func cancelBuild(_ id: JobID) async throws(APIError) {
        _ = try await send(try RequestFactory.jobPath(id), method: "DELETE")
    }

    public func retryBuild(_ id: JobID) async throws(APIError) -> JobID {
        try decode(JobCreated.self, from: try await send(try RequestFactory.jobPath(id, "/retry"), method: "POST",
                                                         timeout: 30)).jobID
    }

    // MARK: Transport

    private func send(_ path: String, method: String = "GET", authorized: Bool = true,
                      timeout: TimeInterval = 15) async throws(APIError) -> Data {
        try await send(path, method: method, authorized: authorized, bodyData: nil, timeout: timeout)
    }

    private func send<Body: Encodable>(_ path: String, method: String, body: Body,
                                       timeout: TimeInterval) async throws(APIError) -> Data {
        let data: Data
        do {
            data = try JSONEncoder.api().encode(body)
        } catch {
            throw .decoding(String(describing: error))
        }
        return try await send(path, method: method, authorized: true, bodyData: data, timeout: timeout)
    }

    private func send(_ path: String, method: String, authorized: Bool, bodyData: Data?,
                      timeout: TimeInterval) async throws(APIError) -> Data {
        guard let creds = await credentials() else { throw .notConfigured }
        var request = try factory.make(creds, path: path, method: method, authorized: authorized, timeout: timeout)
        if let bodyData {
            request.httpBody = bodyData
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch {
            throw APIError.from(transport: error)
        }
        guard let http = response as? HTTPURLResponse else { throw .unexpectedStatus(0) }
        guard (200..<300).contains(http.statusCode) else {
            throw APIError.from(status: http.statusCode, body: data)
        }
        return data
    }

    private func decode<T: Decodable>(_: T.Type, from data: Data) throws(APIError) -> T {
        do {
            return try JSONDecoder.api().decode(T.self, from: data)
        } catch {
            throw .decoding(String(describing: error))
        }
    }
}

public enum AppVersion {
    /// CFBundleShortVersionString of the running app; "0.1.0" in tests and previews.
    public static var current: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0.1.0"
    }
}
