import PolymathCore
import PolymathData
import SwiftUI

struct LessonView: View {
    let lessonID: UUID
    let tab: AppTab
    @Environment(Store.self) private var store

    var body: some View {
        if let lesson = store.lesson(id: lessonID) {
            LessonContent(lesson: lesson, tab: tab)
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

private struct LessonContent: View {
    let lesson: Lesson
    let tab: AppTab
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @State private var phase: Phase = .loading
    @State private var pendingSave: Task<Void, Never>?
    @State private var latestFraction: Double?
    @State private var citation: CitationTarget?
    @State private var video: VideoRequest?
    @State private var link: IdentifiedURL?
    @State private var completedFeedback = false
    @State private var attempt = 0

    enum Phase: Equatable { case loading, ready, failed(String) }

    /// Positions save at most every 2 seconds while scrolling, and immediately when the lesson closes.
    static let saveDelay: Duration = .seconds(2)

    var body: some View {
        ZStack {
            if let markdown = lesson.bodyMarkdown {
                LessonWebView(payload: payload(markdown), onEvent: handle)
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
        .onAppear { store.didOpen(lesson) }
        .onDisappear(perform: flush)
        .sheet(item: $citation) { CitationSheet(target: $0) }
        .sheet(item: $video) { request in
            VideoPlayerSheet(request: request) { fraction in store.saveWatchProgress(lesson, fraction: fraction) }
        }
        .sheet(item: $link) { SafariView(url: $0.url).ignoresSafeArea() }
        .onChange(of: lesson.isComplete) { _, done in if done { completedFeedback.toggle() } }
    }

    private func payload(_ markdown: String) -> LessonPayload {
        let sources = Dictionary(uniqueKeysWithValues: (lesson.course?.sources ?? []).map { ($0.packageID, $0.title) })
        return LessonPayload(markdown: markdown, position: lesson.position, language: lesson.course?.language ?? "en",
                             accentHue: lesson.course?.accentHue ?? 0.6, serif: false, sources: sources)
    }

    private func handle(_ event: LessonEvent) {
        switch event {
        case .ready:
            withAnimation(.easeOut(duration: 0.15)) { phase = .ready }
        case .scroll(let fraction):
            latestFraction = fraction
            guard pendingSave == nil else { return }
            pendingSave = Task {
                try? await Task.sleep(for: Self.saveDelay)
                guard !Task.isCancelled else { return }
                flushPosition()
            }
        case .cite(let sourceID, let locator):
            if let source = lesson.course?.source(packageID: sourceID) {
                citation = CitationTarget(source: source, locator: locator)
            }
        case .video(let request):
            video = request
        case .check:
            break  // feeds objective mastery with the study engine (M2)
        case .link(let url):
            link = IdentifiedURL(url: url)
        case .failed(let reason):
            phase = .failed(reason)
        }
    }

    private func flushPosition() {
        pendingSave = nil
        if let fraction = latestFraction {
            latestFraction = nil
            store.savePosition(lesson, position: fraction)
        }
    }

    private func flush() {
        pendingSave?.cancel()
        flushPosition()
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
                    Button("Mark complete", systemImage: "checkmark") { store.markComplete(lesson) }
                        .buttonStyle(.glass)
                        .disabled(!lesson.hasContent)
                        .accessibilityIdentifier("lesson.markComplete")
                }
                Spacer()
                if let next = lesson.nextInCourse {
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

#Preview("Lesson") {
    NavigationStack { LessonView(lessonID: PreviewData.course.allLessons[1].id, tab: .courses) }
        .previewEnvironment()
}
