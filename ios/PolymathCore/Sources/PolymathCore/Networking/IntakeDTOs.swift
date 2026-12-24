import Foundation

// Mirrors backend/app/schemas/intake.py: the brief and the intake conversation that produces it
// (POST /v1/intake/turn, POST /v1/placement). camelCase on the wire.

/// Python's `Format`: how the learner likes to learn.
public enum LearningFormat: String, Codable, Sendable, CaseIterable { case read, watch, practice, project }

/// Python's `BookBudget`: whether the course may use books that cost money.
public enum BookBudget: String, Codable, Sendable, CaseIterable {
    case freeOnly = "free_only"
    case some
    case any
}

/// A date without time or time zone: Python's `date`, "YYYY-MM-DD" on the wire.
public struct CalendarDate: Codable, Hashable, Sendable, Comparable, CustomStringConvertible {
    public var year: Int
    public var month: Int
    public var day: Int

    private static var gregorian: Calendar { Calendar(identifier: .gregorian) }

    public init?(year: Int, month: Int, day: Int) {
        let parts = DateComponents(year: year, month: month, day: day)
        guard (1...9999).contains(year), parts.isValidDate(in: Self.gregorian) else { return nil }
        self.year = year
        self.month = month
        self.day = day
    }

    public init?(_ text: String) {
        let parts = text.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3, parts[0].count == 4, parts[1].count == 2, parts[2].count == 2,
              let y = Int(parts[0]), let m = Int(parts[1]), let d = Int(parts[2])
        else { return nil }
        self.init(year: y, month: m, day: d)
    }

    /// The calendar day `date` falls on in `timeZone`.
    public init(_ date: Date, timeZone: TimeZone = .current) {
        var cal = Self.gregorian
        cal.timeZone = timeZone
        let c = cal.dateComponents([.year, .month, .day], from: date)
        year = c.year ?? 1970
        month = c.month ?? 1
        day = c.day ?? 1
    }

    /// Midnight at the start of this day in `timeZone`.
    public func date(timeZone: TimeZone = .current) -> Date {
        var cal = Self.gregorian
        cal.timeZone = timeZone
        return cal.date(from: DateComponents(year: year, month: month, day: day)) ?? .distantPast
    }

    public var description: String { String(format: "%04d-%02d-%02d", year, month, day) }

    public static func < (a: CalendarDate, b: CalendarDate) -> Bool {
        (a.year, a.month, a.day) < (b.year, b.month, b.day)
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.singleValueContainer()
        let text = try c.decode(String.self)
        guard let value = CalendarDate(text) else {
            throw DecodingError.dataCorruptedError(in: c, debugDescription: "expected YYYY-MM-DD, got \(text)")
        }
        self = value
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.singleValueContainer()
        try c.encode(description)
    }
}

public struct ObjectiveMastery: Codable, Hashable, Sendable {
    public var objectiveID: String
    public var text: String
    /// 0...1
    public var mastery: Double

    public init(objectiveID: String, text: String, mastery: Double) {
        self.objectiveID = objectiveID
        self.text = text
        self.mastery = mastery
    }

    enum CodingKeys: String, CodingKey {
        case objectiveID = "objectiveId"
        case text, mastery
    }
}

/// Set by Level up: what the learner did in the course before this one. No notes or answers.
public struct PreviousCourseSummary: Codable, Hashable, Sendable {
    public var title: String
    public var level: Level
    public var objectives: [ObjectiveMastery]
    public var weakObjectiveIDs: [String]
    public var coreTextTitle: String?
    public var chaptersCovered: [String]
    public var critiqueScores: [String: [Double]]

    public init(title: String, level: Level, objectives: [ObjectiveMastery] = [], weakObjectiveIDs: [String] = [],
                coreTextTitle: String? = nil, chaptersCovered: [String] = [], critiqueScores: [String: [Double]] = [:]) {
        self.title = title
        self.level = level
        self.objectives = objectives
        self.weakObjectiveIDs = weakObjectiveIDs
        self.coreTextTitle = coreTextTitle
        self.chaptersCovered = chaptersCovered
        self.critiqueScores = critiqueScores
    }

    enum CodingKeys: String, CodingKey {
        case title, level, objectives, coreTextTitle, chaptersCovered, critiqueScores
        case weakObjectiveIDs = "weakObjectiveIds"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        title = try c.decode(String.self, forKey: .title)
        level = try c.decode(Level.self, forKey: .level)
        objectives = try c.decodeIfPresent([ObjectiveMastery].self, forKey: .objectives) ?? []
        weakObjectiveIDs = try c.decodeIfPresent([String].self, forKey: .weakObjectiveIDs) ?? []
        coreTextTitle = try c.decodeIfPresent(String.self, forKey: .coreTextTitle)
        chaptersCovered = try c.decodeIfPresent([String].self, forKey: .chaptersCovered) ?? []
        critiqueScores = try c.decodeIfPresent([String: [Double]].self, forKey: .critiqueScores) ?? [:]
    }
}

/// A confirmed course brief (StartBuildRequest.brief).
public struct Brief: Codable, Hashable, Sendable {
    public static let dailyMinutesRange = 5...240

    public var topic: String
    /// What is in and out.
    public var scope: String
    /// The learner's end goal, in their words.
    public var goal: String
    public var reason: String?
    public var level: Level
    public var priorKnowledge: [String]
    public var placement: PlacementResult?
    public var dailyMinutes: Int
    public var targetDate: CalendarDate?
    /// At least one.
    public var formats: [LearningFormat]
    public var bookBudget: BookBudget
    public var language: String
    public var notes: String?
    public var previousCourse: PreviousCourseSummary?

    public init(topic: String, scope: String = "", goal: String = "", reason: String? = nil, level: Level = .beginner,
                priorKnowledge: [String] = [], placement: PlacementResult? = nil, dailyMinutes: Int = 20,
                targetDate: CalendarDate? = nil, formats: [LearningFormat] = [.read, .watch, .practice],
                bookBudget: BookBudget = .freeOnly, language: String = "en", notes: String? = nil,
                previousCourse: PreviousCourseSummary? = nil) {
        self.topic = topic
        self.scope = scope
        self.goal = goal
        self.reason = reason
        self.level = level
        self.priorKnowledge = priorKnowledge
        self.placement = placement
        self.dailyMinutes = dailyMinutes
        self.targetDate = targetDate
        self.formats = formats
        self.bookBudget = bookBudget
        self.language = language
        self.notes = notes
        self.previousCourse = previousCourse
    }

    /// The brief an intake draft describes, with defaults for whatever the conversation didn't settle.
    public init(draft: BriefDraft, defaultDailyMinutes: Int = 20) {
        self.init(topic: draft.topic ?? "", scope: draft.scope ?? "", goal: draft.goal ?? "", reason: draft.reason,
                  level: draft.level ?? .beginner, priorKnowledge: draft.priorKnowledge ?? [],
                  dailyMinutes: min(max(draft.dailyMinutes ?? defaultDailyMinutes, 5), 240),
                  targetDate: draft.targetDate,
                  formats: (draft.formats?.isEmpty == false ? draft.formats : nil) ?? [.read, .watch, .practice],
                  bookBudget: draft.bookBudget ?? .freeOnly, language: draft.language ?? "en", notes: draft.notes)
    }

    enum CodingKeys: String, CodingKey {
        case topic, scope, goal, reason, level, priorKnowledge, placement, dailyMinutes, targetDate, formats,
             bookBudget, language, notes, previousCourse
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        topic = try c.decode(String.self, forKey: .topic)
        scope = try c.decode(String.self, forKey: .scope)
        goal = try c.decode(String.self, forKey: .goal)
        reason = try c.decodeIfPresent(String.self, forKey: .reason)
        level = try c.decode(Level.self, forKey: .level)
        priorKnowledge = try c.decodeIfPresent([String].self, forKey: .priorKnowledge) ?? []
        placement = try c.decodeIfPresent(PlacementResult.self, forKey: .placement)
        dailyMinutes = try c.decode(Int.self, forKey: .dailyMinutes)
        targetDate = try c.decodeIfPresent(CalendarDate.self, forKey: .targetDate)
        formats = try c.decode([LearningFormat].self, forKey: .formats)
        bookBudget = try c.decodeIfPresent(BookBudget.self, forKey: .bookBudget) ?? .freeOnly
        language = try c.decodeIfPresent(String.self, forKey: .language) ?? "en"
        notes = try c.decodeIfPresent(String.self, forKey: .notes)
        previousCourse = try c.decodeIfPresent(PreviousCourseSummary.self, forKey: .previousCourse)
    }
}

/// A brief while the intake chat is still filling it in: every field optional.
public struct BriefDraft: Codable, Hashable, Sendable {
    public var topic: String?
    public var scope: String?
    public var goal: String?
    public var reason: String?
    public var level: Level?
    public var priorKnowledge: [String]?
    public var dailyMinutes: Int?
    public var targetDate: CalendarDate?
    public var formats: [LearningFormat]?
    public var bookBudget: BookBudget?
    public var language: String?
    public var notes: String?

    public init(topic: String? = nil, scope: String? = nil, goal: String? = nil, reason: String? = nil,
                level: Level? = nil, priorKnowledge: [String]? = nil, dailyMinutes: Int? = nil,
                targetDate: CalendarDate? = nil, formats: [LearningFormat]? = nil, bookBudget: BookBudget? = nil,
                language: String? = nil, notes: String? = nil) {
        self.topic = topic
        self.scope = scope
        self.goal = goal
        self.reason = reason
        self.level = level
        self.priorKnowledge = priorKnowledge
        self.dailyMinutes = dailyMinutes
        self.targetDate = targetDate
        self.formats = formats
        self.bookBudget = bookBudget
        self.language = language
        self.notes = notes
    }

    /// This draft with every field the patch sets replaced (Python's `merged`).
    public func merged(_ patch: BriefDraft) -> BriefDraft {
        var d = self
        if let v = patch.topic { d.topic = v }
        if let v = patch.scope { d.scope = v }
        if let v = patch.goal { d.goal = v }
        if let v = patch.reason { d.reason = v }
        if let v = patch.level { d.level = v }
        if let v = patch.priorKnowledge { d.priorKnowledge = v }
        if let v = patch.dailyMinutes { d.dailyMinutes = v }
        if let v = patch.targetDate { d.targetDate = v }
        if let v = patch.formats { d.formats = v }
        if let v = patch.bookBudget { d.bookBudget = v }
        if let v = patch.language { d.language = v }
        if let v = patch.notes { d.notes = v }
        return d
    }

    /// Required brief fields still unanswered, in the order the intake asks (Python's `missing`).
    public var missing: [String] {
        var out: [String] = []
        if (topic ?? "").isEmpty { out.append("topic") }
        if (goal ?? "").isEmpty { out.append("goal") }
        if level == nil { out.append("level") }
        if dailyMinutes == nil { out.append("dailyMinutes") }
        if (formats ?? []).isEmpty { out.append("formats") }
        if (scope ?? "").isEmpty { out.append("scope") }
        return out
    }
}

public struct ChatMessage: Codable, Hashable, Sendable {
    public enum Role: String, Codable, Sendable { case user, assistant }
    /// The server rejects longer messages.
    public static let maxLength = 4000

    public var role: Role
    public var text: String

    public init(role: Role, text: String) {
        self.role = role
        self.text = text
    }
}

/// POST /v1/intake/turn. The app sends the whole conversation so far and the current draft; the server keeps no
/// state.
public struct IntakeRequest: Codable, Hashable, Sendable {
    /// The server accepts at most this many messages.
    public static let maxMessages = 40

    public var messages: [ChatMessage]
    public var brief: BriefDraft
    public var provider: String?

    public init(messages: [ChatMessage], brief: BriefDraft = BriefDraft(), provider: String? = nil) {
        self.messages = messages
        self.brief = brief
        self.provider = provider
    }
}

public struct IntakeTurn: Codable, Hashable, Sendable {
    /// The opening question, the same for everyone, so the app shows it without asking a model (the server
    /// answers a conversation without a learner message the same way: backend/app/intake.py GREETING).
    public static let greeting = IntakeTurn(
        message: String(localized: "What do you want to learn? Name the subject and, if you like, which part of it.",
                        bundle: .module),
        suggestedReplies: ["Organic chemistry", "Latin for reading Caesar", "Film photography", "Linear algebra"])

    public var message: String
    /// At most four.
    public var suggestedReplies: [String]
    public var briefPatch: BriefDraft
    public var done: Bool
    public var offerPlacement: Bool

    public init(message: String, suggestedReplies: [String] = [], briefPatch: BriefDraft = BriefDraft(),
                done: Bool = false, offerPlacement: Bool = false) {
        self.message = message
        self.suggestedReplies = suggestedReplies
        self.briefPatch = briefPatch
        self.done = done
        self.offerPlacement = offerPlacement
    }

    enum CodingKeys: String, CodingKey { case message, suggestedReplies, briefPatch, done, offerPlacement }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        message = try c.decode(String.self, forKey: .message)
        suggestedReplies = try c.decodeIfPresent([String].self, forKey: .suggestedReplies) ?? []
        briefPatch = try c.decodeIfPresent(BriefDraft.self, forKey: .briefPatch) ?? BriefDraft()
        done = try c.decodeIfPresent(Bool.self, forKey: .done) ?? false
        offerPlacement = try c.decodeIfPresent(Bool.self, forKey: .offerPlacement) ?? false
    }
}

/// POST /v1/placement. Answers with a `QuizDTO` of kind `placement`.
public struct PlacementRequest: Codable, Hashable, Sendable {
    public var brief: BriefDraft
    public var provider: String?

    public init(brief: BriefDraft, provider: String? = nil) {
        self.brief = brief
        self.provider = provider
    }
}
