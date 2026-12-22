import Foundation
import Observation

/// Whether the configured backend answers, for the app-wide "server unreachable" banner. Offline features keep
/// working underneath it; with no server configured there's nothing to report.
@MainActor @Observable
public final class ServerStatus {
    public enum State: Equatable, Sendable {
        case unknown, notConfigured, reachable
        case unreachable(String)
    }

    public private(set) var state: State = .unknown
    public private(set) var lastChecked: Date?

    private let credentials: @MainActor () -> ServerCredentials?
    private let makeClient: @Sendable (ServerCredentials) -> any APIClient

    public init(credentials: @escaping @MainActor () -> ServerCredentials?,
                makeClient: @escaping @Sendable (ServerCredentials) -> any APIClient) {
        self.credentials = credentials
        self.makeClient = makeClient
    }

    public var bannerMessage: String? {
        guard case .unreachable = state else { return nil }
        return String(localized: "Can't reach your server. Studying still works; building and the tutor wait for it.",
                      bundle: .module)
    }

    public func check(at date: Date = .now) async {
        guard let creds = credentials() else {
            state = .notConfigured
            return
        }
        do {
            try await makeClient(creds).health()
            state = .reachable
        } catch {
            state = .unreachable(ConnectionFailure.api(error).message)
        }
        lastChecked = date
    }
}
