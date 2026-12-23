import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

/// In-memory store with the sample course, for previews.
@MainActor
enum PreviewData {
    static let store: Store = makeStore()

    static func makeStore(progressed: Bool = true) -> Store {
        // Previews can't recover from a broken store, so failing loudly here is the useful behavior.
        let store = Store(container: try! Persistence.makeContainer(.inMemory))
        let url = Bundle.main.url(forResource: "SampleCourse", withExtension: "json")
        if let course = try? store.importSampleCourseIfNeeded(from: url), progressed {
            let lessons = course.allLessons
            store.didOpen(lessons[0])
            store.markComplete(lessons[0])
            store.didOpen(lessons[1])
            store.savePosition(lessons[1], position: 0.4)
        }
        store.completeOnboarding(dailyGoalMinutes: 20, reminderMinuteOfDay: 19 * 60)
        return store
    }

    static var course: Course { store.mostRecentCourse()! }

    /// The bundled sample course as a package, for the draft review.
    static let samplePackage: CoursePackage = PolymathApp.bundledSamplePackage()!

    /// Mock services, with the mock server saved in Settings, for the builder's monitor.
    static let builderEnvironment = AppEnvironment.mock(latency: .zero, connected: true,
                                                        packageProvider: PolymathApp.bundledSamplePackage)
    private static let builderSettings = builderEnvironment.makeServerSettings()
    private static var monitors: [ObjectIdentifier: BuildMonitor] = [:]

    /// One build monitor per preview store, so a preview can put builds in a known state.
    static func builds(_ store: Store) -> BuildMonitor {
        if let monitor = monitors[ObjectIdentifier(store)] { return monitor }
        let settings = builderSettings
        let monitor = BuildMonitor(environment: builderEnvironment, credentials: { settings.savedCredentials },
                                   store: store)
        monitors[ObjectIdentifier(store)] = monitor
        return monitor
    }
}

extension View {
    func previewEnvironment(store: Store = PreviewData.store) -> some View {
        let env = AppEnvironment.mock(latency: .zero)
        let settings = env.makeServerSettings()
        return self
            .environment(store)
            .modelContainer(store.container)
            .environment(\.appEnvironment, env)
            .environment(settings)
            .environment(ServerStatus(credentials: { nil }, makeClient: env.makeAPIClient))
            .environment(Router())
            .environment(ActivityTracker())
            .environment(PreviewData.builds(store))
            .environment(DeepLinkInbox())
    }
}
