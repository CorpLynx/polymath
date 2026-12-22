import Foundation
import PolymathCore
import PolymathData

/// Launch arguments that put the sample course into a known study state, for UI tests and screenshots.
/// They only touch the in-memory store (`--in-memory-store`), never real data.
@MainActor
enum TestSeeds {
    static func apply(_ arguments: [String], store: Store, now: Date = .now) {
        guard arguments.contains("--in-memory-store"), let course = store.mostRecentCourse() else { return }
        let module1 = course.orderedModules[0]
        if arguments.contains("--seed-due-reviews") {
            // Lesson 1 done and its cards introduced two days ago: all nine are due now.
            let lesson = module1.orderedLessons[0]
            store.markComplete(lesson, at: now.addingTimeInterval(-2 * 86_400))
            for card in lesson.cards ?? [] {
                store.review(card, rating: .good, durationMs: nil, at: now.addingTimeInterval(-2 * 86_400))
            }
        }
        if arguments.contains("--seed-gate-ready") {
            for lesson in module1.orderedLessons { store.markComplete(lesson, at: now.addingTimeInterval(-3600)) }
        }
        if arguments.contains("--seed-backlog") {
            // Every card reviewed two months ago and not since: far more due than a normal day.
            for card in course.allCards {
                store.review(card, rating: .easy, durationMs: nil, at: now.addingTimeInterval(-60 * 86_400))
            }
        }
    }
}
