import Foundation
import Testing
@testable import PolymathCore

/// Runs only against a real backend: POLYMATH_IT_URL=http://host:8000 POLYMATH_IT_TOKEN=pm_… scripts/test.sh
@MainActor @Suite(.enabled(if: ProcessInfo.processInfo.environment["POLYMATH_IT_URL"] != nil))
struct LiveServerTests {
    let env = ProcessInfo.processInfo.environment

    private func model(token: String) -> ServerSettingsModel {
        let m = ServerSettingsModel(defaults: UserDefaults(suiteName: "it-\(UUID().uuidString)")!,
                                    tokenStore: InMemoryTokenStore())
        m.serverURLText = env["POLYMATH_IT_URL"] ?? ""
        m.tokenText = token
        return m
    }

    @Test func connectsWithValidToken() async {
        let m = model(token: env["POLYMATH_IT_TOKEN"] ?? "")
        await m.testConnection()
        guard case .connected = m.connection else { Issue.record("\(m.connection)"); return }
    }

    @Test func wrongTokenFailsClearly() async {
        let m = model(token: "pm_not-a-real-token")
        await m.testConnection()
        #expect(m.connection == .failed(.api(.unauthorized)))
    }
}
