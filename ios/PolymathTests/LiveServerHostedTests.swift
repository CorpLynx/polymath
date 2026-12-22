import Foundation
import PolymathCore
import Testing

/// Checks a real backend from inside the app process, so the app's App Transport Security settings apply
/// (for example plain HTTP to a LAN address). Runs only when the URL and token are passed in:
///   TEST_RUNNER_POLYMATH_IT_URL=http://192.168.254.39:8000 TEST_RUNNER_POLYMATH_IT_TOKEN=pm_… xcodebuild test …
@MainActor @Suite(.enabled(if: ProcessInfo.processInfo.environment["POLYMATH_IT_URL"] != nil))
struct LiveServerHostedTests {
    @Test func connectsThroughAppTransportSecurity() async {
        let env = ProcessInfo.processInfo.environment
        // Live network client, throwaway storage.
        let settings = ServerSettingsModel(defaults: UserDefaults(suiteName: "it-\(UUID().uuidString)")!,
                                           tokenStore: InMemoryTokenStore(),
                                           makeClient: AppEnvironment.live.makeAPIClient)
        settings.serverURLText = env["POLYMATH_IT_URL"] ?? ""
        settings.tokenText = env["POLYMATH_IT_TOKEN"] ?? ""
        await settings.testConnection()
        guard case .connected = settings.connection else {
            Issue.record("expected connected, got \(settings.connection)")
            return
        }
    }
}
