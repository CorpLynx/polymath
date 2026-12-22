import PolymathCore
import PolymathData
import SwiftUI

/// One card: front, then a 3D flip (0.35 s, back revealed at 90°) to the back. Typed cards ask for the answer
/// first and say whether it matched. With Reduce Motion the flip becomes a cross-fade.
struct FlashcardView: View {
    let card: Card
    let isNew: Bool
    @Binding var isFlipped: Bool
    @Binding var typedAnswer: String
    var onSubmitTyped: () -> Void = {}
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @FocusState private var typing: Bool

    var body: some View {
        let accent = card.lesson?.course?.accent ?? .accentColor
        ZStack {
            face(back: false, accent: accent)
                .opacity(isFlipped ? 0 : 1)
                .rotation3DEffect(.degrees(reduceMotion ? 0 : (isFlipped ? 180 : 0)), axis: (x: 0, y: 1, z: 0))
            face(back: true, accent: accent)
                .opacity(isFlipped ? 1 : 0)
                .rotation3DEffect(.degrees(reduceMotion ? 0 : (isFlipped ? 0 : -180)), axis: (x: 0, y: 1, z: 0))
        }
        .animation(reduceMotion ? .easeInOut(duration: 0.2) : .easeInOut(duration: 0.35), value: isFlipped)
        .onAppear { if card.type == .typed && !isFlipped { typing = true } }
    }

    private func face(back: Bool, accent: Color) -> some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            HStack {
                Text(card.lesson?.course?.title ?? "").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                Spacer()
                if isNew && !back {
                    Text("New card").font(.caption.weight(.semibold)).foregroundStyle(accent)
                }
            }
            Spacer(minLength: 0)
            if back {
                Text(card.displayFrontAnswered).font(.title3).foregroundStyle(.secondary)
                Divider()
                Text(LocalizedStringKey(card.back)).font(.title2.weight(.semibold))
                if card.type == .typed, !typedAnswer.isEmpty {
                    let right = AnswerChecker.matches(typedAnswer, card.back)
                    Label(right ? "You typed it right" : "You typed: \(typedAnswer)",
                          systemImage: right ? "checkmark.circle.fill" : "xmark.circle")
                        .font(.subheadline)
                        .foregroundStyle(right ? .green : .orange)
                        .accessibilityIdentifier("review.typedResult")
                }
            } else {
                Text(card.displayFront).font(.title2.weight(.semibold))
                    .accessibilityIdentifier("review.front")
                if card.type == .typed {
                    TextField("Type the answer", text: $typedAnswer)
                        .textFieldStyle(.roundedBorder)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .focused($typing)
                        .submitLabel(.done)
                        .onSubmit(onSubmitTyped)
                        .accessibilityIdentifier("review.typed")
                }
            }
            Spacer(minLength: 0)
            if back, let lesson = card.lesson {
                Text("From: \(lesson.title)").font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(Spacing.xl)
        .frame(maxWidth: .infinity, minHeight: 320, alignment: .leading)
        .glassSurface(cornerRadius: Radius.sheet, tint: accent.opacity(back ? 0.10 : 0.05))
        .accessibilityElement(children: .contain)
        .accessibilityHidden(back != isFlipped)
    }
}

extension Card {
    /// The front with cloze deletions filled in, for the back of the card.
    var displayFrontAnswered: String {
        front.replacing(/\{\{c\d+::(.*?)(::.*?)?\}\}/) { String($0.1) }
    }
}

/// Again, Hard, Good, Easy with the next interval on each, for example "Good 5d".
struct RatingBar: View {
    let intervals: [Rating: TimeInterval]
    let onRate: (Rating) -> Void

    var body: some View {
        HStack(spacing: Spacing.s) {
            ForEach(Rating.allCases, id: \.self) { rating in
                Button {
                    onRate(rating)
                } label: {
                    VStack(spacing: 2) {
                        Text(rating.title).font(.subheadline.weight(.semibold))
                        Text(IntervalFormat.short(intervals[rating] ?? 0)).font(.caption).monospacedDigit()
                    }
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(.glass)
                .tint(rating.color)
                .accessibilityLabel("\(rating.title), next review in \(IntervalFormat.spoken(intervals[rating] ?? 0))")
                .accessibilityIdentifier("review.rate.\(rating.title)")
            }
        }
    }
}

extension Rating {
    var title: String {
        switch self {
        case .again: String(localized: "Again")
        case .hard: String(localized: "Hard")
        case .good: String(localized: "Good")
        case .easy: String(localized: "Easy")
        }
    }

    var color: Color {
        switch self {
        case .again: .red
        case .hard: .orange
        case .good: .green
        case .easy: .blue
        }
    }
}

enum IntervalFormat {
    /// "1m", "10m", "2h", "5d", "3mo", "1.2y".
    static func short(_ seconds: TimeInterval) -> String {
        let minutes = seconds / 60, days = seconds / 86_400
        switch seconds {
        case ..<3600: return "\(max(1, Int(minutes.rounded())))m"
        case ..<86_400: return "\(Int((minutes / 60).rounded()))h"
        case ..<(86_400 * 31): return "\(Int(days.rounded()))d"
        case ..<(86_400 * 365): return "\(Int((days / 30).rounded()))mo"
        default: return String(format: "%.1fy", days / 365)
        }
    }

    static func spoken(_ seconds: TimeInterval) -> String {
        let f = DateComponentsFormatter()
        f.unitsStyle = .full
        f.maximumUnitCount = 1
        f.allowedUnits = [.minute, .hour, .day, .month, .year]
        return f.string(from: max(60, seconds)) ?? ""
    }
}
