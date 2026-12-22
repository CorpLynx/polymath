import Foundation

/// The live or mock set of services the app runs against. Screens get it through a SwiftUI environment key
/// and never construct network or storage code themselves.
public struct AppEnvironment: Sendable {
    public enum Mode: String, Sendable { case live, mock }

    public var mode: Mode
    public var makeAPIClient: @Sendable (ServerCredentials) -> any APIClient
    public var tokenStore: any TokenStore
    /// UserDefaults suite for settings; nil is `.standard`.
    public var defaultsSuite: String?

    public init(
        mode: Mode,
        makeAPIClient: @escaping @Sendable (ServerCredentials) -> any APIClient,
        tokenStore: any TokenStore,
        defaultsSuite: String? = nil
    ) {
        self.mode = mode
        self.makeAPIClient = makeAPIClient
        self.tokenStore = tokenStore
        self.defaultsSuite = defaultsSuite
    }

    public static let live = AppEnvironment(
        mode: .live,
        makeAPIClient: { creds in LiveAPIClient(credentials: { creds }) },
        tokenStore: KeychainTokenStore()
    )

    /// Mock services with throwaway storage: nothing touches the Keychain or the real settings.
    public static func mock(latency: Duration = .milliseconds(300)) -> AppEnvironment {
        AppEnvironment(
            mode: .mock,
            makeAPIClient: { creds in MockAPIClient(credentials: creds, latency: latency) },
            tokenStore: InMemoryTokenStore(),
            defaultsSuite: "polymath.mock.\(UUID().uuidString)"
        )
    }

    /// `--mock-api` (UI tests, demo builds) selects the mock environment.
    public static func fromLaunchArguments(_ arguments: [String] = ProcessInfo.processInfo.arguments)
        -> AppEnvironment
    {
        arguments.contains("--mock-api") ? .mock() : .live
    }

    public var defaults: UserDefaults {
        defaultsSuite.flatMap(UserDefaults.init(suiteName:)) ?? .standard
    }

    @MainActor
    public func makeServerSettings() -> ServerSettingsModel {
        ServerSettingsModel(defaults: defaults, tokenStore: tokenStore, makeClient: makeAPIClient)
    }
}
