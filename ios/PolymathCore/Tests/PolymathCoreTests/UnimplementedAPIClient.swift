@testable import PolymathCore

/// Fakes in these tests only answer the calls they're about; every builder call fails unless a fake implements it.
extension APIClient {
    func intakeTurn(_ request: IntakeRequest) async throws(APIError) -> IntakeTurn { throw .unexpectedStatus(501) }
    func placement(_ request: PlacementRequest) async throws(APIError) -> QuizDTO { throw .unexpectedStatus(501) }
    func startBuild(_ request: StartBuildRequest) async throws(APIError) -> JobID { throw .unexpectedStatus(501) }
    func job(_ id: JobID) async throws(APIError) -> JobDTO { throw .unexpectedStatus(501) }
    func package(for id: JobID) async throws(APIError) -> CoursePackage { throw .unexpectedStatus(501) }
    func cancelBuild(_ id: JobID) async throws(APIError) { throw .unexpectedStatus(501) }
    func retryBuild(_ id: JobID) async throws(APIError) -> JobID { throw .unexpectedStatus(501) }
}
