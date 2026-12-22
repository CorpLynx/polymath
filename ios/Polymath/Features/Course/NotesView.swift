import PolymathCore
import PolymathData
import SwiftUI

/// Every highlight and note in a course, each linked back to its place in the lesson.
struct NotesView: View {
    let course: Course
    let tab: AppTab
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            let highlights = store.highlights(course: course)
            List {
                ForEach(course.allLessons.filter { lesson in highlights.contains { $0.lessonID == lesson.id } }) { lesson in
                    Section(lesson.title) {
                        ForEach(highlights.filter { $0.lessonID == lesson.id }) { h in
                            Button {
                                router.focusHighlight = h.id
                                router.openLesson(lesson.id, in: tab)
                                dismiss()
                            } label: {
                                VStack(alignment: .leading, spacing: Spacing.xs) {
                                    Text("“\(h.anchor?.quote ?? "")”").font(.subheadline).lineLimit(4)
                                    if let note = h.note, !note.isEmpty {
                                        Label(note, systemImage: "note.text").font(.caption).foregroundStyle(.secondary)
                                    }
                                }
                            }
                            .buttonStyle(.plain)
                            .swipeActions { Button("Delete", role: .destructive) { store.deleteHighlight(h) } }
                        }
                    }
                }
            }
            .overlay {
                if highlights.isEmpty {
                    ContentUnavailableView("No notes yet", systemImage: "highlighter",
                                           description: Text("Select text in a lesson to highlight it, add a note or make a card."))
                }
            }
            .navigationTitle("Notes")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done", systemImage: "checkmark", role: .confirm) { dismiss() } }
            }
        }
    }
}
