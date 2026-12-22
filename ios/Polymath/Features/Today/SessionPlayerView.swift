import PolymathCore
import PolymathData
import SwiftUI

/// The planned session, full screen: reviews, a lesson, new cards and quizzes in the planner's order, a thin
/// progress bar, then a summary with minutes, accuracy and streak.
struct SessionPlayerView: View {
    let items: [SessionItem]
    @Environment(Store.self) private var store
    @Environment(ActivityTracker.self) private var activity
    @Environment(\.dismiss) private var dismiss
    @State private var index = 0
    @State private var ratings: [Rating] = []
    @State private var summary: SessionSummary?
    @State private var confirmEnd = false

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                ProgressView(value: Double(min(index, items.count)), total: Double(max(items.count, 1)))
                    .progressViewStyle(.linear)
                    .padding(.horizontal)
                    .accessibilityLabel("Session progress")
                    .accessibilityValue("\(min(index, items.count)) of \(items.count) done")
                    .accessibilityIdentifier("session.progress")
                Group {
                    if let summary {
                        SessionSummaryView(summary: summary) { dismiss() }
                    } else if index < items.count {
                        step(items[index]).id(index)
                    }
                }
                .frame(maxHeight: .infinity)
            }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if summary == nil {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("End session", systemImage: "xmark") { confirmEnd = true }
                            .accessibilityIdentifier("session.end")
                    }
                    ToolbarItem(placement: .principal) {
                        Text(stepTitle).font(.subheadline.weight(.semibold))
                    }
                }
            }
            .confirmationDialog("End the session now?", isPresented: $confirmEnd, titleVisibility: .visible) {
                Button("End session", role: .destructive) { finish(completed: false) }
                Button("Keep going", role: .cancel) {}
            } message: {
                Text("What you've done so far is saved.")
            }
        }
        .onAppear { activity.startSession() }
    }

    @ViewBuilder private func step(_ item: SessionItem) -> some View {
        switch item {
        case .review(let id, _), .newCard(let id, _):
            if let card = store.card(id: id) {
                ReviewCardStep(card: card, isNew: { if case .newCard = item { true } else { false } }()) { rating in
                    ratings.append(rating)
                    advance()
                }
                .padding()
            } else {
                Color.clear.onAppear(perform: advance)
            }
        case .lesson(let id, _):
            LessonView(lessonID: id, tab: .today, onSessionContinue: advance)
        case .lessonQuiz(let id, _, _), .gateQuiz(let id, _, _):
            if let quiz = store.quiz(id: id) {
                QuizView(quiz: quiz) { _ in advance() }.padding()
            } else {
                Color.clear.onAppear(perform: advance)
            }
        }
    }

    private var stepTitle: String {
        guard index < items.count else { return "" }
        switch items[index] {
        case .review: return String(localized: "Review")
        case .newCard: return String(localized: "New card")
        case .lesson: return String(localized: "Lesson")
        case .lessonQuiz: return String(localized: "Lesson quiz")
        case .gateQuiz: return String(localized: "Gate quiz")
        }
    }

    private func advance() {
        if index + 1 >= items.count {
            finish(completed: true)
        } else {
            withAnimation { index += 1 }
        }
    }

    private func finish(completed: Bool) {
        let seconds = activity.endSession()
        if completed { store.completeSession() }
        let accuracy = ratings.isEmpty ? nil : Double(ratings.filter { $0 != .again }.count) / Double(ratings.count)
        withAnimation { summary = SessionSummary(seconds: seconds, cards: ratings.count, accuracy: accuracy,
                                                 streak: store.streak().current, completed: completed) }
        index = items.count
        Task { await NotificationService.reschedule(store: store) }
    }
}

struct SessionSummary: Equatable {
    var seconds: TimeInterval
    var cards: Int
    var accuracy: Double?
    var streak: Int
    var completed: Bool
}

private struct SessionSummaryView: View {
    let summary: SessionSummary
    let onDone: () -> Void

    var body: some View {
        VStack(spacing: Spacing.xl) {
            Spacer()
            Celebration(isOn: summary.completed)
                .frame(width: 140, height: 140)
            Text(summary.completed ? "Session complete" : "Session saved").font(.title.bold())
                .accessibilityIdentifier("session.summary")
            HStack(spacing: Spacing.xl) {
                stat("\(max(1, Int((summary.seconds / 60).rounded())))", "minutes")
                stat("\(summary.cards)", "cards")
                if let accuracy = summary.accuracy { stat("\(ProgressMath.percent(accuracy))%", "remembered") }
                stat("\(summary.streak)", summary.streak == 1 ? "day streak" : "days streak")
            }
            Spacer()
            Button(action: onDone) { Text("Done").frame(maxWidth: .infinity) }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .padding()
                .accessibilityIdentifier("session.done")
        }
        .padding()
        .sensoryFeedback(.success, trigger: summary.completed)
    }

    private func stat(_ value: String, _ label: LocalizedStringKey) -> some View {
        VStack(spacing: 2) {
            Text(value).font(.title2.bold()).monospacedDigit()
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }
}

/// A short keyframe celebration (under 1.2 s): the ring scales and glows and a burst of particles flies out.
/// With Reduce Motion it simply fades in.
struct Celebration: View {
    let isOn: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var trigger = 0

    private struct Values {
        var scale = 0.6
        var glow = 0.0
        var burst = 0.0
    }

    var body: some View {
        ZStack {
            if reduceMotion {
                ring.transition(.opacity)
            } else {
                ring
                    .keyframeAnimator(initialValue: Values(), trigger: trigger) { content, v in
                        content
                            .scaleEffect(v.scale)
                            .shadow(color: .accentColor.opacity(v.glow), radius: 24 * v.glow)
                            .overlay { Particles(t: v.burst) }
                    } keyframes: { _ in
                        KeyframeTrack(\.scale) {
                            SpringKeyframe(1.12, duration: 0.45, spring: .bouncy)
                            SpringKeyframe(1.0, duration: 0.35)
                        }
                        KeyframeTrack(\.glow) {
                            LinearKeyframe(0.9, duration: 0.35)
                            LinearKeyframe(0, duration: 0.6)
                        }
                        KeyframeTrack(\.burst) {
                            CubicKeyframe(1, duration: 0.9)
                        }
                    }
            }
        }
        .onAppear { if isOn { trigger += 1 } }
        .accessibilityHidden(true)
    }

    private var ring: some View {
        ZStack {
            Circle().stroke(Color.accentColor.opacity(0.2), lineWidth: 12)
            Circle().trim(from: 0, to: isOn ? 1 : 0.6).stroke(Color.accentColor, style: StrokeStyle(lineWidth: 12, lineCap: .round))
                .rotationEffect(.degrees(-90))
            Image(systemName: isOn ? "checkmark" : "pause.fill").font(.system(size: 44, weight: .bold)).foregroundStyle(.tint)
        }
    }
}

/// The celebration's burst; nonisolated because keyframe content builds outside the main actor.
nonisolated private struct Particles: View {
    let t: Double

    var body: some View {
        ZStack {
            ForEach(0..<12, id: \.self) { i in
                let angle = Double(i) / 12 * 2 * .pi
                Circle()
                    .fill(i.isMultiple(of: 2) ? Color.accentColor : .orange)
                    .frame(width: 8, height: 8)
                    .offset(x: cos(angle) * 95 * t, y: sin(angle) * 95 * t)
                    .opacity(t > 0 && t < 1 ? 1 - t : 0)
            }
        }
    }
}
