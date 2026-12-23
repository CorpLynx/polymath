import PolymathCore
import PolymathData
import SwiftUI

/// The brief confirmation card: everything the intake gathered, every field editable, then Build.
struct BriefFormView: View {
    @Bindable var model: IntakeModel
    @Environment(\.appEnvironment) private var environment
    @Environment(ServerSettingsModel.self) private var settings
    @Environment(Store.self) private var store
    @Environment(Router.self) private var router
    @Environment(BuildMonitor.self) private var builds
    @State private var starting = false
    /// Field name -> problem, from an `invalid_brief` answer.
    @State private var fieldErrors: [String: String] = [:]
    @State private var startError: String?

    var body: some View {
        Form {
            Section {
                labeled("Topic") {
                    TextField("Topic", text: $model.brief.topic, prompt: Text("What the course is about"))
                        .font(.headline)
                        .accessibilityIdentifier("brief.topic")
                }
                fieldError("topic")
                labeled("Scope") {
                    TextField("Scope", text: $model.brief.scope, prompt: Text("What's in and what's out"), axis: .vertical)
                        .lineLimit(1...4)
                        .accessibilityIdentifier("brief.scope")
                }
                fieldError("scope")
                Picker("Level", selection: $model.brief.level) {
                    ForEach(Level.allCases, id: \.self) { Text($0.title).tag($0) }
                }
                .accessibilityIdentifier("brief.level")
                fieldError("level")
                labeled("What you already know") {
                    TextField("What you already know", text: priorKnowledge, prompt: Text("Separate items with commas"),
                              axis: .vertical)
                        .lineLimit(1...3)
                        .accessibilityIdentifier("brief.prior")
                }
            } header: {
                Text("What you'll learn")
            }

            Section("Why") {
                labeled("Goal") {
                    TextField("Goal", text: $model.brief.goal, prompt: Text("What you want to be able to do"),
                              axis: .vertical)
                        .lineLimit(1...4)
                        .accessibilityIdentifier("brief.goal")
                }
                fieldError("goal")
                labeled("Reason") {
                    TextField("Reason", text: optional(\.reason), prompt: Text("Optional"), axis: .vertical)
                        .lineLimit(1...3)
                        .accessibilityIdentifier("brief.reason")
                }
            }

            Section("Time") {
                Stepper(value: $model.brief.dailyMinutes, in: Brief.dailyMinutesRange, step: 5) {
                    LabeledContent("Minutes a day", value: "\(model.brief.dailyMinutes) min")
                }
                .accessibilityIdentifier("brief.minutes")
                fieldError("dailyMinutes")
                Toggle("Finish by a date", isOn: hasTargetDate)
                    .accessibilityIdentifier("brief.hasTargetDate")
                if model.brief.targetDate != nil {
                    DatePicker("Target date", selection: targetDate, in: Date.now..., displayedComponents: .date)
                        .accessibilityIdentifier("brief.targetDate")
                }
                fieldError("targetDate")
            }

            Section {
                ForEach(LearningFormat.allCases, id: \.self) { format in
                    Toggle(isOn: formatBinding(format)) { Label(format.title, systemImage: format.symbolName) }
                        .disabled(model.brief.formats == [format])
                        .accessibilityIdentifier("brief.format.\(format.rawValue)")
                }
                fieldError("formats")
            } header: {
                Text("How you like to learn")
            } footer: {
                Text("Keep at least one.")
            }

            Section("Books and language") {
                Picker("Books", selection: $model.brief.bookBudget) {
                    ForEach(BookBudget.allCases, id: \.self) { Text($0.title).tag($0) }
                }
                .accessibilityIdentifier("brief.budget")
                Picker("Language", selection: $model.brief.language) {
                    ForEach(languages, id: \.self) { Text(CourseLanguage.name($0)).tag($0) }
                }
                .accessibilityIdentifier("brief.language")
                fieldError("language")
            }

            Section("Notes") {
                TextField("Notes", text: optional(\.notes),
                          prompt: Text("Anything else the course should know (optional)"), axis: .vertical)
                    .lineLimit(1...5)
                    .accessibilityIdentifier("brief.notes")
            }

            if let placement = model.brief.placement {
                Section("Placement check") {
                    LabeledContent("Score", value: "\(ProgressMath.percent(placement.score))%")
                        .accessibilityIdentifier("brief.placement")
                    Button("Don't use the result", role: .destructive) { model.brief.placement = nil }
                }
            }

            Section {
            } footer: {
                Text("A build takes a few minutes. You can leave; Polymath sends a notification when the draft is ready.")
            }
        }
        .safeAreaInset(edge: .bottom) { buildBar }
        .navigationTitle("Your brief")
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                Button("Conversation", systemImage: "bubble.left.and.bubble.right") { model.backToChat() }
                    .accessibilityIdentifier("brief.conversation")
            }
        }
    }

    /// Build stays in reach below the form, with the reason when it fails.
    private var buildBar: some View {
        VStack(spacing: Spacing.s) {
            if let startError {
                Label(startError, systemImage: "exclamationmark.triangle.fill")
                    .font(.footnote)
                    .foregroundStyle(.red)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityIdentifier("brief.error")
            }
            Button {
                Task { await build() }
            } label: {
                HStack(spacing: Spacing.s) {
                    if starting { ProgressView() }
                    Text("Build this course")
                }
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .disabled(!isValid || starting)
            .accessibilityIdentifier("brief.build")
        }
        .padding(.horizontal)
        .padding(.vertical, Spacing.s)
    }

    // MARK: Fields

    private var isValid: Bool {
        !model.brief.topic.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !model.brief.goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !model.brief.formats.isEmpty
    }

    /// A text field with its name above it, so it stays clear what a filled-in field is.
    private func labeled<Field: View>(_ title: LocalizedStringKey, @ViewBuilder field: () -> Field) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).font(.caption).foregroundStyle(.secondary).accessibilityHidden(true)
            field()
        }
    }

    @ViewBuilder private func fieldError(_ field: String) -> some View {
        if let message = fieldErrors[field] {
            Label(message, systemImage: "exclamationmark.circle.fill")
                .font(.footnote)
                .foregroundStyle(.red)
                .accessibilityIdentifier("brief.fieldError.\(field)")
        }
    }

    private var languages: [String] {
        CourseLanguage.common.contains(model.brief.language)
            ? CourseLanguage.common : CourseLanguage.common + [model.brief.language]
    }

    private var priorKnowledge: Binding<String> {
        Binding(get: { model.brief.priorKnowledge.joined(separator: ", ") },
                set: { text in
                    model.brief.priorKnowledge = text.split(separator: ",")
                        .map { $0.trimmingCharacters(in: .whitespaces) }
                        .filter { !$0.isEmpty }
                })
    }

    private func optional(_ path: WritableKeyPath<Brief, String?>) -> Binding<String> {
        Binding(get: { model.brief[keyPath: path] ?? "" },
                set: { model.brief[keyPath: path] = $0.isEmpty ? nil : $0 })
    }

    private var hasTargetDate: Binding<Bool> {
        Binding(get: { model.brief.targetDate != nil },
                set: { on in
                    model.brief.targetDate = on
                        ? CalendarDate(Calendar.current.date(byAdding: .month, value: 2, to: .now) ?? .now) : nil
                })
    }

    private var targetDate: Binding<Date> {
        Binding(get: { model.brief.targetDate?.date() ?? .now },
                set: { model.brief.targetDate = CalendarDate($0) })
    }

    private func formatBinding(_ format: LearningFormat) -> Binding<Bool> {
        Binding(get: { model.brief.formats.contains(format) },
                set: { on in
                    if on {
                        if !model.brief.formats.contains(format) { model.brief.formats.append(format) }
                    } else if model.brief.formats.count > 1 {
                        model.brief.formats.removeAll { $0 == format }
                    }
                })
    }

    // MARK: Build

    private func build() async {
        starting = true
        defer { starting = false }
        fieldErrors = [:]
        startError = nil
        // Permission is asked here, right before the first build, never at launch.
        await BuildNotifications.requestPermissionIfUndetermined()
        guard let creds = settings.savedCredentials else {
            startError = ConnectionFailure.api(.notConfigured).message
            return
        }
        var brief = model.brief
        brief.topic = brief.topic.trimmingCharacters(in: .whitespacesAndNewlines)
        brief.scope = brief.scope.trimmingCharacters(in: .whitespacesAndNewlines)
        brief.goal = brief.goal.trimmingCharacters(in: .whitespacesAndNewlines)
        do {
            let request = StartBuildRequest(brief: brief, provider: store.profile().providerPreference)
            let jobID = try await environment.makeAPIClient(creds).startBuild(request)
            let draft = store.createDraft(for: brief, jobID: jobID)
            builds.started(jobID)
            router.buildPath.append(.build(draft.id))
            model.reset()
        } catch .invalidBrief(let problem) {
            for item in problem.errors ?? [] {
                guard let field = item.field else { continue }
                fieldErrors[Self.camelCase(field)] = item.msg
            }
            startError = ConnectionFailure.api(.invalidBrief(problem)).message
        } catch {
            startError = ConnectionFailure.api(error).message
        }
    }

    /// Field names in `errors` may come in Python's snake_case.
    private static func camelCase(_ name: String) -> String {
        let parts = name.split(separator: "_")
        guard let first = parts.first else { return name }
        return String(first) + parts.dropFirst().map { $0.prefix(1).uppercased() + $0.dropFirst() }.joined()
    }
}

#Preview("Brief") {
    let model = IntakeModel.preview(messages: [], done: true, draft: BriefDraft(
        topic: "Organic chemistry", scope: "Mostly reactions", goal: "Pass a university exam in organic chemistry",
        reason: "Pass a university exam", level: .intermediate, dailyMinutes: 30,
        targetDate: CalendarDate(year: 2027, month: 6, day: 30), formats: [.read, .practice], bookBudget: .some))
    return NavigationStack { BriefFormView(model: model) }.previewEnvironment()
}

#Preview("Brief, dark, large text") {
    let model = IntakeModel.preview(messages: [], done: true, draft: BriefDraft(
        topic: "Film photography", goal: "Shoot and develop my own black-and-white film", level: .beginner,
        dailyMinutes: 20, formats: [.watch, .practice]))
    return NavigationStack { BriefFormView(model: model) }
        .previewEnvironment()
        .preferredColorScheme(.dark)
        .dynamicTypeSize(.accessibility2)
}
