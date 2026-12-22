import Foundation

/// Offline stand-in for the backend, used by previews, UI tests and the app's `--mock-api` launch mode.
///
/// `validToken` connects and lists Claude. Any other token is rejected as unauthorized. A host containing
/// "unreachable" fails as if the server were down.
public struct MockAPIClient: APIClient {
    public static let validToken = "pm_demo"

    public var credentials: ServerCredentials
    public var latency: Duration

    public init(credentials: ServerCredentials, latency: Duration = .milliseconds(300)) {
        self.credentials = credentials
        self.latency = latency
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
