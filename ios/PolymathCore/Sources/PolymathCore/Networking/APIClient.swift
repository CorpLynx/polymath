import Foundation

/// Backend calls. M0 covers the connection check; the remaining calls in the spec's `APIClient` are added
/// with the milestones that use them.
public protocol APIClient: Sendable {
    func health() async throws(APIError)
    func providers() async throws(APIError) -> [ProviderInfo]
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

public final class LiveAPIClient: APIClient {
    public typealias CredentialsProvider = @Sendable () async -> ServerCredentials?

    private let credentials: CredentialsProvider
    private let session: URLSession
    private let clientVersion: String
    private let schemaVersion: Int

    public init(
        credentials: @escaping CredentialsProvider,
        session: URLSession = .shared,
        clientVersion: String = AppVersion.current,
        schemaVersion: Int = 1
    ) {
        self.credentials = credentials
        self.session = session
        self.clientVersion = clientVersion
        self.schemaVersion = schemaVersion
    }

    public func health() async throws(APIError) {
        _ = try await send("/health", authorized: false)
    }

    public func providers() async throws(APIError) -> [ProviderInfo] {
        try decode([ProviderInfo].self, from: try await send("/v1/providers"))
    }

    private func send(_ path: String, authorized: Bool = true) async throws(APIError) -> Data {
        guard let creds = await credentials() else { throw .notConfigured }
        var request = URLRequest(url: creds.address.endpoint(path), timeoutInterval: 15)
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue(clientVersion, forHTTPHeaderField: "X-Client-Version")
        request.setValue(String(schemaVersion), forHTTPHeaderField: "X-Client-Schema")
        if authorized {
            guard !creds.token.isEmpty else { throw .unauthorized }
            request.setValue("Bearer \(creds.token)", forHTTPHeaderField: "Authorization")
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
            return try JSONDecoder().decode(T.self, from: data)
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
