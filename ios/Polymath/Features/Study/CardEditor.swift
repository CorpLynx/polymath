import PolymathCore
import PolymathData
import SwiftUI

/// Makes a card by hand or edits one. From selected text, the selection starts as the back and the learner
/// writes the question. Cloze cards use {{c1::answer}} for the hidden part.
struct CardEditor: View {
    var lesson: Lesson?
    var card: Card?
    @State private var front: String
    @State private var back: String
    @State private var type: CardType
    @State private var lessonID: UUID?
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss

    init(lesson: Lesson? = nil, card: Card? = nil, front: String = "", back: String = "") {
        self.lesson = lesson ?? card?.lesson
        self.card = card
        _front = State(initialValue: card?.front ?? front)
        _back = State(initialValue: card?.back ?? back)
        _type = State(initialValue: card?.type ?? .basic)
        _lessonID = State(initialValue: (lesson ?? card?.lesson)?.id)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(type == .cloze ? "Text with {{c1::the hidden part}}" : "Question", text: $front, axis: .vertical)
                        .lineLimit(2...6)
                        .accessibilityIdentifier("card.front")
                    TextField(type == .cloze ? "Extra (optional)" : "Answer", text: $back, axis: .vertical)
                        .lineLimit(2...8)
                        .accessibilityIdentifier("card.back")
                }
                Section {
                    Picker("Type", selection: $type) {
                        Text("Basic").tag(CardType.basic)
                        Text("Cloze").tag(CardType.cloze)
                        Text("Typed answer").tag(CardType.typed)
                    }
                    if card == nil {
                        Picker("Lesson", selection: $lessonID) {
                            ForEach(lessons) { Text($0.title).tag(Optional($0.id)) }
                        }
                    }
                } footer: {
                    if let problem { Text(problem).foregroundStyle(.red) }
                }
                if let card {
                    Section {
                        Toggle("Suspended", isOn: Binding(get: { card.isSuspended }, set: { store.setSuspended(card, $0) }))
                    } footer: {
                        Text("Suspended cards keep their history but aren't reviewed.")
                    }
                }
            }
            .navigationTitle(card == nil ? "New card" : "Edit card")
            .navigationBarTitleDisplayMode(.inline)
            // Opened from the card browser there's no lesson yet: start with the first one.
            .onAppear { if lessonID == nil { lessonID = lessons.first?.id } }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel", systemImage: "xmark", role: .cancel) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save", systemImage: "checkmark", role: .confirm, action: save)
                        .disabled(problem != nil)
                        .accessibilityIdentifier("card.save")
                }
            }
        }
    }

    private var lessons: [Lesson] {
        if let course = lesson?.course { return course.allLessons }
        return store.activeCourses().flatMap(\.allLessons)
    }

    private var problem: String? {
        let f = front.trimmingCharacters(in: .whitespacesAndNewlines)
        if f.isEmpty { return String(localized: "Write the front of the card.") }
        if type == .cloze, !f.contains("{{c1::") { return String(localized: "Mark the hidden part with {{c1::…}}.") }
        if type != .cloze, back.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return String(localized: "Write the answer.")
        }
        if card == nil, lessonID == nil { return String(localized: "Choose a lesson for the card.") }
        return nil
    }

    private func save() {
        let f = front.trimmingCharacters(in: .whitespacesAndNewlines)
        let b = back.trimmingCharacters(in: .whitespacesAndNewlines)
        if let card {
            card.front = f
            card.back = b
            card.typeRaw = type.rawValue
            store.save()
        } else if let id = lessonID, let target = store.lesson(id: id) {
            store.addCard(to: target, front: f, back: b, type: type)
        }
        dismiss()
    }
}
