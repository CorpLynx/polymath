import PolymathCore
import PolymathData
import SwiftUI

struct RootTabView: View {
    @Environment(ServerSettingsModel.self) private var serverSettings
    @Environment(ServerStatus.self) private var serverStatus
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Environment(ActivityTracker.self) private var activity
    @Environment(\.scenePhase) private var scenePhase
    @State private var showSettings = false
    @State private var showOnboarding = false

    var body: some View {
        @Bindable var router = router
        TabView(selection: $router.tab) {
            Tab("Today", systemImage: "sun.max", value: AppTab.today) {
                NavigationStack(path: $router.todayPath) {
                    TodayView(showSettings: $showSettings)
                }
            }
            Tab("Courses", systemImage: "square.grid.2x2", value: AppTab.courses) {
                NavigationStack(path: $router.coursesPath) {
                    CoursesView(showSettings: $showSettings)
                }
            }
            Tab("Study", systemImage: "rectangle.stack", value: AppTab.study) {
                StudyView()
            }
            Tab("Build", systemImage: "sparkles", value: AppTab.build) {
                BuildView()
            }
        }
        .tabBarMinimizeBehavior(.onScrollDown)
        .safeAreaInset(edge: .top, spacing: 0) {
            if let message = store.lastError ?? serverStatus.bannerMessage {
                BannerView(message: message).transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .sheet(isPresented: $showSettings) {
            SettingsView(model: serverSettings)
        }
        .fullScreenCover(isPresented: $showOnboarding) {
            OnboardingView { choice in
                showOnboarding = false
                switch choice {
                case .buildCourse: router.tab = .build
                case .exploreSample(let id): router.showCourse(id)
                }
            }
        }
        .onAppear {
            if store.profile().onboardingCompletedAt == nil { showOnboarding = true }
        }
        .onOpenURL { url in
            // polymath://connect?server=…&token=… from the admin CLI's QR code opens Settings pre-filled.
            if !showOnboarding, serverSettings.apply(connectLink: url) {
                showSettings = true
            } else if url.scheme == "polymath", url.host() == "session" {
                router.tab = .today  // reminder notifications open Today, where Start session is
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase != .active { activity.didEnterBackground() }
            if phase == .background { Task { await NotificationService.reschedule(store: store) } }
        }
        .task(id: scenePhase) {
            guard scenePhase == .active else { return }
            store.mergeDuplicateStudyDays()
            await NotificationService.reschedule(store: store)
            await serverStatus.check()
        }
        .onChange(of: showSettings) { _, open in
            if !open { Task { await serverStatus.check() } }
        }
    }
}

/// Settings opens from a toolbar button on Today and Courses.
struct SettingsToolbarButton: ToolbarContent {
    @Binding var showSettings: Bool

    var body: some ToolbarContent {
        ToolbarItem(placement: .topBarTrailing) {
            Button("Settings", systemImage: "gearshape") { showSettings = true }
                .accessibilityIdentifier("toolbar.settings")
        }
    }
}

extension View {
    /// The screens every tab's stack can show. With a namespace, course pages zoom out of their card.
    func routeDestinations(tab: AppTab, zoom: Namespace.ID? = nil) -> some View {
        navigationDestination(for: Route.self) { route in
            switch route {
            case .course(let id): CoursePageView(courseID: id, tab: tab).zoomTransition(id: id, in: zoom)
            case .lesson(let id): LessonView(lessonID: id, tab: tab)
            }
        }
    }

    /// The card-to-page zoom, replaced by the standard push when Reduce Motion is on.
    func zoomTransition(id: UUID, in namespace: Namespace.ID?) -> some View {
        modifier(ZoomTransition(id: id, namespace: namespace))
    }
}

private struct ZoomTransition: ViewModifier {
    let id: UUID
    let namespace: Namespace.ID?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        if let namespace, !reduceMotion {
            content.navigationTransition(.zoom(sourceID: id, in: namespace))
        } else {
            content
        }
    }
}

#Preview {
    RootTabView()
        .previewEnvironment()
}
