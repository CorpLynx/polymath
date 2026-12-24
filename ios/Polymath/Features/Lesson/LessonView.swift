import PolymathCore
import PolymathData
import SwiftUI

struct LessonView: View {
    let lessonID: UUID
    let tab: AppTab
    /// Set inside the session player: the bottom bar offers "Continue session" instead of "Next lesson".
    var onSessionContinue: (() -> Void)?
    @Environment(Store.self) private var store

    var body: some View {
        if let lesson = store.lesson(id: lessonID) {
            LessonContent(lesson: lesson, tab: tab, onSessionContinue: onSessionContinue)
        } else {
            ContentUnavailableView("Lesson not found", systemImage: "questionmark.text.page",
                                   description: Text("It may have been removed from the course."))
        }
    }
}

private struct CitationTarget: Identifiable {
    let source: Source
    let locator: String
    var id: String { source.packageID + "@" + locator }
}

/// A pending "Add note" or "Make a card" from selected text.
private struct SelectionDraft: Identifiable {
    let action: SelectionAction
    let anchor: TextAnchor
    let id = UUID()
}

private struct LessonContent: View {
    let lesson: Lesson
    let tab: AppTab
    let onSessionContinue: (() -> Void)?
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Environment(ActivityTracker.self) private var activity
    @Environment(\.scenePhase) private var scenePhase
    @State private var phase: Phase = .loading
    @State private var position = PositionSaver()
    @State private var citation: CitationTarget?
    @State private var video: VideoRequest?
    @State private var link: IdentifiedURL?
    @State private var draft: SelectionDraft?
    @State private var tappedHighlight: Highlight?
    @State private var completedFeedback = false
    @State private var attempt = 0
    @State private var page = LessonPageController()

    enum Phase: Equatable { case loading, ready, failed(String) }


    var body: some View {
        ZStack {
            if let markdown = lesson.bodyMarkdown {
                LessonWebView(payload: payload(markdown), controller: page, onEvent: handle)
                    .id(attempt)
                    .opacity(phase == .ready ? 1 : 0)
                    .ignoresSafeArea(edges: .bottom)
            }
            switch phase {
            case .loading where lesson.hasContent:
                LessonSkeleton().transition(.opacity)
            case .failed(let reason):
                ContentUnavailableView {
                    Label("This lesson couldn't be shown", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(reason)
                } actions: {
                    Button("Retry") {
                        phase = .loading
                        attempt += 1
                    }
                    .buttonStyle(.glassProminent)
                }
            default:
                if !lesson.hasContent {
                    ContentUnavailableView("Not written yet", systemImage: "hourglass",
                                           description: Text("This lesson is written when you're halfway through the module before it."))
                }
            }
        }
        .navigationTitle(lesson.title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if lesson.isAIWritten {
                ToolbarItem(placement: .topBarTrailing) { AIWrittenBadge() }
            }
        }
        .safeAreaInset(edge: .bottom) { bottomBar }
        .sensoryFeedback(.success, trigger: completedFeedback)
        .onAppear {
            store.didOpen(lesson)
            activity.interaction(course: lesson.course?.id)
        }
        .onDisappear(perform: flush)
        .onChange(of: scenePhase) { _, phase in if phase != .active { flush() } }
        .sheet(item: $citation) { CitationSheet(target: $0) }
        .sheet(item: $video) { request in
            VideoPlayerSheet(request: request) { fraction in
                activity.interaction(course: lesson.course?.id)
                store.saveWatchProgress(lesson, fraction: fraction)
            }
        }
        .sheet(item: $link) { SafariView(url: $0.url).ignoresSafeArea() }
        .sheet(item: $draft) { draft in
            switch draft.action {
            case .note:
                NoteEditor(quote: draft.anchor.quote, note: "") { text in
                    store.addHighlight(lesson: lesson, anchor: draft.anchor, note: text)
                    refreshHighlights()
                }
            case .card, .highlight:
                CardEditor(lesson: lesson, front: "", back: draft.anchor.quote)
            }
        }
        .sheet(item: $tappedHighlight) { h in
            NoteEditor(quote: h.anchor?.quote ?? "", note: h.note ?? "", onDelete: {
                store.deleteHighlight(h)
                refreshHighlights()
            }) { text in
                h.note = text.isEmpty ? nil : text
                store.save()
                refreshHighlights()
            }
        }
        .onChange(of: lesson.isComplete) { _, done in if done { completedFeedback.toggle() } }
    }

    private var marks: [HighlightMark] {
        store.highlights(lessonID: lesson.id).compactMap { h in
            h.anchor.map { HighlightMark(id: h.id, anchor: $0, color: h.colorRaw, hasNote: !(h.note ?? "").isEmpty) }
        }
    }

    private func refreshHighlights() { page.setHighlights(marks) }

    private func payload(_ markdown: String) -> LessonPayload {
        let sources = Dictionary(uniqueKeysWithValues: (lesson.course?.sources ?? []).map { ($0.packageID, $0.title) })
        return LessonPayload(markdown: markdown, position: lesson.position, language: lesson.course?.language ?? "en",
                             accentHue: lesson.course?.accentHue ?? 0.6, serif: false, sources: sources,
                             highlights: marks)
    }

    private func handle(_ event: LessonEvent) {
        switch event {
        case .ready:
            withAnimation(.easeOut(duration: 0.15)) { phase = .ready }
            if let id = router.focusHighlight {
                router.focusHighlight = nil
                page.scrollToHighlight(id)
            }
        case .scroll(let fraction):
            activity.interaction(course: lesson.course?.id)
            position.scrolled(to: fraction) { store.savePosition(lesson, position: $0) }
        case .cite(let sourceID, let locator):
            if let source = lesson.course?.source(packageID: sourceID) {
                citation = CitationTarget(source: source, locator: locator)
            }
        case .video(let request):
            video = request
        case .check(let objectiveID, let correct):
            activity.interaction(course: lesson.course?.id)
            store.recordCheck(lesson, objectiveID: objectiveID, correct: correct)
        case .link(let url):
            link = IdentifiedURL(url: url)
        case .selection(let action, let anchor):
            activity.interaction(course: lesson.course?.id)
            page.clearSelection()
            if action == .highlight {
                store.addHighlight(lesson: lesson, anchor: anchor)
                refreshHighlights()
            } else {
                draft = SelectionDraft(action: action, anchor: anchor)
            }
        case .highlightTapped(let id):
            tappedHighlight = store.highlights(lessonID: lesson.id).first { $0.id == id }
        case .failed(let reason):
            phase = .failed(reason)
        }
    }

    private func flush() {
        position.flush { store.savePosition(lesson, position: $0) }
    }

    private var bottomBar: some View {
        let accent = lesson.course?.accent ?? .accentColor
        return VStack(spacing: Spacing.s) {
            ProgressView(value: lesson.progress)
                .tint(accent)
                .accessibilityLabel("Lesson progress")
                .accessibilityValue("\(ProgressMath.percent(lesson.progress)) percent")
            HStack(spacing: Spacing.m) {
                if lesson.isComplete {
                    Button("Completed", systemImage: "checkmark.circle.fill") { store.markIncomplete(lesson) }
                        .buttonStyle(.glass)
                        .accessibilityHint("Marks the lesson as not finished")
                        .accessibilityIdentifier("lesson.completed")
                } else {
                    Button("Mark complete", systemImage: "checkmark") {
                        activity.interaction(course: lesson.course?.id)
                        store.markComplete(lesson)
                    }
                    .buttonStyle(.glass)
                    .disabled(!lesson.hasContent)
                    .accessibilityIdentifier("lesson.markComplete")
                }
                Spacer()
                if let onSessionContinue {
                    Button {
                        flush()
                        onSessionContinue()
                    } label: {
                        Label("Continue session", systemImage: "arrow.right")
                    }
                    .buttonStyle(.glassProminent)
                    .tint(lesson.course?.accentFill)
                    .accessibilityIdentifier("lesson.continueSession")
                } else if let next = lesson.nextInCourse {
                    Button {
                        flush()
                        router.openLesson(next.id, in: tab)
                    } label: {
                        Label("Next lesson", systemImage: "arrow.right")
                    }
                    .buttonStyle(.glassProminent)
                    .tint(lesson.course?.accentFill)
                    .disabled(!(next.module?.state.isOpen ?? false) || !next.hasContent)
                    .accessibilityIdentifier("lesson.next")
                }
            }
        }
        .padding(.horizontal)
        .padding(.vertical, Spacing.s)
        .background(.bar)
    }
}

/// Holds the reading position while the learner scrolls and saves it once scrolling stops.
/// A plain class, not observable: the page reports a position four times a second, and none of that should redraw
/// the lesson. Saving changes the lesson and its course, which redraws every screen that shows them and starts an
/// iCloud export, so it waits for a pause instead of running every few seconds mid-scroll.
@MainActor
final class PositionSaver {
    /// How long scrolling has to stop before the position is saved.
    static let quietPeriod: Duration = .seconds(1.5)

    private var latest: Double?
    private var pending: Task<Void, Never>?

    func scrolled(to fraction: Double, save: @escaping (Double) -> Void) {
        latest = fraction
        pending?.cancel()
        pending = Task { [weak self] in
            try? await Task.sleep(for: Self.quietPeriod)
            guard !Task.isCancelled else { return }
            self?.flush(save)
        }
    }

    /// Saves now (the lesson is closing or the app is leaving the foreground).
    func flush(_ save: (Double) -> Void) {
        pending?.cancel()
        pending = nil
        guard let fraction = latest else { return }
        latest = nil
        save(fraction)
    }
}

/// Placeholder lines while the renderer loads.
private struct LessonSkeleton: View {
    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            ForEach(0..<8, id: \.self) { i in
                RoundedRectangle(cornerRadius: 6)
                    .fill(.quaternary)
                    .frame(height: i == 0 ? 28 : 14)
                    .frame(maxWidth: i % 3 == 2 ? 220 : .infinity, alignment: .leading)
            }
            Spacer()
        }
        .padding()
        .accessibilityLabel("Loading lesson")
    }
}

/// A tapped citation: the source, the locator, and a link to that part of it.
private struct CitationSheet: View {
    let target: CitationTarget
    @State private var openURL: IdentifiedURL?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: Spacing.l) {
                SourceRow(source: target.source, locators: target.locator.isEmpty ? [] : [target.locator])
                if !target.source.aiSummary.isEmpty {
                    Text(target.source.aiSummary).font(.subheadline).foregroundStyle(.secondary)
                }
                if let license = target.source.license {
                    Text("License: \(license)").font(.footnote).foregroundStyle(.secondary)
                }
                if let url = target.source.url(for: target.locator.isEmpty ? nil : target.locator) {
                    Button {
                        openURL = IdentifiedURL(url: url)
                    } label: {
                        Label(target.locator.isEmpty ? "Open source" : "Open \(target.locator)", systemImage: "safari")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.glassProminent)
                }
                Spacer()
            }
            .padding()
            .navigationTitle("Source")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark", role: .confirm) { dismiss() }
                }
            }
        }
        .presentationDetents([.medium, .large])
        .sheet(item: $openURL) { SafariView(url: $0.url).ignoresSafeArea() }
    }
}

/// A note on highlighted text (new or existing).
struct NoteEditor: View {
    let quote: String
    @State var note: String
    var onDelete: (() -> Void)?
    let onSave: (String) -> Void
    @Environment(\.dismiss) private var dismiss

    init(quote: String, note: String, onDelete: (() -> Void)? = nil, onSave: @escaping (String) -> Void) {
        self.quote = quote
        _note = State(initialValue: note)
        self.onDelete = onDelete
        self.onSave = onSave
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Highlighted") { Text(quote).font(.callout).foregroundStyle(.secondary) }
                Section("Note") {
                    TextField("Your note", text: $note, axis: .vertical).lineLimit(3...8)
                        .accessibilityIdentifier("note.text")
                }
                if let onDelete {
                    Section {
                        Button("Remove highlight", role: .destructive) {
                            onDelete()
                            dismiss()
                        }
                    }
                }
            }
            .navigationTitle(onDelete == nil ? "Add note" : "Highlight")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel", systemImage: "xmark", role: .cancel) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save", systemImage: "checkmark", role: .confirm) {
                        onSave(note.trimmingCharacters(in: .whitespacesAndNewlines))
                        dismiss()
                    }
                    .accessibilityIdentifier("note.save")
                }
            }
        }
        .presentationDetents([.medium, .large])
    }
}

#Preview("Lesson") {
    NavigationStack { LessonView(lessonID: PreviewData.course.allLessons[1].id, tab: .courses) }
        .previewEnvironment()
}
