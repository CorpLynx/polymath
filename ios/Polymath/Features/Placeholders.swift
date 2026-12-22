import SwiftUI

// Tab roots for M0. Each becomes a real screen in a later milestone (Today and Courses in M1-M2,
// Study in M2, Build in M3); for now they show the empty state with one next action.

struct TodayView: View {
    @Binding var showSettings: Bool
    var openBuild: () -> Void

    var body: some View {
        NavigationStack {
            ContentUnavailableView {
                Label("Nothing to study yet", systemImage: "sun.max")
            } description: {
                Text("Build a course to get a daily session here.")
            } actions: {
                Button("Build a course", action: openBuild)
                    .buttonStyle(.glassProminent)
            }
            .navigationTitle("Today")
            .toolbar { SettingsToolbarButton(showSettings: $showSettings) }
        }
    }
}

struct CoursesView: View {
    @Binding var showSettings: Bool
    var openBuild: () -> Void

    var body: some View {
        NavigationStack {
            ContentUnavailableView {
                Label("No courses yet", systemImage: "square.grid.2x2")
            } description: {
                Text("Courses you build appear here with their progress.")
            } actions: {
                Button("Build a course", action: openBuild)
                    .buttonStyle(.glassProminent)
            }
            .navigationTitle("Courses")
            .toolbar { SettingsToolbarButton(showSettings: $showSettings) }
        }
    }
}

struct StudyView: View {
    var body: some View {
        NavigationStack {
            ContentUnavailableView(
                "No cards yet",
                systemImage: "rectangle.stack",
                description: Text("Cards from your lessons show up here for review.")
            )
            .navigationTitle("Study")
        }
    }
}

struct BuildView: View {
    var body: some View {
        NavigationStack {
            ContentUnavailableView(
                "Course builder",
                systemImage: "sparkles",
                description: Text("Building courses isn't available in this version yet.")
            )
            .navigationTitle("Build")
        }
    }
}
