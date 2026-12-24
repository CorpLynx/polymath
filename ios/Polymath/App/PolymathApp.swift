import OSLog
import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

@main
struct PolymathApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    private let environment: AppEnvironment
    private let launch: LaunchResult
    @State private var serverSettings: ServerSettingsModel
    @State private var router = Router()
    @State private var serverStatus: ServerStatus
    @State private var activity = ActivityTracker()
    @State private var builds: BuildMonitor?
    @State private var sync: SyncMonitor?

    init() {
        // The mock server's finished builds are the bundled sample course, retitled after the brief's topic.
        let environment = AppEnvironment.fromLaunchArguments(packageProvider: Self.bundledSamplePackage)
        self.environment = environment
        let settings = environment.makeServerSettings()
        _serverSettings = State(initialValue: settings)
        _serverStatus = State(initialValue: ServerStatus(credentials: { settings.savedCredentials },
                                                         makeClient: environment.makeAPIClient))
        launch = LaunchResult.open(environment: environment)
        if case .ready(let store) = launch {
            _builds = State(initialValue: BuildMonitor(environment: environment,
                                                       credentials: { settings.savedCredentials }, store: store))
            let sync = SyncMonitor(containerID: LaunchResult.configuration.cloudKitContainerID, store: store)
            sync.start()
            _sync = State(initialValue: sync)
        }
    }

    var body: some Scene {
        let builds = builds
        let sync = sync
        WindowGroup {
            ZStack {
            Group {
                switch launch {
                case .ready(let store):
                    RootTabView()
                        .environment(store)
                        .modelContainer(store.container)
                        .environment(builds)
                        .environment(sync)
                        .environment(appDelegate.deepLinks)
                        .onAppear { activity.attach(store) }
                case .failed(let message):
                    StoreFailureView(message: message)
                }
            }
            // The logo animation on a fresh launch only: the overlay's state lives as long as the process.
            LaunchAnimationOverlay()
            }
            .environment(\.appEnvironment, environment)
            .environment(serverSettings)
            .environment(serverStatus)
            .environment(router)
            .environment(activity)
            .preferredColorScheme(Self.forcedColorScheme)
        }
        // Polls unfinished builds while the app is in the background (BuildMonitor.didEnterBackground asks for it).
        .backgroundTask(.appRefresh(BuildBackground.refreshIdentifier)) {
            await builds?.backgroundRefresh()
        }
    }

    nonisolated static let bundledSamplePackage: @Sendable () -> CoursePackage? = {
        guard let url = Bundle.main.url(forResource: "SampleCourse", withExtension: "json"),
              let data = try? Data(contentsOf: url)
        else { return nil }
        return try? CoursePackage.decode(from: data)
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

    /// The store from Info.plist (App Group, iCloud container), or in memory with `--in-memory-store`.
    static var configuration: PersistenceConfiguration {
        ProcessInfo.processInfo.arguments.contains("--in-memory-store") ? .inMemory : .fromBundle()
    }

    @MainActor
    static func open(environment: AppEnvironment) -> LaunchResult {
        let arguments = ProcessInfo.processInfo.arguments
        let config = configuration
        do {
            if arguments.contains("--reset-data") { try Persistence.deleteStore(config) }
            let store = Store(container: try Persistence.makeContainer(config))
            try store.importSampleCourseIfNeeded(from: Bundle.main.url(forResource: "SampleCourse", withExtension: "json"))
            store.mergeSyncDuplicates()
            importDroppedCourses(into: store)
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

/// Course packages copied into Documents/Import become courses (see Store.importPackages).
@MainActor
func importDroppedCourses(into store: Store) {
    guard let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first,
          let folder = try? Store.importFolder(documents: documents)
    else { return }
    let result = store.importPackages(in: folder)
    if !result.imported.isEmpty || !result.failed.isEmpty {
        Logger(subsystem: "com.corplynx.polymath", category: "import")
            .info("imported \(result.imported.count) courses, \(result.failed.count) files failed")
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
