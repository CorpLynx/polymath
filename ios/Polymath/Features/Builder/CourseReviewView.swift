import PolymathCore
import SwiftUI

/// The finished draft before it becomes a course: how long it takes, its modules and lessons, sources, one fully
/// written sample lesson and the build's notes. Accept imports it; Discard deletes it. (Per-item tweaks and
/// Revise come later.)
struct CourseReviewView: View {
    let package: CoursePackage
    /// Warnings streamed during the build; the package's build report has the final list.
    var buildWarnings: [String] = []
    let accept: () -> Void
    let discard: () -> Void
    @State private var expanded: Set<String> = []
    @State private var sampleLesson: LessonDTO?
    @State private var openURL: IdentifiedURL?
    @State private var confirmDiscard = false

    private var course: CourseInfoDTO { package.course }
    private var accent: Color { Color(accentHue: course.accentHue) }
    private var modules: [ModuleDTO] { package.modules.sorted { $0.order < $1.order } }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                header
                modulesSection
                if let sample { sampleSection(sample) }
                sourcesSection
                if !warnings.isEmpty { warningsSection }
            }
            .padding()
        }
        .safeAreaInset(edge: .bottom) { actions }
        .sheet(item: $sampleLesson) { SampleLessonSheet(lesson: $0, package: package) }
        .sheet(item: $openURL) { SafariView(url: $0.url).ignoresSafeArea() }
        .confirmationDialog("Discard this draft?", isPresented: $confirmDiscard, titleVisibility: .visible) {
            Button("Discard draft", role: .destructive, action: discard)
                .accessibilityIdentifier("review.confirmDiscard")
        } message: {
            Text("The draft and its build are deleted. This can't be undone.")
        }
        .onAppear {
            if expanded.isEmpty, let first = modules.first { expanded = [first.id] }
        }
    }

    // MARK: Header

    private var header: some View {
        GlassCard(cornerRadius: Radius.sheet, tint: accent.opacity(0.12)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                HStack(alignment: .top, spacing: Spacing.m) {
                    Image(systemName: course.symbolName)
                        .font(.largeTitle)
                        .foregroundStyle(accent)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Text("Draft ready to review").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        Text(course.title).font(.title2.bold())
                        Text("\(course.level.title) · \(modules.count) modules · \(lessonCount) lessons")
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                Text(course.goal).font(.body)
                Label(durationSummary, systemImage: "clock")
                    .font(.subheadline.weight(.medium))
                    .accessibilityIdentifier("review.summary")
            }
        }
    }

    private var lessonCount: Int { modules.reduce(0) { $0 + $1.lessons.count } }

    /// "4 hours in total, about 2 weeks at 20 minutes a day"
    private var durationSummary: String {
        let hours = course.estimatedHours.formatted(.number.precision(.fractionLength(0...1)))
        let weeks = CourseEstimate.weeks(hours: course.estimatedHours, dailyMinutes: course.dailyMinutes)
        return weeks == 1
            ? String(localized: "\(hours) hours in total, about 1 week at \(course.dailyMinutes) minutes a day")
            : String(localized: "\(hours) hours in total, about \(weeks) weeks at \(course.dailyMinutes) minutes a day")
    }

    // MARK: Modules

    private var modulesSection: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Text("Modules").font(.title3.weight(.semibold)).accessibilityAddTraits(.isHeader)
            ForEach(modules) { module in
                ReviewModuleRow(module: module, accent: accent, isExpanded: binding(module.id))
            }
        }
    }

    private func binding(_ id: String) -> Binding<Bool> {
        Binding(get: { expanded.contains(id) },
                set: { if $0 { expanded.insert(id) } else { expanded.remove(id) } })
    }

    // MARK: Sample lesson

    /// The first lesson that's fully written.
    private var sample: LessonDTO? {
        modules.filter { $0.contentStatus == .ready }.flatMap(\.lessons).first { $0.bodyMarkdown != nil }
    }

    private func sampleSection(_ lesson: LessonDTO) -> some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Text("Sample lesson").font(.title3.weight(.semibold)).accessibilityAddTraits(.isHeader)
            GlassCard {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    HStack {
                        Label(lesson.kind.title, systemImage: lesson.kind.symbolName)
                            .font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        Spacer()
                        if lesson.isAIWritten { AIWrittenBadge() }
                    }
                    Text(lesson.title).font(.headline)
                    Text("\(lesson.estMinutes) min").font(.subheadline).foregroundStyle(.secondary)
                    Button {
                        sampleLesson = lesson
                    } label: {
                        Label("Read the sample lesson", systemImage: "book").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.glass)
                    .padding(.top, Spacing.xs)
                    .accessibilityIdentifier("review.sampleLesson")
                }
            }
        }
    }

    // MARK: Sources

    private var sourcesSection: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            Text("Sources").font(.title3.weight(.semibold)).accessibilityAddTraits(.isHeader)
            ForEach(package.sources.sorted { ($0.isCore ? 0 : 1, $0.title) < ($1.isCore ? 0 : 1, $1.title) }) { source in
                Button {
                    if let url = source.url.flatMap(URL.init(string:)) { openURL = IdentifiedURL(url: url) }
                } label: {
                    SourceRow(source: source)
                }
                .buttonStyle(.plain)
                .disabled(source.url == nil)
                .accessibilityIdentifier("review.source.\(source.title)")
            }
        }
    }

    // MARK: Warnings

    private var warnings: [String] {
        var all: [String] = []
        for w in buildWarnings + package.buildReport.warnings where !all.contains(w) { all.append(w) }
        return all
    }

    private var warningsSection: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Text("Notes from the build").font(.title3.weight(.semibold)).accessibilityAddTraits(.isHeader)
            ForEach(warnings, id: \.self) { warning in
                Label(warning, systemImage: "exclamationmark.triangle")
                    .font(.subheadline)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(Spacing.m)
                    .glassSurface(cornerRadius: Radius.chip)
            }
            if !package.buildReport.rejectedSources.isEmpty {
                Text("\(package.buildReport.rejectedSources.count) sources were checked and left out.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("review.warnings")
    }

    // MARK: Actions

    private var actions: some View {
        HStack(spacing: Spacing.m) {
            Button("Discard", systemImage: "trash", role: .destructive) { confirmDiscard = true }
                .buttonStyle(.glass)
                .controlSize(.large)
                .accessibilityIdentifier("review.discard")
            Button(action: accept) {
                Label("Accept", systemImage: "checkmark").frame(maxWidth: .infinity)
            }
            .buttonStyle(.glassProminent)
            .tint(Color(accentHue: course.accentHue, role: .fill))
            .controlSize(.large)
            .accessibilityIdentifier("review.accept")
        }
        .padding(.horizontal)
        .padding(.vertical, Spacing.s)
        .background(.bar)
    }
}

/// A module in the review, collapsible to its lessons.
private struct ReviewModuleRow: View {
    let module: ModuleDTO
    let accent: Color
    @Binding var isExpanded: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            Button {
                withAnimation(reduceMotion ? nil : .snappy) { isExpanded.toggle() }
            } label: {
                HStack(alignment: .firstTextBaseline) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Module \(module.order)").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        Text(module.title).font(.headline).multilineTextAlignment(.leading)
                        Text("\(module.lessons.count) lessons · \(module.lessons.reduce(0) { $0 + $1.estMinutes }) min")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Image(systemName: "chevron.down")
                        .rotationEffect(.degrees(isExpanded ? 0 : -90))
                        .foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityValue(isExpanded ? Text("Expanded") : Text("Collapsed"))
            .accessibilityHint(isExpanded ? Text("Hides the lessons") : Text("Shows the lessons"))
            .accessibilityIdentifier("review.module.\(module.order)")

            if isExpanded {
                Text(module.summary).font(.subheadline).foregroundStyle(.secondary)
                if module.contentStatus == .pending {
                    Label("These lessons are written when you're halfway through the module before.",
                          systemImage: "hourglass")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                ForEach(module.lessons) { lesson in
                    HStack(spacing: Spacing.m) {
                        Image(systemName: lesson.kind.symbolName).foregroundStyle(accent).frame(width: 24)
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(lesson.title).font(.subheadline.weight(.medium)).multilineTextAlignment(.leading)
                            Text("\(lesson.kind.title) · \(lesson.estMinutes) min").font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(Spacing.m)
                    .glassSurface(cornerRadius: Radius.chip)
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("review.lesson.\(lesson.title)")
                }
                if let gate = module.gateQuiz {
                    Label("Gate quiz · \(gate.questionCount ?? gate.questions.count) questions", systemImage: "flag.checkered")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, Spacing.m)
                }
            }
        }
        .padding(Spacing.l)
        .glassSurface(cornerRadius: Radius.card)
    }
}

/// The sample lesson, rendered offline like any lesson.
struct SampleLessonSheet: View {
    let lesson: LessonDTO
    let package: CoursePackage
    @Environment(\.dismiss) private var dismiss
    @State private var phase: Phase = .loading
    @State private var video: VideoRequest?
    @State private var link: IdentifiedURL?
    @State private var attempt = 0

    private enum Phase: Equatable { case loading, ready, failed(String) }

    var body: some View {
        NavigationStack {
            ZStack {
                if let markdown = lesson.bodyMarkdown {
                    LessonWebView(payload: payload(markdown), onEvent: handle)
                        .id(attempt)
                        .opacity(phase == .ready ? 1 : 0)
                        .ignoresSafeArea(edges: .bottom)
                }
                switch phase {
                case .loading:
                    ProgressView("Loading lesson")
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
                case .ready:
                    EmptyView()
                }
            }
            .navigationTitle(lesson.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if lesson.isAIWritten {
                    ToolbarItem(placement: .topBarLeading) { AIWrittenBadge() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark", role: .confirm) { dismiss() }
                        .accessibilityIdentifier("sample.done")
                }
            }
        }
        .sheet(item: $video) { VideoPlayerSheet(request: $0) }
        .sheet(item: $link) { SafariView(url: $0.url).ignoresSafeArea() }
    }

    private func payload(_ markdown: String) -> LessonPayload {
        let sources = Dictionary(package.sources.map { ($0.id, $0.title) }, uniquingKeysWith: { first, _ in first })
        return LessonPayload(markdown: markdown, position: 0, language: package.course.language,
                             accentHue: package.course.accentHue, serif: false, sources: sources)
    }

    private func handle(_ event: LessonEvent) {
        switch event {
        case .ready: phase = .ready
        case .failed(let reason): phase = .failed(reason)
        case .video(let request): video = request
        case .link(let url): link = IdentifiedURL(url: url)
        case .cite(let sourceID, _):
            if let url = package.sources.first(where: { $0.id == sourceID })?.url.flatMap(URL.init(string:)) {
                link = IdentifiedURL(url: url)
            }
        case .scroll, .check, .selection, .highlightTapped: break
        }
    }
}

#Preview("Review") {
    NavigationStack {
        CourseReviewView(package: PreviewData.samplePackage, buildWarnings: ["2 videos unavailable; replaced"],
                         accept: {}, discard: {})
            .navigationTitle("Intro Chemistry")
            .navigationBarTitleDisplayMode(.inline)
    }
    .previewEnvironment()
}

#Preview("Review, dark, large text") {
    NavigationStack {
        CourseReviewView(package: PreviewData.samplePackage, accept: {}, discard: {})
    }
    .previewEnvironment()
    .preferredColorScheme(.dark)
    .dynamicTypeSize(.accessibility2)
}
