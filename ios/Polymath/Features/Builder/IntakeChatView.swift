import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

/// The intake conversation: one question at a time, reply chips plus free text.
struct IntakeChatView: View {
    @Bindable var model: IntakeModel
    var openSettings: () -> Void = {}
    @Query(filter: #Predicate<Course> { $0.statusRaw == "draft" }, sort: \Course.createdAt) private var drafts: [Course]
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var text = ""
    @FocusState private var inputFocused: Bool

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: Spacing.m) {
                    ExpiredDraftsNotice()
                    DraftsStrip(drafts: drafts)
                    ForEach(model.messages) { MessageBubble(message: $0) }
                    if model.isWaiting { TypingIndicator() }
                    if let failure = model.failure {
                        IntakeFailureCard(failure: failure, retry: model.retry, openSettings: openSettings)
                    }
                    if let declined = model.declined {
                        DeclinedTopicCard(explanation: declined) {
                            model.reset()
                            model.start()
                        }
                    }
                    if model.isDone { BriefReadyCard(model: model) }
                    Color.clear.frame(height: 1).id(Self.bottom)
                }
                .padding()
            }
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: model.messages.count) { scrollDown(proxy) }
            .onChange(of: model.isWaiting) { scrollDown(proxy) }
            .onChange(of: model.failure) { scrollDown(proxy) }
            .onChange(of: model.isDone) { scrollDown(proxy) }
        }
        .safeAreaInset(edge: .bottom) {
            if !model.isDone && model.declined == nil { composer }
        }
        .onAppear { model.start() }
    }

    private static let bottom = "bottom"

    private func scrollDown(_ proxy: ScrollViewProxy) {
        withAnimation(reduceMotion ? nil : .snappy) { proxy.scrollTo(Self.bottom, anchor: .bottom) }
    }

    private var composer: some View {
        VStack(spacing: Spacing.s) {
            if !model.suggestions.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: Spacing.s) {
                        ForEach(model.suggestions, id: \.self) { reply in
                            Button(reply) { model.send(reply) }
                                .buttonStyle(.glass)
                                .accessibilityIdentifier("intake.chip.\(reply)")
                        }
                    }
                    .padding(.horizontal)
                }
                .disabled(!model.canSend)
            }
            HStack(spacing: Spacing.s) {
                TextField("Type your answer", text: $text)
                    .submitLabel(.send)
                    .onSubmit(send)
                    .focused($inputFocused)
                    .padding(.horizontal, Spacing.l)
                    .padding(.vertical, Spacing.m)
                    .glassSurface(cornerRadius: Radius.card)
                    .accessibilityIdentifier("intake.input")
                Button("Send", systemImage: "arrow.up", action: send)
                    .labelStyle(.iconOnly)
                    .font(.headline)
                    .buttonStyle(.glassProminent)
                    .buttonBorderShape(.circle)
                    .controlSize(.large)
                    .disabled(!model.canSend || text.trimmingCharacters(in: .whitespaces).isEmpty)
                    .accessibilityIdentifier("intake.send")
            }
            .padding(.horizontal)
        }
        .padding(.vertical, Spacing.s)
    }

    private func send() {
        guard model.canSend else { return }
        model.send(text)
        text = ""
    }
}

private struct MessageBubble: View {
    let message: IntakeModel.Message

    var body: some View {
        let mine = message.role == .user
        HStack {
            if mine { Spacer(minLength: Spacing.xxl) }
            Text(message.text)
                .font(.body)
                .foregroundStyle(mine ? AnyShapeStyle(.white) : AnyShapeStyle(.primary))
                .padding(.horizontal, Spacing.l)
                .padding(.vertical, Spacing.m)
                .background {
                    if mine {
                        RoundedRectangle(cornerRadius: Radius.card, style: .continuous).fill(Color.accentColor)
                    }
                }
                .modifier(AssistantSurface(isAssistant: !mine))
                .textSelection(.enabled)
            if !mine { Spacer(minLength: Spacing.xxl) }
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel(mine ? Text("You: \(message.text)") : Text("Polymath: \(message.text)"))
        .accessibilityIdentifier(mine ? "intake.user" : "intake.assistant")
    }
}

private struct AssistantSurface: ViewModifier {
    let isAssistant: Bool
    func body(content: Content) -> some View {
        if isAssistant { content.glassSurface(cornerRadius: Radius.card) } else { content }
    }
}

private struct IntakeFailureCard: View {
    let failure: IntakeModel.Failure
    let retry: () -> Void
    let openSettings: () -> Void

    var body: some View {
        GlassCard(tint: .orange.opacity(0.15)) {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Label(title, systemImage: symbol).font(.headline)
                Text(detail).font(.subheadline).foregroundStyle(.secondary)
                HStack {
                    if case .rateLimited = failure {
                        EmptyView()
                    } else {
                        Button("Retry", action: retry)
                            .buttonStyle(.glassProminent)
                            .accessibilityIdentifier("intake.retry")
                    }
                    if failure == .notConfigured || failure == .unauthorized {
                        Button("Open Settings", action: openSettings).buttonStyle(.glass)
                    }
                }
                .padding(.top, Spacing.xs)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("intake.failure")
    }

    private var title: String {
        switch failure {
        case .offline: String(localized: "Can't reach your server")
        case .notConfigured: String(localized: "Connect your server")
        case .unauthorized: String(localized: "Reconnect your server")
        case .rateLimited: String(localized: "Too many requests")
        case .other: String(localized: "That didn't work")
        }
    }

    private var symbol: String {
        switch failure {
        case .offline: "wifi.slash"
        case .notConfigured, .unauthorized: "server.rack"
        case .rateLimited: "hourglass"
        case .other: "exclamationmark.triangle"
        }
    }

    private var detail: String {
        switch failure {
        case .offline(let reason):
            reason + " " + String(localized: "Your answers so far are kept; retry when you're back online.")
        case .notConfigured:
            String(localized: "Building a course needs your Polymath server. Add its address and token in Settings.")
        case .unauthorized:
            String(localized: "The server rejected this iPhone's token. It may have been revoked.")
        case .rateLimited(let until):
            String(localized: "The server asked to wait a moment. Trying again \(until.formatted(.relative(presentation: .numeric))).")
        case .other(let message):
            message
        }
    }
}

/// `topic_declined`: why, and the safe alternative the server suggests.
private struct DeclinedTopicCard: View {
    let explanation: String
    let startOver: () -> Void

    var body: some View {
        GlassCard(tint: .red.opacity(0.12)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Label("This course can't be built", systemImage: "hand.raised.fill")
                    .font(.headline)
                Text(explanation)
                    .font(.subheadline)
                    .accessibilityIdentifier("intake.declinedReason")
                Button("Start over", action: startOver)
                    .buttonStyle(.glassProminent)
                    .accessibilityIdentifier("intake.startOver")
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("intake.declined")
    }
}

/// The intake is done: the optional placement check, then the brief.
private struct BriefReadyCard: View {
    let model: IntakeModel

    var body: some View {
        GlassCard(tint: Color.accentColor.opacity(0.12)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Label("Your brief is ready", systemImage: "checkmark.circle.fill").font(.headline)
                if model.offersPlacement {
                    Text("A quick placement check (5 questions) lets the course skip what you already know. It's optional.")
                        .font(.subheadline).foregroundStyle(.secondary)
                    HStack {
                        Button {
                            model.takePlacement()
                        } label: {
                            if model.placementLoading {
                                ProgressView()
                            } else {
                                Text("Take the check")
                            }
                        }
                        .buttonStyle(.glassProminent)
                        .disabled(model.placementLoading)
                        .accessibilityIdentifier("intake.takePlacement")
                        Button("Skip") { model.reviewBrief() }
                            .buttonStyle(.glass)
                            .accessibilityIdentifier("intake.skipPlacement")
                    }
                } else {
                    Text("Check it and change anything that's off before the build starts.")
                        .font(.subheadline).foregroundStyle(.secondary)
                    Button("Review the brief") { model.reviewBrief() }
                        .buttonStyle(.glassProminent)
                        .accessibilityIdentifier("intake.reviewBrief")
                }
            }
        }
    }
}

private let previewChat: [(ChatMessage.Role, String)] = [
    (.assistant, "Hi! I'll ask a few quick questions, one at a time, and then draft a course for you to review. What do you want to learn?"),
    (.user, "Organic chemistry, mostly reactions"),
    (.assistant, "Why do you want to learn organic chemistry, and what would you like to be able to do at the end?"),
]

#Preview("Chat") {
    NavigationStack {
        IntakeChatView(model: .preview(messages: previewChat,
                                       suggestions: ["Pass a university exam", "Use it at work", "Just curious"]))
            .navigationTitle("Build")
    }
    .previewEnvironment()
}

#Preview("Chat, typing, dark") {
    NavigationStack {
        IntakeChatView(model: .preview(messages: Array(previewChat.prefix(2)), waiting: true))
            .navigationTitle("Build")
    }
    .previewEnvironment()
    .preferredColorScheme(.dark)
}

#Preview("Offline, large text") {
    NavigationStack {
        IntakeChatView(model: .preview(messages: Array(previewChat.prefix(2)),
                                       failure: .offline("This iPhone is offline.")))
    }
    .previewEnvironment()
    .dynamicTypeSize(.accessibility2)
}

#Preview("Declined") {
    NavigationStack {
        IntakeChatView(model: .preview(messages: [(.assistant, "What do you want to learn?"), (.user, "How to make a bomb")],
                                       declined: MockIntake.declined.detail))
    }
    .previewEnvironment()
}

#Preview("Done, placement offered, dark, large text") {
    NavigationStack {
        IntakeChatView(model: .preview(messages: previewChat, done: true, offersPlacement: true))
    }
    .previewEnvironment()
    .preferredColorScheme(.dark)
    .dynamicTypeSize(.accessibility1)
}
