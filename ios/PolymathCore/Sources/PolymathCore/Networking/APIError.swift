import Foundation

/// Every way a backend call can fail, mapped from transport errors and problem+json slugs so screens can
/// react to each case instead of showing a generic failure.
public enum APIError: Error, Equatable, Sendable {
    case notConfigured
    case unreachable(String)
    case unauthorized
    case clientOutdated(String?)
    case rateLimited(retryAfter: Int?)
    case server(Problem)
    case unexpectedStatus(Int)
    case decoding(String)

    static func from(status: Int, body: Data) -> APIError {
        let problem = try? JSONDecoder().decode(Problem.self, from: body)
        switch (status, problem?.type) {
        case (401, _), (_, "unauthorized"): return .unauthorized
        case (426, _), (_, "client_outdated"), (_, "schema_unsupported"): return .clientOutdated(problem?.detail)
        case (429, _), (_, "rate_limited"): return .rateLimited(retryAfter: problem?.retryAfter)
        default:
            if let problem { return .server(problem) }
            return .unexpectedStatus(status)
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
}
