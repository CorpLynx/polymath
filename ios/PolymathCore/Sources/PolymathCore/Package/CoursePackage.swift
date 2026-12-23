import Foundation

// Mirrors backend/app/schemas/course_package.py (and shared/course.schema.json) field for field.
// The value types here (Objective, SourceRef, QuizQuestion, ...) are also stored inside SwiftData models.

public enum Level: String, Codable, Sendable, CaseIterable { case beginner, intermediate, advanced }
public enum BloomLevel: String, Codable, Sendable { case remember, understand, apply, analyze, evaluate, create }
public enum LessonKind: String, Codable, Sendable, CaseIterable { case read, watch, practice, project, critique }
public enum QuestionType: String, Codable, Sendable { case mcq, multiSelect, shortAnswer, ordering, workedProblem }
public enum Difficulty: String, Codable, Sendable { case easy, medium, hard }
public enum QuizKind: String, Codable, Sendable { case placement, lesson, gate }
public enum CardType: String, Codable, Sendable { case basic, cloze, typed, image }
public enum ContentStatus: String, Codable, Sendable { case ready, pending }
public enum SourceKind: String, Codable, Sendable {
    case textbook, book, article, video, paper, course, userFile, simulation
}
public enum SourceProvider: String, Codable, Sendable {
    case openstax, libretexts, openlibrary, gutenberg, arxiv, youtube, web, user, phet, mitocw, perseus,
         wikipedia, googlebooks
}
public enum SourceAccess: String, Codable, Sendable { case freeFullText, borrow, buy, userOwned }

public struct Objective: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var text: String
    public var bloomLevel: BloomLevel

    public init(id: String, text: String, bloomLevel: BloomLevel) {
        self.id = id
        self.text = text
        self.bloomLevel = bloomLevel
    }
}

public struct SourceRef: Codable, Hashable, Sendable {
    public var sourceID: String
    /// Chapter, page range or video timestamps, for example "§2.3" or "0:00–11:21". Empty for the whole source.
    public var locator: String

    public init(sourceID: String, locator: String = "") {
        self.sourceID = sourceID
        self.locator = locator
    }

    enum CodingKeys: String, CodingKey {
        case sourceID = "sourceId"
        case locator
    }
}

public struct QuizQuestion: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var type: QuestionType
    public var prompt: String
    public var options: [String]?
    /// One entry for mcq, shortAnswer and workedProblem; several for multiSelect and ordering.
    public var answers: [String]
    public var explanation: String
    public var objectiveID: String
    public var difficulty: Difficulty

    public init(id: String, type: QuestionType, prompt: String, options: [String]? = nil, answers: [String],
                explanation: String, objectiveID: String, difficulty: Difficulty = .medium) {
        self.id = id
        self.type = type
        self.prompt = prompt
        self.options = options
        self.answers = answers
        self.explanation = explanation
        self.objectiveID = objectiveID
        self.difficulty = difficulty
    }

    /// multiSelect and ordering carry a list on the wire; the others a single string.
    public var hasListAnswer: Bool { type == .multiSelect || type == .ordering }

    enum CodingKeys: String, CodingKey {
        case id, type, prompt, options, answer, explanation, difficulty
        case objectiveID = "objectiveId"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        type = try c.decode(QuestionType.self, forKey: .type)
        prompt = try c.decode(String.self, forKey: .prompt)
        options = try c.decodeIfPresent([String].self, forKey: .options)
        if let list = try? c.decode([String].self, forKey: .answer) {
            answers = list
        } else {
            answers = [try c.decode(String.self, forKey: .answer)]
        }
        explanation = try c.decode(String.self, forKey: .explanation)
        objectiveID = try c.decode(String.self, forKey: .objectiveID)
        difficulty = try c.decodeIfPresent(Difficulty.self, forKey: .difficulty) ?? .medium
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(type, forKey: .type)
        try c.encode(prompt, forKey: .prompt)
        try c.encodeIfPresent(options, forKey: .options)
        if hasListAnswer { try c.encode(answers, forKey: .answer) } else { try c.encode(answers.first ?? "", forKey: .answer) }
        try c.encode(explanation, forKey: .explanation)
        try c.encode(objectiveID, forKey: .objectiveID)
        try c.encode(difficulty, forKey: .difficulty)
    }
}

public struct QuizDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var kind: QuizKind
    public var passThreshold: Double
    /// Gate quizzes draw this many questions from the pool; nil means every question.
    public var questionCount: Int?
    public var questions: [QuizQuestion]

    public init(id: String, kind: QuizKind, passThreshold: Double = 0.8, questionCount: Int? = nil,
                questions: [QuizQuestion]) {
        self.id = id
        self.kind = kind
        self.passThreshold = passThreshold
        self.questionCount = questionCount
        self.questions = questions
    }
}

public struct CardDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var type: CardType
    public var front: String
    public var back: String
    public var tags: [String]
    public var imageURL: String?

    enum CodingKeys: String, CodingKey {
        case id, type, front, back, tags
        case imageURL = "imageUrl"
    }
}

public struct RubricCriterion: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var description: String
    public var objectiveID: String?

    enum CodingKeys: String, CodingKey {
        case id, name, description
        case objectiveID = "objectiveId"
    }
}

public struct LessonDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var kind: LessonKind
    public var title: String
    public var estMinutes: Int
    public var objectiveIDs: [String]
    public var bodyMarkdown: String?
    public var isAIWritten: Bool
    public var sourceRefs: [SourceRef]
    public var quiz: QuizDTO?
    public var cards: [CardDTO]
    public var rubric: [RubricCriterion]?

    enum CodingKeys: String, CodingKey {
        case id, kind, title, estMinutes, bodyMarkdown, isAIWritten, sourceRefs, quiz, cards, rubric
        case objectiveIDs = "objectiveIds"
    }
}

public struct ModuleDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var order: Int
    public var title: String
    public var summary: String
    public var objectives: [Objective]
    public var lessons: [LessonDTO]
    public var gateQuiz: QuizDTO?
    public var contentStatus: ContentStatus
}

public struct SourceDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var kind: SourceKind
    public var title: String
    public var authors: [String]
    public var url: String?
    public var provider: SourceProvider
    public var access: SourceAccess
    public var license: String?
    public var sections: [String]
    /// Locator (as used in source refs and citations) -> URL of that part of the source.
    public var sectionURLs: [String: String]
    public var aiSummary: String
    public var isCore: Bool

    enum CodingKeys: String, CodingKey {
        case id, kind, title, authors, url, provider, access, license, sections, aiSummary, isCore
        case sectionURLs = "sectionUrls"
    }
}

public struct CourseInfoDTO: Codable, Hashable, Sendable {
    public var title: String
    public var subject: String
    public var goal: String
    public var level: Level
    public var dailyMinutes: Int
    public var estimatedHours: Double
    public var symbolName: String
    public var accentHue: Double
    public var language: String
}

public struct PlacementResult: Codable, Hashable, Sendable {
    public var score: Double
    public var knownObjectiveIDs: [String]

    public init(score: Double, knownObjectiveIDs: [String] = []) {
        self.score = score
        self.knownObjectiveIDs = knownObjectiveIDs
    }

    enum CodingKeys: String, CodingKey {
        case score
        case knownObjectiveIDs = "knownObjectiveIds"
    }
}

public struct RejectedSourceDTO: Codable, Hashable, Sendable {
    public var title: String
    public var url: String?
    public var reason: String
}

public struct TokenUsageDTO: Codable, Hashable, Sendable {
    public var input: Int
    public var output: Int

    enum CodingKeys: String, CodingKey {
        case input = "in"
        case output = "out"
    }
}

public struct StageRecordDTO: Codable, Hashable, Sendable {
    public var stage: String
    public var promptVersion: String
    public var provider: String
    public var model: String
}

public struct BuildReportDTO: Codable, Hashable, Sendable {
    public var warnings: [String]
    public var rejectedSources: [RejectedSourceDTO]
    public var tokens: TokenUsageDTO
    public var stages: [StageRecordDTO]
}

public struct CoursePackage: Codable, Hashable, Sendable {
    /// Package versions this app can read: the current one and the one before (`X-Client-Schema`).
    public static let supportedSchemaVersions: ClosedRange<Int> = 1...1

    public var schemaVersion: Int
    public var course: CourseInfoDTO
    public var modules: [ModuleDTO]
    public var sources: [SourceDTO]
    public var placement: PlacementResult?
    public var buildReport: BuildReportDTO

    public enum DecodingProblem: Error, Equatable {
        case unsupportedSchemaVersion(Int)
    }

    public static func decode(from data: Data) throws -> CoursePackage {
        let package = try JSONDecoder().decode(CoursePackage.self, from: data)
        guard supportedSchemaVersions.contains(package.schemaVersion) else {
            throw DecodingProblem.unsupportedSchemaVersion(package.schemaVersion)
        }
        return package
    }
}
