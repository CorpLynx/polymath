## Swift service interfaces

Features depend on protocols, never on concrete network or storage code, so every screen runs against mocks in previews and UI tests. Network types (DTOs) stay separate from SwiftData `@Model` types; only the importer maps between them.

```swift
protocol APIClient: Sendable {
    func providers() async throws -> [ProviderInfo]
    func intakeTurn(_ request: IntakeRequest) async throws -> IntakeTurn
    func placement(for brief: Brief) async throws -> QuizDTO
    func startBuild(_ brief: Brief, provider: String?) async throws -> JobID
    func job(_ id: JobID) async throws -> JobDTO
    func package(for id: JobID) async throws -> CoursePackage
    func revise(_ id: JobID, instructions: String, itemIDs: [String]) async throws -> JobID
    func regenerateItem(_ id: JobID, itemID: String, mode: ItemMode) async throws -> PackageItem
    func moduleContent(_ snapshot: CourseSnapshot, moduleID: String) async throws -> JobID
    func grade(_ request: GradeRequest) async throws -> GradeResult
    func critique(_ request: CritiqueRequest) async throws -> CritiqueDTO
    func cards(fromSelection text: String, lessonID: String) async throws -> [CardDTO]
    func sendFeedback(_ report: FeedbackDTO) async throws
    func registerDevice(pushToken: Data) async throws
}

protocol EventStreamClient: Sendable {
    func buildEvents(_ id: JobID, lastEventID: String?) -> AsyncThrowingStream<BuildEvent, Error>
    func tutorReply(_ request: TutorRequest) -> AsyncThrowingStream<String, Error>
}

protocol CardScheduler: Sendable {
    func review(_ card: CardState, rating: Rating, at now: Date) -> (CardState, ReviewLogDTO)
    func preview(_ card: CardState, at now: Date) -> [Rating: TimeInterval]
}

struct SessionPlanner {        // pure: takes a value snapshot, never a ModelContext
    func plan(budgetMinutes: Int, now: Date, snapshot: StudySnapshot) -> [SessionItem]
}

@MainActor protocol PackageImporter {
    func importPackage(_ package: CoursePackage, into context: ModelContext) throws -> Course
    func merge(_ package: CoursePackage, into course: Course, context: ModelContext) throws -> MergeSummary
}

protocol NotificationScheduling: Sendable {
    func reschedule(profile: LearnerProfileSnapshot, today: StudyDaySnapshot) async
}
```

- An `AppEnvironment` holds `live` and `mock` implementations and is injected through custom SwiftUI `@Environment` keys.
- Pure logic (scheduling, planning, progress math, merge decisions) works on value snapshots so unit tests need no SwiftData store.
- All writes to SwiftData happen on the main actor through a small `Store` type; background work hands results back to it.
