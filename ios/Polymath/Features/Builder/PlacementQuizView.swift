import PolymathCore
import SwiftUI

/// The optional placement check: one question at a time, no feedback until the end, and "I don't know" is a
/// fine answer. The result goes into the brief (`brief.placement`).
struct PlacementQuizView: View {
    let quiz: QuizDTO
    /// nil when the learner skips the check.
    let onFinish: (PlacementResult?) -> Void
    @State private var index = 0
    @State private var answers: [AnswerRecord] = []
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.l) {
                if index < quiz.questions.count {
                    ProgressView(value: Double(index), total: Double(quiz.questions.count))
                        .accessibilityLabel("Question \(index + 1) of \(quiz.questions.count)")
                    PlacementQuestion(question: quiz.questions[index], number: index + 1, total: quiz.questions.count) {
                        answers.append($0)
                        withAnimation(reduceMotion ? nil : .snappy) { index += 1 }
                    }
                    .id(quiz.questions[index].id)
                } else {
                    PlacementSummary(result: result, total: quiz.questions.count) { onFinish(result) }
                }
            }
            .padding()
        }
        .navigationTitle("Placement check")
        .toolbar {
            if index < quiz.questions.count {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Skip the check") { onFinish(nil) }
                        .accessibilityIdentifier("placement.skip")
                }
            }
        }
    }

    /// The share answered correctly, and the objectives with every question on them right.
    private var result: PlacementResult {
        let correct = answers.filter(\.correct).count
        let known = ProgressMath.masteredObjectives(answers: answers.map { ($0.objectiveID, $0.correct) })
        return PlacementResult(score: answers.isEmpty ? 0 : Double(correct) / Double(answers.count),
                               knownObjectiveIDs: known.sorted())
    }
}

private struct PlacementQuestion: View {
    let question: QuizQuestion
    let number: Int
    let total: Int
    let onAnswered: (AnswerRecord) -> Void
    @State private var selected: [String] = []
    @State private var typed = ""

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            Text("Question \(number) of \(total)").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            Text(LocalizedStringKey(question.prompt)).font(.title3.weight(.semibold))
                .accessibilityIdentifier("placement.prompt")
            input
            HStack {
                Button("I don't know") { submit(correct: false, response: []) }
                    .buttonStyle(.glass)
                    .accessibilityIdentifier("placement.dontKnow")
                Spacer()
                if isSelfAssessed {
                    Button("I can do this") { submit(correct: true, response: []) }
                        .buttonStyle(.glassProminent)
                        .accessibilityIdentifier("placement.canDo")
                } else {
                    Button {
                        submit(correct: AnswerChecker.check(question, response: response) ?? false, response: response)
                    } label: {
                        Text(number == total ? "Finish" : "Next").frame(minWidth: 100)
                    }
                    .buttonStyle(.glassProminent)
                    .disabled(!canSubmit)
                    .accessibilityIdentifier("placement.next")
                }
            }
        }
    }

    /// Ordering and worked problems are judged by the learner here; the course's own quizzes check them later.
    private var isSelfAssessed: Bool { question.type == .ordering || question.type == .workedProblem }

    @ViewBuilder private var input: some View {
        switch question.type {
        case .mcq, .multiSelect:
            VStack(spacing: Spacing.s) {
                ForEach(question.options ?? [], id: \.self) { option in
                    let isOn = selected.contains(option)
                    Button {
                        if question.type == .mcq {
                            selected = [option]
                        } else if isOn {
                            selected.removeAll { $0 == option }
                        } else {
                            selected.append(option)
                        }
                    } label: {
                        HStack {
                            Text(LocalizedStringKey(option)).multilineTextAlignment(.leading)
                            Spacer()
                            if isOn {
                                Image(systemName: question.type == .mcq ? "largecircle.fill.circle" : "checkmark.square.fill")
                            }
                        }
                        .padding(Spacing.m)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .glassSurface(cornerRadius: Radius.chip, tint: isOn ? Color.accentColor.opacity(0.2) : nil)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isOn ? .isSelected : [])
                    .accessibilityIdentifier("placement.option")
                }
            }
        case .shortAnswer:
            TextField("Your answer", text: $typed)
                .textFieldStyle(.roundedBorder)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .accessibilityIdentifier("placement.answer")
        case .ordering:
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ForEach(question.options ?? [], id: \.self) { Text("• \($0)") }
            }
            .font(.subheadline)
        case .workedProblem:
            Text("Could you solve this without help?").font(.subheadline).foregroundStyle(.secondary)
        }
    }

    private var response: [String] { question.type == .shortAnswer ? [typed] : selected }

    private var canSubmit: Bool {
        question.type == .shortAnswer ? !typed.trimmingCharacters(in: .whitespaces).isEmpty : !selected.isEmpty
    }

    private func submit(correct: Bool, response: [String]) {
        onAnswered(AnswerRecord(questionID: question.id, objectiveID: question.objectiveID, response: response,
                                correct: correct))
    }
}

private struct PlacementSummary: View {
    let result: PlacementResult
    let total: Int
    let onContinue: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.l) {
            Label("Placement done", systemImage: "checkmark.seal.fill")
                .font(.title2.bold())
                .foregroundStyle(.tint)
                .accessibilityIdentifier("placement.summary")
            Text("You got \(Int((result.score * Double(total)).rounded())) of \(total) right.").font(.headline)
            Text(result.knownObjectiveIDs.isEmpty
                 ? "The course will start from the beginning."
                 : "The course can move faster through what you already know.")
                .font(.subheadline).foregroundStyle(.secondary)
            Button(action: onContinue) { Text("Continue to the brief").frame(maxWidth: .infinity) }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .accessibilityIdentifier("placement.done")
        }
    }
}

#Preview("Placement") {
    NavigationStack { PlacementQuizView(quiz: MockIntake.placementQuiz(for: BriefDraft())) { _ in } }
}

#Preview("Placement, dark, large text") {
    NavigationStack { PlacementQuizView(quiz: MockIntake.placementQuiz(for: BriefDraft())) { _ in } }
        .preferredColorScheme(.dark)
        .dynamicTypeSize(.accessibility2)
}
