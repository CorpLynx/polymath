import Foundation

/// The live or mock set of services the app runs against. Screens get it through a SwiftUI environment key
/// and never construct network or storage code themselves.
public struct AppEnvironment: Sendable {
    public enum Mode: String, Sendable { case live, mock }

    public var mode: Mode
    public var makeAPIClient: @Sendable (ServerCredentials) -> any APIClient
    public var makeEventStream: @Sendable (ServerCredentials) -> any EventStreamClient
    public var tokenStore: any TokenStore
    /// UserDefaults suite for settings; nil is `.standard`.
    public var defaultsSuite: String?

    public init(
        mode: Mode,
        makeAPIClient: @escaping @Sendable (ServerCredentials) -> any APIClient,
        makeEventStream: @escaping @Sendable (ServerCredentials) -> any EventStreamClient = { creds in
            LiveEventStreamClient(credentials: { creds })
        },
        tokenStore: any TokenStore,
        defaultsSuite: String? = nil
    ) {
        self.mode = mode
        self.makeAPIClient = makeAPIClient
        self.makeEventStream = makeEventStream
        self.tokenStore = tokenStore
        self.defaultsSuite = defaultsSuite
    }

    public static let live = AppEnvironment(
        mode: .live,
        makeAPIClient: { creds in LiveAPIClient(credentials: { creds }) },
        makeEventStream: { creds in LiveEventStreamClient(credentials: { creds }) },
        tokenStore: KeychainTokenStore()
    )

    /// The server address `connected` mock environments start with.
    public static let mockServerURL = "https://mock.polymath.test"

    /// Mock services with throwaway storage: nothing touches the Keychain or the real settings.
    ///
    /// - Parameters:
    ///   - stageDuration: how long each mock build stage takes; nil is one second, or zero with zero latency.
    ///   - connected: start with the mock server and its valid token saved, as if Settings were filled in.
    ///   - packageProvider: the package a finished mock build returns (retitled after the brief's topic).
    public static func mock(latency: Duration = .milliseconds(300), stageDuration: Duration? = nil,
                            connected: Bool = false,
                            packageProvider: @escaping @Sendable () -> CoursePackage? = { nil }) -> AppEnvironment {
        let suite = "polymath.mock.\(UUID().uuidString)"
        let tokens = InMemoryTokenStore(connected ? MockAPIClient.validToken : nil)
        if connected { UserDefaults(suiteName: suite)?.set(mockServerURL, forKey: ServerSettingsModel.serverURLKey) }
        let ledger = MockBuildLedger()
        let stage = stageDuration ?? (latency == .zero ? .zero : .seconds(1))
        return AppEnvironment(
            mode: .mock,
            makeAPIClient: { creds in
                MockAPIClient(credentials: creds, latency: latency, stageDuration: stage,
                              packageProvider: packageProvider, ledger: ledger)
            },
            makeEventStream: { creds in MockEventStreamClient(credentials: creds, stageDuration: stage, ledger: ledger) },
            tokenStore: tokens,
            defaultsSuite: suite
        )
    }

    /// `--mock-api` (UI tests, demo builds) selects the mock environment. With it, `--mock-connected` starts with
    /// the mock server saved in Settings, and `--mock-build-seconds N` makes a whole mock build take N seconds.
    public static func fromLaunchArguments(
        _ arguments: [String] = ProcessInfo.processInfo.arguments,
        packageProvider: @escaping @Sendable () -> CoursePackage? = { nil }
    ) -> AppEnvironment {
        guard arguments.contains("--mock-api") else { return .live }
        var stage: Duration?
        if let i = arguments.firstIndex(of: "--mock-build-seconds"), i + 1 < arguments.count,
           let seconds = Double(arguments[i + 1]), seconds >= 0 {
            stage = .milliseconds(Int(seconds * 1000) / StageName.allCases.count)
        }
        return .mock(stageDuration: stage, connected: arguments.contains("--mock-connected"),
                     packageProvider: packageProvider)
    }

    public var defaults: UserDefaults {
        defaultsSuite.flatMap(UserDefaults.init(suiteName:)) ?? .standard
    }

    @MainActor
    public func makeServerSettings() -> ServerSettingsModel {
        ServerSettingsModel(defaults: defaults, tokenStore: tokenStore, makeClient: makeAPIClient)
    }
}
