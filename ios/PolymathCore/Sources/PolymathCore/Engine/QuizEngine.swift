import Foundation

/// Checks answers on device: exact for choice questions, normalized for short answers.
public enum AnswerChecker {
    /// nil means it can't be checked automatically (worked problems: the learner compares with the solution).
    public static func check(_ question: QuizQuestion, response: [String]) -> Bool? {
        switch question.type {
        case .mcq:
            return response.count == 1 && question.answers.contains(response[0])
        case .multiSelect:
            return Set(response) == Set(question.answers)
        case .ordering:
            return response == question.answers
        case .shortAnswer:
            guard let given = response.first else { return false }
            return question.answers.contains { matches(given, $0) }
        case .workedProblem:
            return nil
        }
    }

    /// Case, spacing, accents (Latin macrons), a trailing period and dash style don't matter. Numbers match within
    /// 0.5%, and a unit, if the learner writes one, must match.
    public static func matches(_ given: String, _ expected: String) -> Bool {
        let a = normalize(given), b = normalize(expected)
        if a == b { return true }
        guard let (na, ua) = number(a), let (nb, ub) = number(b) else { return false }
        return abs(na - nb) <= max(1e-9, abs(nb) * 0.005) && (ua.isEmpty || ua == ub)
    }

    public static func normalize(_ text: String) -> String {
        var s = text.folding(options: [.diacriticInsensitive, .caseInsensitive, .widthInsensitive], locale: Locale(identifier: "en"))
        s = s.replacingOccurrences(of: "−", with: "-").replacingOccurrences(of: "–", with: "-")
        s = s.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        while s.hasSuffix(".") || s.hasSuffix("。") { s.removeLast() }
        return s.trimmingCharacters(in: .whitespaces)
    }

    private static func number(_ s: String) -> (Double, String)? {
        guard let match = s.firstMatch(of: /^(-?\d+(?:\.\d+)?)\s*(.*)$/), let value = Double(match.1) else { return nil }
        return (value, String(match.2))
    }
}

/// Picks a gate's questions from its pool: at least one per objective, then a mix of the rest.
public enum GateSampler {
    public static func sample(_ pool: [QuizQuestion], count: Int?, seed: UInt64) -> [QuizQuestion] {
        guard let count, count < pool.count else { return shuffled(pool, seed: seed) }
        var rng = SeededGenerator(seed: seed)
        var chosen: [QuizQuestion] = []
        // One question per objective, in objective order of first appearance.
        var seen: [String] = []
        for q in pool where !seen.contains(q.objectiveID) { seen.append(q.objectiveID) }
        for objective in seen {
            let options = pool.filter { $0.objectiveID == objective }
            chosen.append(options[Int(rng.next() % UInt64(options.count))])
        }
        // Fill the rest, preferring question types the gate has least of so far.
        var rest = pool.filter { q in !chosen.contains { $0.id == q.id } }
        rest = rest.sorted { $0.id < $1.id }.shuffled(using: &rng)
        while chosen.count < max(count, seen.count), !rest.isEmpty {
            let typeCounts = Dictionary(grouping: chosen, by: \.type).mapValues(\.count)
            let pick = rest.indices.min { (typeCounts[rest[$0].type] ?? 0) < (typeCounts[rest[$1].type] ?? 0) }!
            chosen.append(rest.remove(at: pick))
        }
        return chosen.shuffled(using: &rng)
    }

    private static func shuffled(_ pool: [QuizQuestion], seed: UInt64) -> [QuizQuestion] {
        var rng = SeededGenerator(seed: seed)
        return pool.shuffled(using: &rng)
    }
}

/// SplitMix64: a small deterministic generator, so a gate attempt can be reproduced from its seed.
public struct SeededGenerator: RandomNumberGenerator, Sendable {
    private var state: UInt64
    public init(seed: UInt64) { state = seed }
    public mutating func next() -> UInt64 {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}

public struct QuizResult: Hashable, Sendable {
    public var score: Double
    public var passed: Bool
    /// Objectives with every question on them answered correctly.
    public var masteredObjectiveIDs: Set<String>
    /// Objectives with at least one wrong answer, in the order they appear in the module.
    public var missedObjectiveIDs: [String]
}

public enum QuizScoring {
    /// Lesson quizzes pass at the threshold. Gates also need at least one correct answer per objective.
    public static func score(_ answers: [AnswerRecord], kind: QuizKind, passThreshold: Double,
                             objectiveOrder: [String]) -> QuizResult {
        guard !answers.isEmpty else {
            return QuizResult(score: 0, passed: false, masteredObjectiveIDs: [], missedObjectiveIDs: [])
        }
        let correct = answers.filter(\.correct).count
        let score = Double(correct) / Double(answers.count)
        let mastered = ProgressMath.masteredObjectives(answers: answers.map { ($0.objectiveID, $0.correct) })
        let tested = Set(answers.map(\.objectiveID))
        let order = objectiveOrder + tested.subtracting(objectiveOrder).sorted()
        let missed = order.filter { tested.contains($0) && !mastered.contains($0) }
        var passed = score >= passThreshold - 1e-9
        if kind == .gate {
            let anyRight = Set(answers.filter(\.correct).map(\.objectiveID))
            passed = passed && tested.isSubset(of: anyRight)
        }
        return QuizResult(score: score, passed: passed, masteredObjectiveIDs: mastered, missedObjectiveIDs: missed)
    }

    /// A failed gate can be retaken after 24 hours (or once remediation exists, after it's done).
    public static let retakeWait: TimeInterval = 24 * 3600
}

/// Numbers for the Study tab's charts.
public enum StudyStats {
    /// Reviews falling due on each of the next `days` study days. Anything already overdue counts on day one.
    public static func forecast(_ cards: [CardState], from now: Date, days: Int, calendar: StudyCalendar) -> [Int] {
        var counts = Array(repeating: 0, count: days)
        for card in cards where card.phase != .new {
            guard let due = card.due else { continue }
            let offset = max(0, calendar.studyDays(from: now, to: due))
            if offset < days { counts[offset] += 1 }
        }
        return counts
    }

    /// Share of reviews of cards already in review that weren't rated Again: how much the learner remembered.
    public static func retention(_ logs: [ReviewLogDTO]) -> Double? {
        let mature = logs.filter { $0.phaseBefore == .review }
        guard !mature.isEmpty else { return nil }
        return Double(mature.filter { $0.rating != .again }.count) / Double(mature.count)
    }
}
