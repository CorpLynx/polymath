import Charts
import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

/// Review due cards, take quizzes, see stats and browse cards.
struct StudyView: View {
    @Environment(Store.self) private var store
    @Query(filter: #Predicate<Course> { $0.statusRaw == "active" }, sort: \Course.createdAt) private var active: [Course]
    @Query private var logs: [ReviewLog]
    @State private var review: ReviewTarget?

    private struct ReviewTarget: Identifiable {
        let courseID: UUID?
        var id: String { courseID?.uuidString ?? "all" }
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    let due = store.dueCards().count
                    Button {
                        review = ReviewTarget(courseID: nil)
                    } label: {
                        LabeledContent {
                            Text(due == 1 ? "1 due" : "\(due) due").monospacedDigit()
                        } label: {
                            Label("Review all due cards", systemImage: "rectangle.stack")
                        }
                    }
                    .disabled(due == 0)
                    .accessibilityIdentifier("study.reviewAll")
                    ForEach(active) { course in
                        let count = store.dueCards(courseID: course.id).count
                        Button {
                            review = ReviewTarget(courseID: course.id)
                        } label: {
                            LabeledContent(course.title, value: count == 1 ? "1 due" : "\(count) due")
                        }
                        .disabled(count == 0)
                    }
                } header: {
                    Text("Review")
                } footer: {
                    Text("Cards come up for review once you've finished their lesson and introduced them in a session.")
                }

                Section("Quizzes") {
                    NavigationLink("All quizzes") { QuizzesView() }
                        .accessibilityIdentifier("study.quizzes")
                }

                Section("Cards") {
                    NavigationLink("Browse and edit cards") { CardBrowserView() }
                        .accessibilityIdentifier("study.cards")
                }

                Section("Stats") {
                    StatsSummary()
                }
            }
            .navigationTitle("Study")
            .id(logs.count)
            .sheet(item: $review) { ReviewQueueView(courseID: $0.courseID) }
        }
    }
}

// MARK: - Stats

private struct StatsSummary: View {
    @Environment(Store.self) private var store

    var body: some View {
        let calendar = store.studyCalendar()
        let now = Date.now
        let cards = store.activeCourses().flatMap(\.allCards).filter { !$0.isSuspended }.map(\.schedulingState)
        let forecast = StudyStats.forecast(cards, from: now, days: 7, calendar: calendar)
        let retention = StudyStats.retention(store.reviewLogs(since: now.addingTimeInterval(-30 * 86_400)))
        let todayKey = calendar.dayKey(for: now)
        let start = DayKey.adding(-83, to: todayKey) ?? todayKey
        let days = store.studyDays(since: start)

        VStack(alignment: .leading, spacing: Spacing.l) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Reviews due, next 7 days").font(.subheadline.weight(.semibold))
                Chart(Array(forecast.enumerated()), id: \.offset) { day in
                    BarMark(x: .value("Day", dayLabel(day.offset, from: now)), y: .value("Reviews", day.element))
                        .foregroundStyle(Color.accentColor)
                        .annotation(position: .top) { Text("\(day.element)").font(.caption2).foregroundStyle(.secondary) }
                }
                .chartYAxis(.hidden)
                .frame(height: 140)
                .accessibilityLabel("Reviews due: " + forecast.enumerated().map { "\(dayLabel($0.offset, from: now)) \($0.element)" }.joined(separator: ", "))
            }
            LabeledContent("Retention, last 30 days") {
                Text(retention.map { "\(ProgressMath.percent($0))%" } ?? "—").monospacedDigit()
            }
            .accessibilityIdentifier("stats.retention")
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Last 12 weeks").font(.subheadline.weight(.semibold))
                Heatmap(days: Dictionary(days.map { ($0.dayKey, $0.minutes) }, uniquingKeysWith: +), endKey: todayKey)
            }
            CourseMinutesChart(days: days)
        }
        .padding(.vertical, Spacing.s)
    }

    private func dayLabel(_ offset: Int, from now: Date) -> String {
        offset == 0 ? String(localized: "Today")
            : (Calendar.current.date(byAdding: .day, value: offset, to: now) ?? now).formatted(.dateTime.weekday(.abbreviated))
    }
}

/// Minutes studied per day, as a grid of weeks (columns) by weekday (rows).
private struct Heatmap: View {
    let days: [String: Double]
    let endKey: String

    var body: some View {
        let keys = (0..<84).reversed().compactMap { DayKey.adding(-$0, to: endKey) }
        let weeks = stride(from: 0, to: keys.count, by: 7).map { Array(keys[$0..<min($0 + 7, keys.count)]) }
        HStack(alignment: .top, spacing: 3) {
            ForEach(weeks, id: \.first) { week in
                VStack(spacing: 3) {
                    ForEach(week, id: \.self) { key in
                        RoundedRectangle(cornerRadius: 3)
                            .fill(Color.accentColor.opacity(level(days[key] ?? 0)))
                            .overlay(RoundedRectangle(cornerRadius: 3).stroke(.quaternary, lineWidth: 0.5))
                            .aspectRatio(1, contentMode: .fit)
                    }
                }
            }
        }
        .accessibilityElement()
        .accessibilityLabel("Studied on \(keys.filter { (days[$0] ?? 0) >= 1 }.count) of the last 84 days")
    }

    private func level(_ minutes: Double) -> Double {
        switch minutes {
        case ..<1: 0.06
        case ..<10: 0.3
        case ..<20: 0.55
        case ..<40: 0.8
        default: 1
        }
    }
}

private struct CourseMinutesChart: View {
    let days: [StudyDay]
    @Environment(Store.self) private var store

    var body: some View {
        let totals = days.reduce(into: [String: Double]()) { acc, day in
            for (id, minutes) in day.courseMinutes { acc[id, default: 0] += minutes }
        }
        let rows = totals.compactMap { id, minutes -> (String, Double)? in
            guard let uuid = UUID(uuidString: id), let course = store.course(id: uuid) else { return nil }
            return (course.title, minutes)
        }.sorted { $0.1 > $1.1 }
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Minutes per course, last 12 weeks").font(.subheadline.weight(.semibold))
                Chart(rows, id: \.0) { row in
                    BarMark(x: .value("Minutes", row.1), y: .value("Course", row.0))
                        .foregroundStyle(Color.accentColor)
                        .annotation(position: .trailing) { Text("\(Int(row.1.rounded()))").font(.caption2) }
                }
                .chartXAxis(.hidden)
                .frame(height: CGFloat(rows.count) * 36 + 8)
            }
        }
    }
}

// MARK: - Quizzes

private struct QuizzesView: View {
    @Environment(Store.self) private var store
    @State private var open: Quiz?

    var body: some View {
        List {
            ForEach(store.allQuizzes()) { quiz in
                let module = quiz.module ?? quiz.lesson?.module
                let available = isAvailable(quiz)
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text(quiz.kind == .gate ? "Gate: \(module?.title ?? "")" : (quiz.lesson?.title ?? "Quiz"))
                        .font(.subheadline.weight(.semibold))
                    Text(module?.course?.title ?? "").font(.caption).foregroundStyle(.secondary)
                    let attempts = (quiz.attempts ?? []).sorted { $0.takenAt > $1.takenAt }
                    if attempts.isEmpty {
                        Text("Not taken yet").font(.caption).foregroundStyle(.secondary)
                    } else {
                        Text(attempts.prefix(3).map { "\(ProgressMath.percent($0.score))%\($0.passed ? " ✓" : "")" }.joined(separator: " · "))
                            .font(.caption).monospacedDigit()
                    }
                    HStack {
                        if let wait = module.flatMap({ quiz.kind == .gate ? store.gateRetakeTime($0) : nil }), wait > .now {
                            Text("Retake from \(wait.formatted(date: .omitted, time: .shortened))").font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button(attempts.isEmpty ? "Take" : "Retake") { open = quiz }
                            .buttonStyle(.glass)
                            .disabled(!available)
                    }
                }
                .padding(.vertical, Spacing.xs)
            }
        }
        .navigationTitle("Quizzes")
        .sheet(item: $open) { QuizSheet(quiz: $0) }
    }

    /// Lesson quizzes open once their lesson is done; gates once every lesson in the module is done and any
    /// 24-hour retake wait is over.
    private func isAvailable(_ quiz: Quiz) -> Bool {
        if let lesson = quiz.lesson { return lesson.isComplete || [.practice, .project].contains(lesson.kind) }
        guard let module = quiz.module, module.state.isOpen else { return false }
        let done = module.orderedLessons.allSatisfy(\.isComplete)
        let waiting = (store.gateRetakeTime(module) ?? .distantPast) > .now
        return done && !waiting && module.gatePassedAt == nil
    }
}

// MARK: - Card browser

private struct CardBrowserView: View {
    @Environment(Store.self) private var store
    @State private var search = ""
    @State private var editing: Card?
    @State private var adding = false

    var body: some View {
        let cards = store.activeCourses().flatMap(\.allCards).filter(matches).sorted { $0.front < $1.front }
        List {
            ForEach(cards) { card in
                Button { editing = card } label: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(card.displayFront).font(.subheadline).foregroundStyle(card.isSuspended ? .secondary : .primary)
                        Text(card.back).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                        Text(status(card)).font(.caption2).foregroundStyle(.secondary)
                    }
                }
                .buttonStyle(.plain)
                .swipeActions {
                    Button(card.isSuspended ? "Unsuspend" : "Suspend") { store.setSuspended(card, !card.isSuspended) }
                        .tint(.orange)
                }
            }
        }
        .overlay {
            if cards.isEmpty { ContentUnavailableView.search(text: search) }
        }
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search cards")
        .navigationTitle("Cards")
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button("Add card", systemImage: "plus") { adding = true }.accessibilityIdentifier("cards.add")
            }
        }
        .sheet(item: $editing) { CardEditor(card: $0) }
        .sheet(isPresented: $adding) { CardEditor() }
    }

    private func matches(_ card: Card) -> Bool {
        search.isEmpty || card.front.localizedCaseInsensitiveContains(search) || card.back.localizedCaseInsensitiveContains(search)
    }

    private func status(_ card: Card) -> String {
        if card.isSuspended { return String(localized: "Suspended") }
        switch card.phase {
        case .new: return String(localized: "New")
        case .learning, .relearning: return String(localized: "Learning")
        case .review:
            return card.due.map { String(localized: "Due \($0.formatted(.relative(presentation: .named)))") } ?? ""
        }
    }
}

#Preview("Study") {
    StudyView().previewEnvironment()
}
