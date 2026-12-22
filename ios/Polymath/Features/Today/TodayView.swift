import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

/// What to do right now. M1 shows Continue and the course rows; the planned session, streak and goal ring
/// arrive with the study engine (M2).
struct TodayView: View {
    @Binding var showSettings: Bool
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Query(filter: #Predicate<Course> { $0.statusRaw == "active" }, sort: \Course.createdAt) private var active: [Course]

    var body: some View {
        Group {
            if active.isEmpty {
                ContentUnavailableView {
                    Label("Nothing to study yet", systemImage: "sun.max")
                } description: {
                    Text("Build a course to get a daily plan here.")
                } actions: {
                    Button("Build a course") { router.tab = .build }.buttonStyle(.glassProminent)
                }
            } else {
                ScrollView {
                    GlassEffectContainer(spacing: Spacing.m) {
                        VStack(alignment: .leading, spacing: Spacing.l) {
                            Text(greeting).font(.title3.weight(.semibold))
                            if let course = store.mostRecentCourse(), let target = course.resumeTarget {
                                ContinueCard(course: course, lesson: target.lesson)
                            }
                            Text("Your courses").font(.headline).padding(.top, Spacing.s).accessibilityAddTraits(.isHeader)
                            ForEach(active) { CourseRow(course: $0) }
                        }
                        .padding()
                    }
                }
            }
        }
        .navigationTitle("Today")
        .toolbar { SettingsToolbarButton(showSettings: $showSettings) }
        .routeDestinations(tab: .today)
    }

    private var greeting: String {
        switch Calendar.current.component(.hour, from: .now) {
        case 4..<12: String(localized: "Good morning")
        case 12..<18: String(localized: "Good afternoon")
        default: String(localized: "Good evening")
        }
    }
}

private struct ContinueCard: View {
    let course: Course
    let lesson: Lesson
    @Environment(Router.self) private var router

    var body: some View {
        GlassCard(cornerRadius: Radius.sheet, tint: course.accent.opacity(0.14)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Text("Continue").font(.caption.weight(.semibold)).foregroundStyle(.secondary).textCase(.uppercase)
                HStack(spacing: Spacing.l) {
                    ProgressRing(progress: lesson.progress, lineWidth: RingWidth.row, accent: course.accent, font: .caption)
                        .frame(width: 52, height: 52)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(lesson.title).font(.headline)
                        Text(course.title).font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                Button {
                    router.openLesson(lesson.id, in: .today)
                } label: {
                    Label("Resume", systemImage: "play.fill").frame(maxWidth: .infinity)
                }
                .buttonStyle(.glassProminent)
                .tint(course.accentFill)
                .accessibilityIdentifier("today.resume")
            }
        }
    }
}

private struct CourseRow: View {
    let course: Course
    @Environment(Store.self) private var store

    var body: some View {
        NavigationLink(value: Route.course(course.id)) {
            HStack(spacing: Spacing.m) {
                ProgressRing(progress: course.progress, lineWidth: RingWidth.row, accent: course.accent, font: .caption2)
                    .frame(width: 44, height: 44)
                VStack(alignment: .leading, spacing: 2) {
                    Text(course.title).font(.subheadline.weight(.semibold))
                    if let next = course.nextLesson {
                        Text("Next: \(next.title)").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Text(lastStudied).font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
            }
            .padding(Spacing.m)
            .glassSurface(cornerRadius: Radius.card)
        }
        .buttonStyle(.plain)
    }

    private var lastStudied: String {
        guard let last = course.lastOpenedAt else { return String(localized: "Not started") }
        let days = store.studyCalendar().studyDays(from: last, to: .now)
        switch days {
        case ...0: return String(localized: "Studied today")
        case 1: return String(localized: "Studied yesterday")
        default: return String(localized: "\(days) days since you studied")
        }
    }
}

#Preview("Today") {
    NavigationStack { TodayView(showSettings: .constant(false)) }
        .previewEnvironment()
}
