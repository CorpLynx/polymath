import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

struct CoursesView: View {
    @Binding var showSettings: Bool
    @Environment(Router.self) private var router
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Query(sort: \Course.createdAt) private var courses: [Course]
    @Namespace private var zoom

    private struct Section: Identifiable {
        let id: String
        let title: LocalizedStringKey
        let courses: [Course]
    }

    private var sections: [Section] {
        let by = { (statuses: Set<CourseStatus>) in courses.filter { statuses.contains($0.status) } }
        return [
            Section(id: "active", title: "Active", courses: by([.active, .paused])),
            Section(id: "drafts", title: "Drafts", courses: by([.draft])),
            Section(id: "completed", title: "Completed", courses: by([.completed])),
            Section(id: "archived", title: "Archived", courses: by([.archived])),
        ].filter { !$0.courses.isEmpty }
    }

    private var columns: [GridItem] {
        let count = dynamicTypeSize.isAccessibilitySize ? 1 : 2
        return Array(repeating: GridItem(.flexible(), spacing: Spacing.m, alignment: .top), count: count)
    }

    var body: some View {
        Group {
            if courses.isEmpty {
                ContentUnavailableView {
                    Label("No courses yet", systemImage: "square.grid.2x2")
                } description: {
                    Text("Build a course from any subject you want to learn.")
                } actions: {
                    Button("Build a course") { router.tab = .build }
                        .buttonStyle(.glassProminent)
                }
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: Spacing.xl) {
                        ExpiredDraftsNotice()
                        ForEach(sections) { section in
                            VStack(alignment: .leading, spacing: Spacing.m) {
                                Text(section.title)
                                    .font(.title3.weight(.semibold))
                                    .accessibilityAddTraits(.isHeader)
                                GlassEffectContainer(spacing: Spacing.m) {
                                    LazyVGrid(columns: columns, spacing: Spacing.m) {
                                        ForEach(section.courses) { course in
                                            CourseCard(course: course, zoom: zoom)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    .padding()
                }
            }
        }
        .navigationTitle("Courses")
        .toolbar { SettingsToolbarButton(showSettings: $showSettings) }
        .routeDestinations(tab: .courses, zoom: zoom)
    }
}

#Preview("Courses") {
    NavigationStack { CoursesView(showSettings: .constant(false)) }
        .previewEnvironment()
}

#Preview("Courses, dark, large text") {
    NavigationStack { CoursesView(showSettings: .constant(false)) }
        .previewEnvironment()
        .preferredColorScheme(.dark)
        .dynamicTypeSize(.accessibility2)
}

#Preview("Empty") {
    NavigationStack { CoursesView(showSettings: .constant(false)) }
        .previewEnvironment(store: Store(container: try! Persistence.makeContainer(.inMemory)))
}
