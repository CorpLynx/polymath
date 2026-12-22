import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

@main
struct PolymathApp: App {
    private let environment: AppEnvironment
    private let launch: LaunchResult
    @State private var serverSettings: ServerSettingsModel
    @State private var router = Router()
    @State private var serverStatus: ServerStatus
    @State private var activity = ActivityTracker()

    init() {
        let environment = AppEnvironment.fromLaunchArguments()
        self.environment = environment
        let settings = environment.makeServerSettings()
        _serverSettings = State(initialValue: settings)
        _serverStatus = State(initialValue: ServerStatus(credentials: { settings.savedCredentials },
                                                         makeClient: environment.makeAPIClient))
        launch = LaunchResult.open(environment: environment)
    }

    var body: some Scene {
        WindowGroup {
            Group {
                switch launch {
                case .ready(let store):
                    RootTabView()
                        .environment(store)
                        .modelContainer(store.container)
                        .onAppear { activity.attach(store) }
                case .failed(let message):
                    StoreFailureView(message: message)
                }
            }
            .environment(\.appEnvironment, environment)
            .environment(serverSettings)
            .environment(serverStatus)
            .environment(router)
            .environment(activity)
            .preferredColorScheme(Self.forcedColorScheme)
        }
    }

    /// `--appearance dark|light` (UI tests and screenshots); nil follows the system.
    private static var forcedColorScheme: ColorScheme? {
        let args = ProcessInfo.processInfo.arguments
        guard let i = args.firstIndex(of: "--appearance"), i + 1 < args.count else { return nil }
        switch args[i + 1] {
        case "dark": return .dark
        case "light": return .light
        default: return nil
        }
    }
}

/// Opens the store and imports the bundled sample course on first launch.
enum LaunchResult {
    case ready(Store)
    case failed(String)

    @MainActor
    static func open(environment: AppEnvironment) -> LaunchResult {
        let arguments = ProcessInfo.processInfo.arguments
        let config: PersistenceConfiguration = arguments.contains("--in-memory-store") ? .inMemory : .fromBundle()
        do {
            if arguments.contains("--reset-data") { try Persistence.deleteStore(config) }
            let store = Store(container: try Persistence.makeContainer(config))
            try store.importSampleCourseIfNeeded(from: Bundle.main.url(forResource: "SampleCourse", withExtension: "json"))
            store.mergeDuplicateStudyDays()
            if arguments.contains("--skip-onboarding") {
                store.completeOnboarding(dailyGoalMinutes: 20, reminderMinuteOfDay: nil)
            }
            TestSeeds.apply(arguments, store: store)
            return .ready(store)
        } catch {
            return .failed(String(localized: "Polymath couldn't open its data on this iPhone. Restart the app; if this keeps happening, reinstall it from TestFlight."))
        }
    }
}

private struct StoreFailureView: View {
    let message: String

    var body: some View {
        ContentUnavailableView("Something went wrong", systemImage: "externaldrive.badge.exclamationmark",
                               description: Text(message))
    }
}

extension EnvironmentValues {
    /// Live or mock services. Screens read this instead of constructing clients themselves.
    @Entry var appEnvironment: AppEnvironment = .live
}
