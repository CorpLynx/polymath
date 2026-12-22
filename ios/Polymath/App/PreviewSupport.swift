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
    }
}
