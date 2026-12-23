import PolymathCore
import PolymathData
import SwiftUI

/// A course in the Courses grid: symbol, title, progress ring, mastery, the next lesson and Resume. A draft shows
/// its build's status and opens the build progress or review.
struct CourseCard: View {
    let course: Course
    let zoom: Namespace.ID
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Environment(BuildMonitor.self) private var builds
    @State private var confirmDelete = false
    @State private var confirmDiscard = false
    @State private var actionError: String?

    var body: some View {
        if course.status == .draft { draftCard } else { courseCard }
    }

    private var draftCard: some View {
        NavigationLink(value: Route.build(course.id)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Image(systemName: "sparkles")
                    .font(.title2)
                    .foregroundStyle(.tint)
                    .accessibilityHidden(true)
                Text(course.title)
                    .font(.headline)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                DraftStatusLine(course: course)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("course.card.\(course.title)")
        .padding(Spacing.l)
        .glassSurface(cornerRadius: Radius.card)
        .contextMenu {
            Button("Discard draft…", systemImage: "trash", role: .destructive) { confirmDiscard = true }
        }
        .confirmationDialog("Discard \(course.title)?", isPresented: $confirmDiscard, titleVisibility: .visible) {
            Button("Discard draft", role: .destructive) { builds.discard(course) }
        } message: {
            Text("The draft and its build are deleted. This can't be undone.")
        }
    }

    @ViewBuilder private var courseCard: some View {
        let progress = course.progress
        VStack(alignment: .leading, spacing: Spacing.m) {
            NavigationLink(value: Route.course(course.id)) {
                VStack(alignment: .leading, spacing: Spacing.m) {
                    HStack(alignment: .top) {
                        Image(systemName: course.symbolName)
                            .font(.title2)
                            .foregroundStyle(course.accent)
                            .accessibilityHidden(true)
                        Spacer()
                        if course.status == .paused {
                            Text("Paused").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        }
                    }
                    ProgressRing(progress: progress, accent: course.accent)
                        .frame(width: 88, height: 88)
                        .frame(maxWidth: .infinity)
                    Text(course.title)
                        .font(.headline)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                    Text("Mastery \(ProgressMath.percent(course.mastery))%")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    if let next = course.nextLesson {
                        Text("Next: \(next.title)")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("course.card.\(course.title)")

            if let target = course.resumeTarget, course.status == .active {
                Button {
                    router.showCourse(course.id, lesson: target.lesson.id)
                } label: {
                    Label("Resume", systemImage: "play.fill").frame(maxWidth: .infinity)
                }
                .buttonStyle(.glassProminent)
                .tint(course.accentFill)
                .controlSize(.small)
                .accessibilityIdentifier("course.resume")
            }
        }
        .padding(Spacing.l)
        .glassSurface(cornerRadius: Radius.card)
        .matchedTransitionSource(id: course.id, in: zoom)
        .contextMenu { menu }
        .confirmationDialog("Delete \(course.title)?", isPresented: $confirmDelete, titleVisibility: .visible) {
            if course.status != .archived {
                Button("Archive instead") { perform { try store.setStatus(course, to: .archived) } }
            }
            Button("Delete course", role: .destructive) { store.delete(course) }
        } message: {
            Text("Deleting removes its lessons, cards and progress from all your devices. Archiving hides it and keeps everything.")
        }
        .alert("Couldn't change the course", isPresented: Binding(get: { actionError != nil }, set: { if !$0 { actionError = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(actionError ?? "")
        }
    }

    @ViewBuilder private var menu: some View {
        switch course.status {
        case .active:
            Button("Pause", systemImage: "pause") { perform { try store.setStatus(course, to: .paused) } }
        case .paused:
            Button("Make active", systemImage: "play") { perform { try store.setStatus(course, to: .active) } }
        default:
            EmptyView()
        }
        if course.status == .archived {
            Button("Unarchive", systemImage: "tray.and.arrow.up") { perform { try store.unarchive(course) } }
        } else if course.status != .draft {
            Button("Archive", systemImage: "archivebox") { perform { try store.setStatus(course, to: .archived) } }
        }
        Divider()
        Button("Delete…", systemImage: "trash", role: .destructive) { confirmDelete = true }
    }

    private func perform(_ change: () throws -> Void) {
        do { try change() } catch { actionError = String(localized: "That change isn't allowed for this course right now.") }
    }
}
