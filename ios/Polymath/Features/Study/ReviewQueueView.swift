import PolymathCore
import PolymathData
import SwiftUI

/// Reviews a list of cards: show the front, flip, rate. Used by the session player and by Study's Review.
struct ReviewCardStep: View {
    let card: Card
    let isNew: Bool
    let onRated: (Rating) -> Void
    @Environment(Store.self) private var store
    @Environment(ActivityTracker.self) private var activity
    @State private var flipped = false
    @State private var typed = ""
    @State private var shownAt = Date.now
    @State private var ratingFeedback = 0

    var body: some View {
        VStack(spacing: Spacing.xl) {
            FlashcardView(card: card, isNew: isNew, isFlipped: $flipped, typedAnswer: $typed) { reveal() }
                .onTapGesture { if !flipped { reveal() } }
                .accessibilityAction(named: "Show answer") { reveal() }
            if flipped {
                RatingBar(intervals: store.previewIntervals(card)) { rating in
                    activity.interaction(course: card.lesson?.course?.id)
                    store.review(card, rating: rating, durationMs: Int(Date.now.timeIntervalSince(shownAt) * 1000))
                    ratingFeedback += 1
                    onRated(rating)
                }
                .transition(.opacity)
            } else {
                Button {
                    reveal()
                } label: {
                    Text("Show answer").frame(maxWidth: .infinity)
                }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .accessibilityIdentifier("review.show")
            }
        }
        .sensoryFeedback(.impact(weight: .light), trigger: ratingFeedback)
        .onChange(of: card.id) {
            flipped = false
            typed = ""
            shownAt = .now
        }
    }

    private func reveal() {
        activity.interaction(course: card.lesson?.course?.id)
        flipped = true
    }
}

/// Study tab's Review: every due card (or one course's), then a short summary.
struct ReviewQueueView: View {
    let courseID: UUID?
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var queue: [Card] = []
    @State private var index = 0
    @State private var ratings: [Rating] = []
    @State private var loaded = false

    var body: some View {
        NavigationStack {
            Group {
                if !loaded {
                    ProgressView()
                } else if queue.isEmpty {
                    ContentUnavailableView("Nothing due", systemImage: "checkmark.circle",
                                           description: Text("You're up to date. New cards appear after you finish lessons."))
                } else if index < queue.count {
                    VStack(spacing: Spacing.l) {
                        ProgressView(value: Double(index), total: Double(queue.count))
                            .accessibilityLabel("Reviewed \(index) of \(queue.count)")
                        ReviewCardStep(card: queue[index], isNew: false) { rating in
                            ratings.append(rating)
                            // Cards rated Again come back at the end of this review.
                            if rating == .again, queue[index].isDue(at: Date.now.addingTimeInterval(15 * 60)) {
                                queue.append(queue[index])
                            }
                            withAnimation { index += 1 }
                        }
                        Spacer()
                    }
                    .padding()
                } else {
                    ContentUnavailableView {
                        Label("Review done", systemImage: "checkmark.seal.fill")
                    } description: {
                        Text("\(ratings.count) cards · \(ProgressMath.percent(accuracy))% remembered")
                    } actions: {
                        Button("Done") { dismiss() }.buttonStyle(.glassProminent)
                    }
                }
            }
            .navigationTitle(courseID.flatMap { store.course(id: $0)?.title } ?? String(localized: "Review"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close", systemImage: "xmark") { dismiss() }.accessibilityIdentifier("review.close")
                }
            }
        }
        .onAppear {
            guard !loaded else { return }
            queue = store.dueCards(courseID: courseID)
            loaded = true
        }
    }

    private var accuracy: Double {
        ratings.isEmpty ? 0 : Double(ratings.filter { $0 != .again }.count) / Double(ratings.count)
    }
}
