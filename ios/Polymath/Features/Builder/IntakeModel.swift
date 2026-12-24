import Foundation
import Observation
import PolymathCore

/// The builder conversation, the optional placement check and the brief, up to the moment a build starts.
/// The server keeps no state: every turn sends the whole conversation and the draft brief.
@MainActor @Observable
final class IntakeModel {
    struct Message: Identifiable, Equatable {
        let id = UUID()
        var role: ChatMessage.Role
        var text: String
    }

    enum Step: Equatable {
        case chat
        case placement(QuizDTO)
        case brief
    }

    /// Why the last call failed, in the terms the screen shows.
    enum Failure: Equatable {
        case notConfigured
        case offline(String)
        case unauthorized
        case rateLimited(until: Date)
        case other(String)
    }

    private(set) var messages: [Message] = []
    private(set) var suggestions: [String] = []
    private(set) var draft = BriefDraft()
    private(set) var isWaiting = false
    private(set) var failure: Failure?
    /// The server declined the topic: its explanation, with any safe alternative.
    private(set) var declined: String?
    private(set) var isDone = false
    private(set) var offersPlacement = false
    private(set) var placementLoading = false
    private(set) var placement: PlacementResult?
    var step: Step = .chat
    /// The brief being confirmed (set when the chat is done).
    var brief = Brief(topic: "")

    private let makeClient: @MainActor () -> (any APIClient)?
    private let provider: @MainActor () -> String?
    /// What Retry repeats.
    private enum Pending { case turn, placement }
    private var pending: Pending?
    private var rateLimitTask: Task<Void, Never>?

    init(makeClient: @escaping @MainActor () -> (any APIClient)?, provider: @escaping @MainActor () -> String? = { nil }) {
        self.makeClient = makeClient
        self.provider = provider
    }

    /// The learner has said something (the opening question alone doesn't count).
    var hasStarted: Bool { messages.contains { $0.role == .user } || isWaiting || failure != nil }
    var canSend: Bool { !isWaiting && !isDone && declined == nil && failure == nil }

    // MARK: Conversation

    /// Shows the opening question. It's fixed, so it's shown here without a server call; the first call carries
    /// the learner's first reply.
    func start() {
        guard messages.isEmpty, !isWaiting else { return }
        apply(.greeting)
    }

    func send(_ text: String) {
        let trimmed = String(text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(ChatMessage.maxLength))
        guard !trimmed.isEmpty, canSend else { return }
        messages.append(Message(role: .user, text: trimmed))
        suggestions = []
        requestTurn()
    }

    func retry() {
        rateLimitTask?.cancel()
        failure = nil
        switch pending {
        case .turn?: requestTurn()
        case .placement?: takePlacement()
        case nil: break
        }
    }

    /// Back to an empty conversation (Start over, and after a build starts).
    func reset() {
        rateLimitTask?.cancel()
        messages = []
        suggestions = []
        draft = BriefDraft()
        isWaiting = false
        failure = nil
        declined = nil
        isDone = false
        offersPlacement = false
        placementLoading = false
        placement = nil
        step = .chat
        brief = Brief(topic: "")
        pending = nil
    }

    private func requestTurn() {
        guard let api = makeClient() else {
            fail(.notConfigured, retry: .turn)
            return
        }
        // The server takes at most 40 messages; the first question goes with the latest ones.
        var history = messages.map { ChatMessage(role: $0.role, text: $0.text) }
        if history.count > IntakeRequest.maxMessages { history = Array(history.suffix(IntakeRequest.maxMessages)) }
        let request = IntakeRequest(messages: history, brief: draft, provider: provider())
        isWaiting = true
        failure = nil
        Task {
            do {
                let turn = try await api.intakeTurn(request)
                isWaiting = false
                apply(turn)
            } catch {
                isWaiting = false
                handle(Self.apiError(error), retry: .turn)
            }
        }
    }

    private func apply(_ turn: IntakeTurn) {
        draft = draft.merged(turn.briefPatch)
        messages.append(Message(role: .assistant, text: turn.message))
        suggestions = Array(turn.suggestedReplies.prefix(4))
        if turn.done || messages.count >= IntakeRequest.maxMessages {
            isDone = true
            offersPlacement = turn.offerPlacement
            suggestions = []
        }
    }

    private func handle(_ error: APIError, retry: Pending) {
        switch error {
        case .topicDeclined(let problem):
            declined = problem.detail ?? ConnectionFailure.api(error).message
            suggestions = []
        case .notConfigured:
            fail(.notConfigured, retry: retry)
        case .unreachable(let reason):
            fail(.offline(reason), retry: retry)
        case .unauthorized:
            fail(.unauthorized, retry: retry)
        case .rateLimited(let seconds):
            let until = Date.now.addingTimeInterval(TimeInterval(seconds ?? 10))
            fail(.rateLimited(until: until), retry: retry)
            rateLimitTask = Task { [weak self] in
                try? await Task.sleep(for: .seconds(max(1, until.timeIntervalSinceNow)))
                guard !Task.isCancelled else { return }
                self?.retry()
            }
        default:
            fail(.other(ConnectionFailure.api(error).message), retry: retry)
        }
    }

    private static func apiError(_ error: any Error) -> APIError {
        error as? APIError ?? .unreachable(String(localized: "The server couldn't be reached."))
    }

    private func fail(_ failure: Failure, retry: Pending) {
        self.failure = failure
        pending = retry
    }

    // MARK: Placement and brief

    func takePlacement() {
        guard let api = makeClient() else {
            fail(.notConfigured, retry: .placement)
            return
        }
        placementLoading = true
        failure = nil
        let request = PlacementRequest(brief: draft, provider: provider())
        Task {
            do {
                let quiz = try await api.placement(request)
                placementLoading = false
                step = quiz.questions.isEmpty ? .brief : .placement(quiz)
                if quiz.questions.isEmpty { prepareBrief() }
            } catch {
                placementLoading = false
                handle(Self.apiError(error), retry: .placement)
            }
        }
    }

    func finishPlacement(_ result: PlacementResult?) {
        placement = result
        reviewBrief()
    }

    func reviewBrief() {
        prepareBrief()
        step = .brief
    }

    func backToChat() { step = .chat }

    private func prepareBrief() {
        var b = Brief(draft: draft)
        b.placement = placement
        // Edits made on the brief card survive a trip back to the chat.
        if !brief.topic.isEmpty { b = brief.merging(placement: placement) }
        brief = b
    }
}

private extension Brief {
    func merging(placement: PlacementResult?) -> Brief {
        var b = self
        b.placement = placement
        return b
    }
}

extension IntakeModel {
    /// A model already at a given point, for previews.
    static func preview(messages: [(ChatMessage.Role, String)], suggestions: [String] = [], waiting: Bool = false,
                        failure: Failure? = nil, declined: String? = nil, done: Bool = false,
                        offersPlacement: Bool = false, draft: BriefDraft = BriefDraft()) -> IntakeModel {
        let model = IntakeModel(makeClient: { nil })
        model.messages = messages.map { Message(role: $0.0, text: $0.1) }
        model.suggestions = suggestions
        model.isWaiting = waiting
        model.failure = failure
        model.declined = declined
        model.isDone = done
        model.offersPlacement = offersPlacement
        model.draft = draft
        model.brief = Brief(draft: draft)
        return model
    }
}
