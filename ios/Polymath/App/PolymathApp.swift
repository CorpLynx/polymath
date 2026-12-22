import PolymathCore
import SwiftUI

@main
struct PolymathApp: App {
    private let environment: AppEnvironment
    @State private var serverSettings: ServerSettingsModel

    init() {
        let environment = AppEnvironment.fromLaunchArguments()
        self.environment = environment
        _serverSettings = State(initialValue: environment.makeServerSettings())
    }

    var body: some Scene {
        WindowGroup {
            RootTabView()
                .environment(\.appEnvironment, environment)
                .environment(serverSettings)
        }
    }
}

extension EnvironmentValues {
    /// Live or mock services. Screens read this instead of constructing clients themselves.
    @Entry var appEnvironment: AppEnvironment = .live
}
