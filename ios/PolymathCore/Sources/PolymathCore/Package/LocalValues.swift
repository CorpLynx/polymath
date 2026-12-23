import Foundation

// Small Codable values stored inside SwiftData models that don't come from the course package.

/// Where the learner last stopped: a lesson and its position (scroll fraction for reading, seconds for video).
public struct ResumePoint: Codable, Hashable, Sendable {
    public var lessonID: UUID
    public var position: Double

    public init(lessonID: UUID, position: Double) {
        self.lessonID = lessonID
        self.position = position
    }
}

/// A placement result as a course stores it. SwiftData stores a single struct attribute field by field under its
/// property names, and `PlacementResult`'s wire names (`knownObjectiveIds`) differ from them, which traps on save.
public struct PlacementRecord: Codable, Hashable, Sendable {
    public var score: Double
    public var knownObjectiveIDs: [String]

    public init(score: Double, knownObjectiveIDs: [String]) {
        self.score = score
        self.knownObjectiveIDs = knownObjectiveIDs
    }

    public init(_ result: PlacementResult) {
        self.init(score: result.score, knownObjectiveIDs: result.knownObjectiveIDs)
    }
}

/// One answer in a quiz attempt. `overridden` is set when the learner taps "I was right".
public struct AnswerRecord: Codable, Hashable, Sendable {
    public var questionID: String
    public var objectiveID: String
    public var response: [String]
    public var correct: Bool
    public var overridden: Bool

    public init(questionID: String, objectiveID: String, response: [String], correct: Bool, overridden: Bool = false) {
        self.questionID = questionID
        self.objectiveID = objectiveID
        self.response = response
        self.correct = correct
        self.overridden = overridden
    }
}

/// A highlighted text range in a lesson or source: character offsets into the rendered text, plus the quote
/// itself so the highlight can be found again if the text changes.
public struct TextAnchor: Codable, Hashable, Sendable {
    public var start: Int
    public var end: Int
    public var quote: String

    public init(start: Int, end: Int, quote: String) {
        self.start = start
        self.end = end
        self.quote = quote
    }
}

/// One answered "Check yourself" question in a lesson.
public struct CheckRecord: Codable, Hashable, Sendable {
    public var objectiveID: String
    public var correct: Bool
    public var answeredAt: Date

    public init(objectiveID: String, correct: Bool, answeredAt: Date) {
        self.objectiveID = objectiveID
        self.correct = correct
        self.answeredAt = answeredAt
    }
}

public enum TutorRole: String, Codable, Sendable { case user, assistant }
public enum FeedbackReason: String, Codable, Sendable, CaseIterable { case wrong, unclear, tooEasy, tooHard }
public enum HighlightColor: String, Codable, Sendable, CaseIterable { case yellow, green, blue, pink }
