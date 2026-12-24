import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

struct CoursePageView: View {
    let courseID: UUID
    let tab: AppTab
    @Environment(Store.self) private var store

    var body: some View {
        if let course = store.course(id: courseID) {
            CoursePageContent(course: course, tab: tab)
        } else {
            ContentUnavailableView("Course not found", systemImage: "questionmark.folder",
                                   description: Text("It may have been deleted on another device."))
        }
    }
}

private enum CourseSegment: String, CaseIterable, Identifiable {
    case path, library, cards
    var id: Self { self }
    var title: LocalizedStringKey {
        switch self {
        case .path: "Path"
        case .library: "Library"
        case .cards: "Cards"
        }
    }
}

private struct CoursePageContent: View {
    let course: Course
    let tab: AppTab
    @Environment(Router.self) private var router
    @State private var segment: CourseSegment = .path
    @State private var showNotes = false

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: Spacing.xl) {
                header
                Picker("View", selection: $segment) {
                    ForEach(CourseSegment.allCases) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("course.segment")
                switch segment {
                case .path: CoursePathView(course: course, tab: tab)
                case .library: CourseLibraryView(course: course)
                case .cards: CourseCardsView(course: course)
                }
            }
            .padding()
        }
        .navigationTitle(course.title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button("Notes", systemImage: "note.text") { showNotes = true }
                    .accessibilityIdentifier("course.notes")
            }
        }
        .sheet(isPresented: $showNotes) { NotesView(course: course, tab: tab) }
    }

    private var header: some View {
        let snapshot = course.progressSnapshot
        return GlassCard(cornerRadius: Radius.sheet, tint: course.accent.opacity(0.12)) {
            VStack(alignment: .leading, spacing: Spacing.l) {
                HStack(alignment: .center, spacing: Spacing.l) {
                    ProgressRing(progress: ProgressMath.courseProgress(snapshot), accent: course.accent, font: .title2)
                        .frame(width: 104, height: 104)
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Text(course.title).font(.title2.bold())
                        Text("\(course.level.title) · \(course.dailyMinutes) min a day")
                            .font(.subheadline).foregroundStyle(.secondary)
                        Text("Mastery \(ProgressMath.percent(ProgressMath.mastery(snapshot)))%")
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                Text(course.goal).font(.body)
                if let target = course.resumeTarget {
                    Button {
                        router.openLesson(target.lesson.id, in: tab)
                    } label: {
                        Label(target.lesson.progress > 0 ? "Continue: \(target.lesson.title)" : "Start: \(target.lesson.title)",
                              systemImage: "play.fill")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.glassProminent)
                    .tint(course.accentFill)
                    .controlSize(.large)
                    .accessibilityIdentifier("course.continue")
                }
            }
        }
    }
}

extension Level {
    var title: String {
        switch self {
        case .beginner: String(localized: "Beginner")
        case .intermediate: String(localized: "Intermediate")
        case .advanced: String(localized: "Advanced")
        }
    }
}

// MARK: - Path

private struct CoursePathView: View {
    let course: Course
    let tab: AppTab
    @State private var expanded: Set<UUID> = []

    var body: some View {
        LazyVStack(alignment: .leading, spacing: 0) {
            let modules = course.orderedModules
            ForEach(Array(modules.enumerated()), id: \.element.id) { index, module in
                ModuleNode(module: module, accent: course.accent, isLast: index == modules.count - 1,
                           isExpanded: binding(for: module), tab: tab)
            }
        }
        .onAppear {
            // Open the module the learner is working on.
            if expanded.isEmpty, let current = course.orderedModules.first(where: { $0.state.isOpen && $0.state != .mastered }) {
                expanded = [current.id]
            }
        }
    }

    private func binding(for module: Module) -> Binding<Bool> {
        Binding(get: { expanded.contains(module.id) },
                set: { if $0 { expanded.insert(module.id) } else { expanded.remove(module.id) } })
    }
}

private struct ModuleNode: View {
    let module: Module
    let accent: Color
    let isLast: Bool
    @Binding var isExpanded: Bool
    let tab: AppTab
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let lessons = module.orderedLessons
        let state = module.state
        return HStack(alignment: .top, spacing: Spacing.m) {
            VStack(spacing: 0) {
                Image(systemName: state.symbolName)
                    .font(.title3)
                    .foregroundStyle(state == .locked ? Color.secondary : accent)
                    .frame(width: 32, height: 32)
                    .background(.background, in: Circle())
                if !isLast {
                    Rectangle().fill(accent.opacity(0.25)).frame(width: 3).frame(maxHeight: .infinity)
                }
            }
            .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: Spacing.s) {
                Button {
                    withAnimation(reduceMotion ? nil : .snappy) { isExpanded.toggle() }
                } label: {
                    HStack(alignment: .firstTextBaseline) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Module \(module.order)").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                            Text(module.title).font(.headline).multilineTextAlignment(.leading)
                            Text("\(state.title) · \(lessons.count) lessons · \(lessons.reduce(0) { $0 + $1.estMinutes }) min")
                                .font(.footnote).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Image(systemName: "chevron.down")
                            .rotationEffect(.degrees(isExpanded ? 0 : -90))
                            .foregroundStyle(.secondary)
                    }
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityHint(isExpanded ? "Hides the lessons" : "Shows the lessons")
                .accessibilityIdentifier("module.\(module.order)")

                if isExpanded {
                    Text(module.summary).font(.subheadline).foregroundStyle(.secondary)
                    if module.contentStatus == .pending {
                        Label("These lessons are written when you're halfway through the module before.",
                              systemImage: "hourglass")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    VStack(spacing: Spacing.s) {
                        ForEach(lessons) { lesson in
                            LessonRow(lesson: lesson, accent: accent, isOpen: state.isOpen && lesson.hasContent)
                        }
                        GateRow(module: module, lessonsDone: !lessons.isEmpty && lessons.allSatisfy(\.isComplete))
                    }
                }
            }
            .padding(.bottom, Spacing.xl)
        }
    }
}

private struct LessonRow: View {
    let lesson: Lesson
    let accent: Color
    let isOpen: Bool

    var body: some View {
        let content = HStack(spacing: Spacing.m) {
            Image(systemName: lesson.isComplete ? "checkmark.circle.fill" : lesson.kind.symbolName)
                .foregroundStyle(lesson.isComplete ? accent : .secondary)
                .frame(width: 24)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(lesson.title).font(.subheadline.weight(.medium)).multilineTextAlignment(.leading)
                Text("\(lesson.kind.title) · \(lesson.estMinutes) min").font(.caption).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
            if lesson.progress > 0 && !lesson.isComplete {
                ProgressRing(progress: lesson.progress, lineWidth: 3, accent: accent) { EmptyView() }
                    .frame(width: 20, height: 20)
            }
            if !isOpen { Image(systemName: "lock").font(.caption).foregroundStyle(.secondary) }
        }
        .padding(Spacing.m)
        .glassSurface(cornerRadius: Radius.chip)

        if isOpen {
            NavigationLink(value: Route.lesson(lesson.id)) { content }
                .buttonStyle(.plain)
                .accessibilityLabel("\(lesson.title), \(lesson.kind.title), \(lesson.estMinutes) minutes\(lesson.isComplete ? ", completed" : "")")
                .accessibilityIdentifier("lesson.row.\(lesson.title)")
        } else {
            content
                .opacity(0.6)
                .accessibilityElement(children: .combine)
                .accessibilityValue("Locked")
        }
    }
}

private struct GateRow: View {
    let module: Module
    let lessonsDone: Bool
    @Environment(Store.self) private var store
    @State private var open: Quiz?

    private var retakeAt: Date? { store.gateRetakeTime(module).flatMap { $0 > .now ? $0 : nil } }

    private var isOpen: Bool {
        module.state.isOpen && module.gatePassedAt == nil && module.gateQuiz != nil && lessonsDone && retakeAt == nil
    }

    var body: some View {
        Button { open = module.gateQuiz } label: { row }
            .buttonStyle(.plain)
            .disabled(!isOpen)
            .accessibilityIdentifier("module.\(module.order).gate")
            .sheet(item: $open) { QuizSheet(quiz: $0) }
    }

    private var row: some View {
        HStack(spacing: Spacing.m) {
            Image(systemName: module.gatePassedAt != nil ? "checkmark.seal.fill" : "flag.checkered")
                .frame(width: 24).foregroundStyle(.secondary)
            VStack(alignment: .leading, spacing: 2) {
                Text("Gate quiz").font(.subheadline.weight(.medium))
                if module.gatePassedAt != nil {
                    Text("Passed").font(.caption).foregroundStyle(.secondary)
                } else if let retakeAt {
                    Text("Retake from \(retakeAt.formatted(date: .abbreviated, time: .shortened))").font(.caption).foregroundStyle(.secondary)
                } else if let quiz = module.gateQuiz {
                    Text(isOpen ? "\(quiz.questionCount ?? quiz.questions.count) questions · pass with 80%"
                                : "Opens when every lesson above is done")
                        .font(.caption).foregroundStyle(.secondary)
                } else {
                    Text("Written with the module's lessons").font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            if isOpen { Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary) }
        }
        .padding(Spacing.m)
        .glassSurface(cornerRadius: Radius.chip)
        .opacity(isOpen || module.gatePassedAt != nil ? 1 : 0.7)
        .accessibilityElement(children: .combine)
    }
}

// MARK: - Library

private struct CourseLibraryView: View {
    let course: Course
    @State private var openURL: IdentifiedURL?
    @State private var video: VideoRequest?

    private enum Group: Int, CaseIterable {
        case core, readings, simulations, videos, papers, files
        var title: LocalizedStringKey {
            switch self {
            case .core: "Core text"
            case .readings: "Readings"
            case .simulations: "Simulations"
            case .videos: "Videos"
            case .papers: "Papers"
            case .files: "Your files"
            }
        }
    }

    private func group(_ source: Source) -> Group {
        if source.isCore { return .core }
        switch source.kind {
        case .video: return .videos
        case .paper: return .papers
        case .userFile: return .files
        case .simulation: return .simulations
        default: return .readings
        }
    }

    /// Locators the course's lessons use, per source id, in course order (one pass over the lessons).
    private func locatorsUsed() -> [String: [String]] {
        var used: [String: [String]] = [:]
        for ref in course.allLessons.flatMap(\.sourceRefs) where !ref.locator.isEmpty {
            if !(used[ref.sourceID] ?? []).contains(ref.locator) { used[ref.sourceID, default: []].append(ref.locator) }
        }
        return used
    }

    var body: some View {
        let grouped = Dictionary(grouping: course.orderedSources, by: group)
        let used = locatorsUsed()
        VStack(alignment: .leading, spacing: Spacing.xl) {
            ForEach(Group.allCases.filter { grouped[$0] != nil }, id: \.self) { g in
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text(g.title).font(.headline).accessibilityAddTraits(.isHeader)
                    ForEach(grouped[g] ?? []) { source in
                        Button { open(source) } label: { SourceRow(source: source, locators: used[source.packageID] ?? []) }
                            .buttonStyle(.plain)
                    }
                }
            }
        }
        .sheet(item: $openURL) { SafariView(url: $0.url).ignoresSafeArea() }
        .sheet(item: $video) { VideoPlayerSheet(request: $0) }
    }

    private func open(_ source: Source) {
        if source.provider == .youtube, let url = source.url.flatMap(URL.init(string:)),
           let id = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "v" })?.value {
            video = VideoRequest(youtubeID: id, start: 0, end: nil, caption: source.title)
        } else if let url = source.url(for: nil) {
            openURL = IdentifiedURL(url: url)
        }
    }
}

struct SourceRow: View {
    let title: String
    let kind: SourceKind
    let provider: SourceProvider
    let access: SourceAccess
    var locators: [String] = []

    init(source: Source, locators: [String] = []) {
        self.init(title: source.title, kind: source.kind, provider: source.provider, access: source.access,
                  locators: locators)
    }

    /// A source from a package that isn't imported yet (the draft review).
    init(source: SourceDTO, locators: [String] = []) {
        self.init(title: source.title, kind: source.kind, provider: source.provider, access: source.access,
                  locators: locators)
    }

    init(title: String, kind: SourceKind, provider: SourceProvider, access: SourceAccess, locators: [String]) {
        self.title = title
        self.kind = kind
        self.provider = provider
        self.access = access
        self.locators = locators
    }

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            Image(systemName: symbol).foregroundStyle(.secondary).frame(width: 24).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(title).font(.subheadline.weight(.medium)).multilineTextAlignment(.leading)
                HStack(spacing: Spacing.s) {
                    Text(provider.displayName).font(.caption).foregroundStyle(.secondary)
                    AccessBadge(access: access)
                }
                if !locators.isEmpty {
                    Text("Used: \(locators.joined(separator: ", "))").font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
            Image(systemName: "arrow.up.right").font(.caption).foregroundStyle(.secondary).accessibilityHidden(true)
        }
        .padding(Spacing.m)
        .glassSurface(cornerRadius: Radius.chip)
        .accessibilityElement(children: .combine)
    }

    private var symbol: String {
        switch kind {
        case .textbook, .book: "book.closed"
        case .video: "play.rectangle"
        case .paper: "doc.text"
        case .simulation: "atom"
        case .userFile: "doc"
        case .article, .course: "newspaper"
        }
    }
}

// MARK: - Cards

private struct CourseCardsView: View {
    let course: Course
    @State private var reviewing = false
    @State private var adding = false

    var body: some View {
        let cards = course.allCards.sorted { $0.createdAt < $1.createdAt }
        let lessons = course.allLessons
        let unlocked = lessons.filter(\.isComplete).flatMap { $0.cards ?? [] }
        let due = cards.filter { $0.isDue(at: .now) }.count
        LazyVStack(alignment: .leading, spacing: Spacing.m) {
            GlassCard {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text("\(cards.count) cards").font(.headline)
                    Text("\(due) due · \(unlocked.count) from finished lessons").font(.subheadline).foregroundStyle(.secondary)
                    Text("New cards join your reviews after you finish their lesson.")
                        .font(.footnote).foregroundStyle(.secondary)
                    HStack {
                        Button("Review") { reviewing = true }
                            .buttonStyle(.glassProminent)
                            .tint(course.accentFill)
                            .disabled(due == 0)
                            .accessibilityIdentifier("course.review")
                        Button("Add card", systemImage: "plus") { adding = true }.buttonStyle(.glass)
                    }
                    .padding(.top, Spacing.xs)
                }
            }
            .sheet(isPresented: $reviewing) { ReviewQueueView(courseID: course.id) }
            .sheet(isPresented: $adding) { CardEditor(lesson: course.nextLesson ?? course.allLessons.first) }
            ForEach(lessons.filter { !($0.cards ?? []).isEmpty }) { lesson in
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text(lesson.title).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                    ForEach((lesson.cards ?? []).sorted { ($0.packageID ?? "") < ($1.packageID ?? "") }) { card in
                        VStack(alignment: .leading, spacing: Spacing.xs) {
                            Text(card.displayFront).font(.subheadline)
                            Text(card.back).font(.footnote).foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(Spacing.m)
                        .glassSurface(cornerRadius: Radius.chip)
                        .accessibilityElement(children: .combine)
                    }
                }
            }
        }
    }
}

extension Card {
    /// Cloze deletions shown as blanks: "The {{c1::atomic number}} is…" -> "The [...] is…".
    var displayFront: String {
        front.replacing(/\{\{c\d+::(.*?)(::.*?)?\}\}/) { _ in "[…]" }
    }
}

struct IdentifiedURL: Identifiable {
    let url: URL
    var id: String { url.absoluteString }
}

#Preview("Course page") {
    NavigationStack { CoursePageView(courseID: PreviewData.course.id, tab: .courses) }
        .previewEnvironment()
}

#Preview("Course page, dark, large text") {
    NavigationStack { CoursePageView(courseID: PreviewData.course.id, tab: .courses) }
        .previewEnvironment()
        .preferredColorScheme(.dark)
        .dynamicTypeSize(.accessibility2)
}
