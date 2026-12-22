import PolymathCore
import PolymathData
import SwiftUI

/// A lesson quiz or gate: one question at a time, checked on device, with "I was right" to override a short
/// answer. Gates draw their questions from the pool; a failed gate lists the missed objectives.
struct QuizView: View {
    let quiz: Quiz
    var onFinish: (QuizResult) -> Void = { _ in }
    @Environment(Store.self) private var store
    @Environment(ActivityTracker.self) private var activity
    @State private var questions: [QuizQuestion] = []
    @State private var index = 0
    @State private var answers: [AnswerRecord] = []
    @State private var result: QuizResult?
    @State private var resultFeedback = false

    var body: some View {
        Group {
            if let result {
                QuizResultView(quiz: quiz, result: result) { onFinish(result) }
            } else if index < questions.count {
                VStack(alignment: .leading, spacing: Spacing.l) {
                    ProgressView(value: Double(index), total: Double(questions.count))
                        .accessibilityLabel("Question \(index + 1) of \(questions.count)")
                    QuestionView(question: questions[index], number: index + 1, total: questions.count) { record in
                        activity.interaction(course: courseID)
                        answers.append(record)
                        if index + 1 == questions.count { finish() } else { withAnimation { index += 1 } }
                    }
                    .id(questions[index].id)
                }
            } else {
                ProgressView()
            }
        }
        .sensoryFeedback(trigger: resultFeedback) { _, _ in
            guard let result else { return nil }
            return result.passed ? .success : (quiz.kind == .gate ? .warning : nil)
        }
        .onAppear { if questions.isEmpty { questions = store.questions(for: quiz) } }
    }

    private var courseID: UUID? { (quiz.module ?? quiz.lesson?.module)?.course?.id }

    private func finish() {
        let r = store.recordAttempt(quiz, answers: answers)
        withAnimation { result = r }
        resultFeedback.toggle()
    }
}

private struct QuestionView: View {
    let question: QuizQuestion
    let number: Int
    let total: Int
    let onAnswered: (AnswerRecord) -> Void
    @State private var selected: [String] = []
    @State private var order: [String] = []
    @State private var typed = ""
    @State private var checked: Bool?
    @State private var revealed = false
    @State private var overridden = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.l) {
                Text("Question \(number) of \(total)").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                Text(LocalizedStringKey(question.prompt)).font(.title3.weight(.semibold))
                    .accessibilityIdentifier("quiz.prompt")
                input
                if revealed { feedback }
                actions
            }
            .padding(.bottom, Spacing.xl)
        }
        .onAppear { if order.isEmpty { order = question.options ?? [] } }
    }

    @ViewBuilder private var input: some View {
        switch question.type {
        case .mcq, .multiSelect:
            VStack(spacing: Spacing.s) {
                ForEach(question.options ?? [], id: \.self) { option in
                    Button {
                        guard !revealed else { return }
                        if question.type == .mcq { selected = [option] } else if selected.contains(option) {
                            selected.removeAll { $0 == option }
                        } else { selected.append(option) }
                    } label: {
                        HStack {
                            Text(LocalizedStringKey(option)).multilineTextAlignment(.leading)
                            Spacer()
                            if revealed && question.answers.contains(option) {
                                Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                            } else if selected.contains(option) {
                                Image(systemName: question.type == .mcq ? "largecircle.fill.circle" : "checkmark.square.fill")
                            }
                        }
                        .padding(Spacing.m)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .glassSurface(cornerRadius: Radius.chip, tint: selected.contains(option) ? Color.accentColor.opacity(0.2) : nil)
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected.contains(option) ? .isSelected : [])
                    .accessibilityIdentifier("quiz.option")
                }
            }
        case .ordering:
            VStack(spacing: Spacing.s) {
                Text("Put these in order. Use the arrows to move an item.").font(.footnote).foregroundStyle(.secondary)
                ForEach(Array(order.enumerated()), id: \.element) { i, item in
                    HStack {
                        Text("\(i + 1).").monospacedDigit().foregroundStyle(.secondary)
                        Text(LocalizedStringKey(item))
                        Spacer()
                        Button("Move up", systemImage: "chevron.up") { move(i, by: -1) }.labelStyle(.iconOnly).disabled(i == 0 || revealed)
                        Button("Move down", systemImage: "chevron.down") { move(i, by: 1) }.labelStyle(.iconOnly)
                            .disabled(i == order.count - 1 || revealed)
                    }
                    .padding(Spacing.m)
                    .glassSurface(cornerRadius: Radius.chip)
                }
            }
        case .shortAnswer:
            TextField("Your answer", text: $typed)
                .textFieldStyle(.roundedBorder)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .disabled(revealed)
                .onSubmit(check)
                .accessibilityIdentifier("quiz.answer")
        case .workedProblem:
            Text("Work it out on paper, then compare with the solution.").font(.subheadline).foregroundStyle(.secondary)
        }
    }

    private var feedback: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            if let checked {
                Label(checked || overridden ? "Correct" : "Not quite",
                      systemImage: checked || overridden ? "checkmark.circle.fill" : "xmark.circle.fill")
                    .font(.headline)
                    .foregroundStyle(checked || overridden ? .green : .red)
                    .accessibilityIdentifier("quiz.result")
            }
            Text("Answer: \(question.answers.joined(separator: question.type == .ordering ? " → " : ", "))")
                .font(.subheadline.weight(.medium))
            Text(LocalizedStringKey(question.explanation)).font(.subheadline).foregroundStyle(.secondary)
        }
        .padding(Spacing.l)
        .glassSurface(cornerRadius: Radius.card)
    }

    @ViewBuilder private var actions: some View {
        if !revealed {
            Button {
                check()
            } label: {
                Text(question.type == .workedProblem ? "Show solution" : "Check").frame(maxWidth: .infinity)
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .disabled(!canCheck)
            .accessibilityIdentifier("quiz.check")
        } else if question.type == .workedProblem {
            HStack {
                Button("I got it wrong") { submit(correct: false) }.buttonStyle(.glass).frame(maxWidth: .infinity)
                Button("I got it right") { submit(correct: true) }.buttonStyle(.glassProminent).frame(maxWidth: .infinity)
            }
        } else {
            HStack {
                if question.type == .shortAnswer, checked == false, !overridden {
                    Button("I was right") { overridden = true }
                        .buttonStyle(.glass)
                        .accessibilityHint("Counts your answer as correct")
                        .accessibilityIdentifier("quiz.override")
                }
                Spacer()
                Button {
                    submit(correct: (checked ?? false) || overridden)
                } label: {
                    Text("Next").frame(minWidth: 120)
                }
                .buttonStyle(.glassProminent)
                .accessibilityIdentifier("quiz.next")
            }
        }
    }

    private var canCheck: Bool {
        switch question.type {
        case .mcq, .multiSelect: !selected.isEmpty
        case .shortAnswer: !typed.trimmingCharacters(in: .whitespaces).isEmpty
        case .ordering, .workedProblem: true
        }
    }

    private var response: [String] {
        switch question.type {
        case .mcq, .multiSelect: selected
        case .ordering: order
        case .shortAnswer: [typed]
        case .workedProblem: []
        }
    }

    private func check() {
        guard canCheck else { return }
        checked = AnswerChecker.check(question, response: response)
        withAnimation { revealed = true }
    }

    private func submit(correct: Bool) {
        onAnswered(AnswerRecord(questionID: question.id, objectiveID: question.objectiveID, response: response,
                                correct: correct, overridden: overridden))
    }

    private func move(_ i: Int, by delta: Int) {
        let j = i + delta
        guard order.indices.contains(j) else { return }
        order.swapAt(i, j)
    }
}

private struct QuizResultView: View {
    let quiz: Quiz
    let result: QuizResult
    let onDone: () -> Void
    @Environment(Store.self) private var store

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.l) {
                Label(title, systemImage: result.passed ? "checkmark.seal.fill" : "arrow.counterclockwise.circle")
                    .font(.title2.bold())
                    .foregroundStyle(result.passed ? .green : .orange)
                    .accessibilityIdentifier("quiz.summary")
                Text("Score: \(ProgressMath.percent(result.score))%").font(.headline)
                if quiz.kind == .gate {
                    Text(result.passed ? passedText : "To pass you need 80% and at least one right answer for every objective.")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
                if !result.missedObjectiveIDs.isEmpty {
                    VStack(alignment: .leading, spacing: Spacing.s) {
                        Text("Objectives to work on").font(.headline)
                        ForEach(result.missedObjectiveIDs, id: \.self) { id in
                            Label(objectiveText(id), systemImage: "target").font(.subheadline)
                        }
                    }
                    .padding(Spacing.l)
                    .glassSurface(cornerRadius: Radius.card)
                    .accessibilityIdentifier("quiz.missed")
                }
                if quiz.kind == .gate && !result.passed {
                    Text("Review those lessons and their cards. You can retake the gate in 24 hours.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Button(action: onDone) { Text("Continue").frame(maxWidth: .infinity) }
                    .buttonStyle(.glassProminent)
                    .controlSize(.large)
                    .accessibilityIdentifier("quiz.done")
            }
        }
    }

    private var title: String {
        switch (quiz.kind, result.passed) {
        case (.gate, true): String(localized: "Module mastered")
        case (.gate, false): String(localized: "Not yet")
        case (_, true): String(localized: "Quiz passed")
        case (_, false): String(localized: "Quiz done")
        }
    }

    private var passedText: String {
        if let course = quiz.module?.course, course.status == .completed {
            return String(localized: "That was the last module. You've finished the course.")
        }
        return String(localized: "The next module is open.")
    }

    private func objectiveText(_ id: String) -> String {
        (quiz.module ?? quiz.lesson?.module)?.objectives.first { $0.id == id }?.text ?? id
    }
}

/// A quiz on its own screen (from Study or the Course page).
struct QuizSheet: View {
    let quiz: Quiz
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            QuizView(quiz: quiz) { _ in dismiss() }
                .padding()
                .navigationTitle(quiz.kind == .gate ? "Gate quiz" : "Lesson quiz")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Close", systemImage: "xmark") { dismiss() }
                    }
                }
        }
        .interactiveDismissDisabled()
    }
}
