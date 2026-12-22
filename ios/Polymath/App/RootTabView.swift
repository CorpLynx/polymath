import PolymathCore
import SwiftUI

enum AppTab: Hashable {
    case today, courses, study, build
}

struct RootTabView: View {
    @Environment(ServerSettingsModel.self) private var serverSettings
    @State private var tab: AppTab = .today
    @State private var showSettings = false

    var body: some View {
        TabView(selection: $tab) {
            Tab("Today", systemImage: "sun.max", value: AppTab.today) {
                TodayView(showSettings: $showSettings, openBuild: { tab = .build })
            }
            Tab("Courses", systemImage: "square.grid.2x2", value: AppTab.courses) {
                CoursesView(showSettings: $showSettings, openBuild: { tab = .build })
            }
            Tab("Study", systemImage: "rectangle.stack", value: AppTab.study) {
                StudyView()
            }
            Tab("Build", systemImage: "sparkles", value: AppTab.build) {
                BuildView()
            }
        }
        .tabBarMinimizeBehavior(.onScrollDown)
        .sheet(isPresented: $showSettings) {
            SettingsView(model: serverSettings)
        }
        .onOpenURL { url in
            // polymath://connect?server=…&token=… from the admin CLI's QR code opens Settings pre-filled.
            if serverSettings.apply(connectLink: url) {
                showSettings = true
            }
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

#Preview {
    RootTabView()
        .environment(AppEnvironment.mock().makeServerSettings())
}
