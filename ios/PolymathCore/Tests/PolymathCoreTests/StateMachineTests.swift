import Testing
@testable import PolymathCore

@Suite struct StateMachineTests {
    struct Pair<S: StateMachine>: CustomTestStringConvertible, Sendable {
        let from: S, to: S
        var testDescription: String { "\(from.rawValue) -> \(to.rawValue)" }
    }

    static let jobAllowed: Set<String> = [
        "queued>running", "queued>cancelled", "running>succeeded", "running>needs_input", "running>failed",
        "running>cancelled", "needs_input>running", "needs_input>cancelled", "failed>running", "failed>cancelled",
    ]
    static let jobPairs = BuildJobStatus.allCases.flatMap { a in BuildJobStatus.allCases.map { Pair(from: a, to: $0) } }

    @Test(arguments: jobPairs)
    func buildJob(pair: Pair<BuildJobStatus>) throws {
        if Self.jobAllowed.contains("\(pair.from.rawValue)>\(pair.to.rawValue)") {
            #expect(try pair.from.transition(to: pair.to) == pair.to)
        } else {
            #expect(throws: InvalidTransition.self) { try pair.from.transition(to: pair.to) }
        }
    }

    static let moduleAllowed: Set<String> = ["locked>available", "available>inProgress", "inProgress>mastered"]
    static let modulePairs = ModuleState.allCases.flatMap { a in ModuleState.allCases.map { Pair(from: a, to: $0) } }

    @Test(arguments: modulePairs)
    func module(pair: Pair<ModuleState>) throws {
        if Self.moduleAllowed.contains("\(pair.from.rawValue)>\(pair.to.rawValue)") {
            #expect(try pair.from.transition(to: pair.to) == pair.to)
        } else {
            #expect(throws: InvalidTransition.self) { try pair.from.transition(to: pair.to) }
        }
    }

    @Test func moduleOneStartsAvailable() {
        #expect(ModuleState.initial(order: 1) == .available)
        #expect(ModuleState.initial(order: 2) == .locked)
    }

    static let courseAllowed: Set<String> = [
        "draft>active", "active>paused", "paused>active", "active>completed",
        "active>archived", "paused>archived", "completed>archived",
    ]
    static let coursePairs = CourseStatus.allCases.filter { $0 != .archived }
        .flatMap { a in CourseStatus.allCases.map { (a, $0) } }.map { "\($0.0.rawValue)>\($0.1.rawValue)" }

    @Test(arguments: coursePairs)
    func course(pair: String) throws {
        let parts = pair.split(separator: ">").map(String.init)
        let from = CourseLifecycle(status: CourseStatus(rawValue: parts[0])!)
        let to = CourseStatus(rawValue: parts[1])!
        if Self.courseAllowed.contains(pair) {
            #expect(try from.transition(to: to).status == to)
        } else {
            #expect(throws: InvalidTransition.self) { try from.transition(to: to) }
        }
    }

    @Test(arguments: [CourseStatus.active, .paused, .completed])
    func archivedReturnsToItsPreviousStatusOnly(previous: CourseStatus) throws {
        let archived = try CourseLifecycle(status: previous).transition(to: .archived)
        #expect(archived.status == .archived && archived.statusBeforeArchive == previous)
        #expect(try archived.unarchived().status == previous)
        for other in CourseStatus.allCases where other != previous {
            #expect(throws: InvalidTransition.self) { try archived.transition(to: other) }
        }
        #expect(throws: InvalidTransition.self) { try CourseLifecycle(status: .active).unarchived() }
    }
}
