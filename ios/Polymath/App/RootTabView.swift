import PolymathCore
import PolymathData
import SwiftUI

struct RootTabView: View {
    @Environment(ServerSettingsModel.self) private var serverSettings
    @Environment(ServerStatus.self) private var serverStatus
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Environment(ActivityTracker.self) private var activity
    @Environment(BuildMonitor.self) private var builds
    @Environment(DeepLinkInbox.self) private var deepLinks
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
                NavigationStack(path: $router.buildPath) {
                    BuilderView(showSettings: $showSettings)
                }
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
        .onOpenURL(perform: open)
        .onChange(of: deepLinks.pending, initial: true) { _, url in
            guard let url else { return }
            deepLinks.pending = nil
            open(url)
        }
        .onChange(of: scenePhase) { _, phase in
            if phase != .active { activity.didEnterBackground() }
            if phase == .background {
                builds.didEnterBackground()
                Task { await NotificationService.reschedule(store: store) }
            }
        }
        .task(id: scenePhase) {
            guard scenePhase == .active else { return }
            // Every return to the foreground checks the builds in flight and resumes their event streams.
            builds.didBecomeActive()
            store.mergeSyncDuplicates()
            importDroppedCourses(into: store)
            await NotificationService.reschedule(store: store)
            await serverStatus.check()
        }
        .onChange(of: showSettings) { _, open in
            if !open { Task { await serverStatus.check() } }
        }
    }
}

extension RootTabView {
    /// polymath:// links: connect (the admin CLI's QR code), session (reminders), build/{jobId} (build finished).
    private func open(_ url: URL) {
        guard url.scheme == "polymath" else { return }
        if serverSettings.apply(connectLink: url) {
            // Opens Settings pre-filled, or during onboarding its Connect step, which shows the same fields.
            // On a cold launch the link can arrive before onboarding is shown, so ask the profile too.
            if showOnboarding || store.profile().onboardingCompletedAt == nil {
                deepLinks.connectLinks += 1
            } else {
                showSettings = true
            }
            return
        }
        switch url.host() {
        case "session":
            router.tab = .today  // where Start session is
        case "build":
            guard let jobID = url.pathComponents.dropFirst().first, let course = store.course(buildJobID: jobID) else {
                router.tab = .build
                return
            }
            if course.status == .draft { router.showBuild(course.id) } else { router.showCourse(course.id) }
        default:
            break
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
            case .build(let id): BuildProgressView(draftID: id)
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
