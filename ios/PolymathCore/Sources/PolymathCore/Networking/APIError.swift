import Foundation

/// Every way a backend call can fail, mapped from transport errors and problem+json slugs so screens can
/// react to each case instead of showing a generic failure.
public enum APIError: Error, Equatable, Sendable {
    case notConfigured
    case unreachable(String)
    case unauthorized
    case clientOutdated(String?)
    case rateLimited(retryAfter: Int?)
    /// `invalid_brief` (422): `problem.errors` names the fields to fix.
    case invalidBrief(Problem)
    /// `topic_declined` (422): `problem.detail` explains why and may suggest a safe alternative course.
    case topicDeclined(Problem)
    /// `capability_missing` (422): the provider lacks vision or search for this call.
    case capabilityMissing(Problem)
    /// `budget_exceeded` (409): the build would pass its token budget; the job waits in `needs_input`.
    case budgetExceeded(Problem)
    /// `job_not_found` (404): the build expired or was deleted.
    case jobNotFound
    /// `provider_unavailable` (503): the AI provider is down after retries and fallbacks.
    case providerUnavailable(Problem)
    /// `stage_failed` (500): a pipeline stage failed twice; the build can be retried from it.
    case stageFailed(Problem)
    case server(Problem)
    case unexpectedStatus(Int)
    case decoding(String)

    static func from(status: Int, body: Data) -> APIError {
        let problem = try? JSONDecoder().decode(Problem.self, from: body)
        switch (status, problem?.type) {
        case (401, _), (_, "unauthorized"): return .unauthorized
        case (426, _), (_, "client_outdated"), (_, "schema_unsupported"): return .clientOutdated(problem?.detail)
        case (429, _), (_, "rate_limited"): return .rateLimited(retryAfter: problem?.retryAfter)
        case (_, "job_not_found"): return .jobNotFound
        default:
            guard let problem else { return .unexpectedStatus(status) }
            switch problem.type {
            case "invalid_brief": return .invalidBrief(problem)
            case "topic_declined": return .topicDeclined(problem)
            case "capability_missing": return .capabilityMissing(problem)
            case "budget_exceeded": return .budgetExceeded(problem)
            case "provider_unavailable": return .providerUnavailable(problem)
            case "stage_failed": return .stageFailed(problem)
            default: return .server(problem)
            }
        }
    }

    static func from(transport error: any Error) -> APIError {
        if let urlError = error as? URLError {
            switch urlError.code {
            case .cannotFindHost: return .unreachable(String(localized: "The server name couldn't be found.", bundle: .module))
            case .cannotConnectToHost: return .unreachable(String(localized: "The server refused the connection.", bundle: .module))
            case .timedOut: return .unreachable(String(localized: "The server didn't answer in time.", bundle: .module))
            case .notConnectedToInternet, .networkConnectionLost:
                return .unreachable(String(localized: "This iPhone is offline.", bundle: .module))
            case .secureConnectionFailed, .serverCertificateUntrusted, .serverCertificateHasBadDate,
                 .serverCertificateNotYetValid, .serverCertificateHasUnknownRoot:
                return .unreachable(String(localized: "The server's HTTPS certificate isn't trusted.", bundle: .module))
            case .appTransportSecurityRequiresSecureConnection:
                return .unreachable(String(localized: "This address needs HTTPS.", bundle: .module))
            default: break
            }
        }
        return .unreachable(String(localized: "The server couldn't be reached.", bundle: .module))
    }

    /// Worth trying again by itself after a pause: the network, a proxy in front of the server, or the provider.
    public var isTransient: Bool {
        switch self {
        case .unreachable, .rateLimited, .providerUnavailable: true
        case .unexpectedStatus(let code): code == 502 || code == 503 || code == 504
        default: false
        }
    }
}
