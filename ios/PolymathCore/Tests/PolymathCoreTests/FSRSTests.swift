import Foundation
import Testing
@testable import PolymathCore

/// Replays reviews recorded from py-fsrs 6.3.4 (shared/fixtures/fsrs/vectors.json) and requires the same state,
/// stability, difficulty and due time after every review.
@Suite struct FSRSTests {
    struct Step: Decodable {
        let rating: String, delaySeconds: Int, state: String, step: Int?
        let stability: Double?, difficulty: Double?, dueSeconds: Int
    }
    struct Case: Decodable, CustomTestStringConvertible, Sendable {
        let name: String
        let steps: [Step]
        var testDescription: String { name }
    }
    struct Vectors: Decodable {
        let generator: String, parameters: [Double], desiredRetention: Double
        let learningStepsSeconds: [Double], relearningStepsSeconds: [Double], maximumIntervalDays: Int
        let cases: [Case]
    }

    static let vectors: Vectors = {
        let url = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appending(path: "shared/fixtures/fsrs/vectors.json")
        return try! JSONDecoder().decode(Vectors.self, from: Data(contentsOf: url))
    }()

    static var reference: FSRSScheduler {
        let v = vectors
        return FSRSScheduler(parameters: FSRSParameters(
            weights: v.parameters, desiredRetention: v.desiredRetention, learningSteps: v.learningStepsSeconds,
            relearningSteps: v.relearningStepsSeconds, maximumIntervalDays: v.maximumIntervalDays, enableFuzzing: false))
    }

    static let start = Date(timeIntervalSince1970: 1_767_258_000)  // 2026-01-01 09:00 UTC

    @Test func vectorsComeFromTheReferenceImplementation() {
        #expect(Self.vectors.generator == "py-fsrs 6.3.4")
        #expect(Self.vectors.parameters == FSRSParameters.defaultWeights)
        #expect(Self.vectors.cases.count >= 20)
    }

    @Test(arguments: vectors.cases)
    func matchesReference(_ c: Case) {
        let scheduler = Self.reference
        var card = CardState.new
        var now = Self.start
        for (i, expected) in c.steps.enumerated() {
            now = now.addingTimeInterval(TimeInterval(expected.delaySeconds))
            let rating: Rating = ["again": .again, "hard": .hard, "good": .good, "easy": .easy][expected.rating]!
            (card, _) = scheduler.review(card, rating: rating, at: now)
            let where_ = "review \(i + 1) (\(expected.rating))"
            #expect(card.phase.rawValue == expected.state, "\(where_): phase")
            #expect(card.step == expected.step, "\(where_): step")
            #expect(Int(card.due!.timeIntervalSince(now).rounded()) == expected.dueSeconds, "\(where_): due")
            if let s = expected.stability { #expect(abs(card.stability! - s) <= 1e-9 * max(1, s), "\(where_): stability") }
            if let d = expected.difficulty { #expect(abs(card.difficulty! - d) <= 1e-9 * max(1, d), "\(where_): difficulty") }
        }
    }

    @Test func previewMatchesTheSpecExample() {
        // A new card: Again 1 minute, Hard 5.5 minutes, Good 10 minutes, Easy a few days.
        let preview = FSRSScheduler().preview(.new, at: Self.start)
        #expect(preview[.again] == 60)
        #expect(preview[.hard] == 330)
        #expect(preview[.good] == 600)
        #expect(preview[.easy]! >= 86_400 * 2)
        // Previews increase with the rating.
        #expect(preview[.again]! < preview[.hard]! && preview[.hard]! < preview[.good]! && preview[.good]! < preview[.easy]!)
    }

    @Test func countsRepsAndLapses() {
        let s = Self.reference
        var card = CardState.new
        var now = Self.start
        for rating in [Rating.good, .good, .good, .again, .good] {
            (card, _) = s.review(card, rating: rating, at: now)
            now = card.due!
        }
        #expect(card.reps == 5)
        #expect(card.lapses == 1)
        #expect(card.phase == .review)
    }

    @Test func logRecordsPhaseBeforeAndElapsedDays() {
        let s = Self.reference
        let (first, log1) = s.review(.new, rating: .good, at: Self.start)
        #expect(log1.phaseBefore == .new && log1.elapsedDays == 0)
        let later = Self.start.addingTimeInterval(86_400 * 3 + 100)
        let (_, log2) = s.review(first, rating: .good, at: later)
        #expect(log2.phaseBefore == .learning && log2.elapsedDays == 3)
    }

    @Test func maximumIntervalIsTheSpecs365Days() {
        let s = FSRSScheduler(parameters: FSRSParameters(enableFuzzing: false))
        var card = CardState.new
        var now = Self.start
        for _ in 0..<10 {
            (card, _) = s.review(card, rating: .easy, at: now)
            now = card.due!
        }
        #expect(card.due!.timeIntervalSince(card.lastReview!) == 365 * 86_400)
    }

    @Test func fuzzStaysInRangeAndIsDeterministicWithAFixedSource() {
        // A card due in 46 days fuzzes to 44...48 (py-fsrs ranges: 1 + 0.15·4.5 + 0.1·13 + 0.05·26 = 4.275).
        let plain = Self.reference
        var card = CardState.new
        var now = Self.start
        for _ in 0..<4 { (card, _) = plain.review(card, rating: .good, at: now); now = card.due! }
        #expect(card.due!.timeIntervalSince(card.lastReview!) == 46 * 86_400)
        let base = card
        var p = Self.reference.parameters
        p.enableFuzzing = true
        for (value, expectedDays) in [(0.0, 42), (0.999, 50), (0.5, 46)] {
            let fuzzed = FSRSScheduler(parameters: p, random: { value })
            var c = CardState.new
            var t = Self.start
            for _ in 0..<3 { (c, _) = plain.review(c, rating: .good, at: t); t = c.due! }
            (c, _) = fuzzed.review(c, rating: .good, at: t)
            #expect(Int(c.due!.timeIntervalSince(t) / 86_400) == expectedDays, "random \(value)")
        }
        _ = base
    }

    @Test func retrievabilityFallsOverTime() {
        let s = Self.reference
        var card = CardState.new
        (card, _) = s.review(card, rating: .easy, at: Self.start)
        let r0 = s.retrievability(card, at: Self.start)
        let r1 = s.retrievability(card, at: Self.start.addingTimeInterval(86_400 * 8))
        let r2 = s.retrievability(card, at: Self.start.addingTimeInterval(86_400 * 60))
        #expect(r0 == 1)
        #expect(abs(r1 - 0.9) < 0.02)  // due when retrievability reaches the 90% target
        #expect(r2 < r1)
        #expect(s.retrievability(.new, at: Self.start) == 0)
    }
}
