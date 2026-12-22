import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

/// What to do right now: today's goal and streak, the planned session, Continue, and each course.
struct TodayView: View {
    @Binding var showSettings: Bool
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Query(filter: #Predicate<Course> { $0.statusRaw == "active" }, sort: \Course.createdAt) private var active: [Course]
    @Query private var days: [StudyDay]
    @Query private var logs: [ReviewLog]
    @Query private var profiles: [LearnerProfile]
    /// Lives outside the refreshing content below, so saving study time mid-session can't reset it.
    @State private var session: PlannedSession?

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
                            TodayHeader(greeting: greeting)
                            if let offer = store.catchUpOffer() { CatchUpCard(plan: offer) }
                            SessionCard { session = PlannedSession(items: $0) }
                            if let course = store.mostRecentCourse(), let target = course.resumeTarget {
                                ContinueCard(course: course, lesson: target.lesson)
                            }
                            if active.count > BudgetSplit.suggestPausingAbove {
                                Label("You have \(active.count) active courses. Pausing one gives the others more time each day.",
                                      systemImage: "pause.circle")
                                    .font(.footnote).foregroundStyle(.secondary)
                            }
                            Text("Your courses").font(.headline).padding(.top, Spacing.s).accessibilityAddTraits(.isHeader)
                            ForEach(active) { CourseRow(course: $0) }
                        }
                        .padding()
                        // Re-read the plan when study days, reviews or the catch-up setting change.
                        .id(TodayRefreshKey(days: days.count, logs: logs.count, minutes: days.reduce(0) { $0 + $1.minutes },
                                            catchUp: profiles.first?.catchUpStartedAt))
                    }
                }
            }
        }
        .navigationTitle("Today")
        .toolbar { SettingsToolbarButton(showSettings: $showSettings) }
        .routeDestinations(tab: .today)
        .fullScreenCover(item: $session) { SessionPlayerView(items: $0.items) }
    }

    private var greeting: String {
        switch Calendar.current.component(.hour, from: .now) {
        case 4..<12: String(localized: "Good morning")
        case 12..<18: String(localized: "Good afternoon")
        default: String(localized: "Good evening")
        }
    }
}

private struct TodayRefreshKey: Hashable {
    var days: Int, logs: Int, minutes: Double
    var catchUp: Date?
}

private struct TodayHeader: View {
    let greeting: String
    @Environment(Store.self) private var store

    var body: some View {
        let profile = store.profile()
        let minutes = store.studyDay().minutes
        let streak = store.streak()
        HStack(alignment: .center, spacing: Spacing.l) {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(greeting).font(.title3.weight(.semibold))
                Label {
                    switch streak.current {
                    case 0: Text("Start a streak today")
                    case 1: Text("1-day streak")
                    default: Text("\(streak.current)-day streak")
                    }
                } icon: {
                    Image(systemName: streak.studiedToday ? "flame.fill" : "flame").foregroundStyle(.orange)
                }
                .font(.subheadline)
                .accessibilityIdentifier("today.streak")
                if streak.freezes > 0 {
                    Label(streak.freezes == 1 ? "1 streak freeze saved" : "\(streak.freezes) streak freezes saved",
                          systemImage: "snowflake")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            ProgressRing(progress: min(1, minutes / Double(max(profile.dailyGoalMinutes, 1))), lineWidth: RingWidth.row,
                         accent: .accentColor) {
                VStack(spacing: 0) {
                    Text("\(Int(minutes.rounded(.down)))").font(.headline).monospacedDigit()
                    Text("of \(profile.dailyGoalMinutes)").font(.caption2).foregroundStyle(.secondary)
                }
            }
            .frame(width: 64, height: 64)
            .accessibilityLabel("Today's goal: \(Int(minutes)) of \(profile.dailyGoalMinutes) minutes")
        }
    }
}

private struct SessionCard: View {
    let onStart: ([SessionItem]) -> Void
    @Environment(Store.self) private var store

    var body: some View {
        let (items, snapshot) = store.planSession()
        GlassCard(cornerRadius: Radius.sheet) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Text("Today's session").font(.caption.weight(.semibold)).foregroundStyle(.secondary).textCase(.uppercase)
                if items.isEmpty {
                    Text("You're all caught up").font(.headline)
                    Text("Nothing is due right now. Come back tomorrow, or open a course to read ahead.")
                        .font(.subheadline).foregroundStyle(.secondary)
                } else {
                    Text(Self.summary(items, snapshot: snapshot)).font(.headline)
                        .accessibilityIdentifier("today.sessionSummary")
                    Button {
                        onStart(items)
                    } label: {
                        Label("Start session", systemImage: "play.fill").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.glassProminent)
                    .controlSize(.large)
                    .accessibilityIdentifier("today.start")
                }
            }
        }
    }

    /// "18 min · 24 reviews · 1 lesson · 1 quiz"
    static func summary(_ items: [SessionItem], snapshot: StudySnapshot) -> String {
        var reviews = 0, newCards = 0, lessons = 0, quizzes = 0
        for item in items {
            switch item {
            case .review: reviews += 1
            case .newCard: newCards += 1
            case .lesson: lessons += 1
            case .lessonQuiz, .gateQuiz: quizzes += 1
            }
        }
        let minutes = max(1, Int((SessionPlanner.estimatedSeconds(items, snapshot: snapshot) / 60).rounded()))
        var parts = [String(localized: "\(minutes) min")]
        if reviews > 0 { parts.append(String(localized: "\(reviews) reviews")) }
        if newCards > 0 { parts.append(String(localized: "\(newCards) new cards")) }
        if lessons > 0 { parts.append(lessons == 1 ? String(localized: "1 lesson") : String(localized: "\(lessons) lessons")) }
        if quizzes > 0 { parts.append(quizzes == 1 ? String(localized: "1 quiz") : String(localized: "\(quizzes) quizzes")) }
        return parts.joined(separator: " · ")
    }
}

private struct PlannedSession: Identifiable {
    let items: [SessionItem]
    let id = UUID()
}

private struct CatchUpCard: View {
    let plan: CatchUpPlan
    @Environment(Store.self) private var store

    var body: some View {
        GlassCard(tint: .orange.opacity(0.12)) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Label("Welcome back", systemImage: "arrow.uturn.backward.circle").font(.headline)
                Text("\(plan.backlog) reviews piled up. A catch-up plan spreads them over \(plan.days) days, most overdue first, and pauses new lessons until you're back on track.")
                    .font(.subheadline).foregroundStyle(.secondary)
                Button("Start catch-up plan") { store.startCatchUp() }
                    .buttonStyle(.glass)
                    .accessibilityIdentifier("today.catchUp")
            }
        }
    }
}

private struct ContinueCard: View {
    let course: Course
    let lesson: Lesson
    @Environment(Router.self) private var router

    var body: some View {
        GlassCard(cornerRadius: Radius.card, tint: course.accent.opacity(0.14)) {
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
                .buttonStyle(.glass)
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
                    let due = course.allCards.filter { $0.isDue(at: .now) }.count
                    Text(due == 1 ? "1 card due" : "\(due) cards due").font(.caption).foregroundStyle(.secondary)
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
