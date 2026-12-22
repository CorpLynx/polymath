import Foundation
import Testing
@testable import PolymathCore

@MainActor @Suite struct AppEnvironmentTests {
    @Test func launchArgumentSelectsMock() {
        #expect(AppEnvironment.fromLaunchArguments(["app", "--mock-api"]).mode == .mock)
        #expect(AppEnvironment.fromLaunchArguments(["app"]).mode == .live)
    }

    @Test func mockConnectsOnlyWithDemoToken() async {
        let model = AppEnvironment.mock(latency: .zero).makeServerSettings()
        model.serverURLText = "https://mock.polymath.test"
        model.tokenText = MockAPIClient.validToken
        await model.testConnection()
        #expect(model.connection == .connected(providers: [.sampleClaude]))

        model.tokenText = "pm_wrong"
        await model.testConnection()
        #expect(model.connection == .failed(.api(.unauthorized)))

        model.serverURLText = "https://unreachable.polymath.test"
        await model.testConnection()
        guard case .failed(.api(.unreachable)) = model.connection else {
            Issue.record("expected unreachable, got \(model.connection)")
            return
        }
    }

    @Test func mockStorageIsIsolated() {
        let a = AppEnvironment.mock(), b = AppEnvironment.mock()
        #expect(a.defaultsSuite != b.defaultsSuite)
        a.defaults.set("x", forKey: ServerSettingsModel.serverURLKey)
        #expect(b.defaults.string(forKey: ServerSettingsModel.serverURLKey) == nil)
        #expect(UserDefaults.standard.string(forKey: ServerSettingsModel.serverURLKey) != "x")
    }
}
