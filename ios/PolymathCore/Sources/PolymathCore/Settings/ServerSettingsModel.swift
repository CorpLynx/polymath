import Foundation
import Observation

/// State behind Settings → Server: the URL (UserDefaults), the token (Keychain) and Test connection.
@MainActor @Observable
public final class ServerSettingsModel {
    public enum ConnectionState: Equatable, Sendable {
        case untested
        case testing
        case connected(providers: [ProviderInfo])
        case failed(ConnectionFailure)
    }

    nonisolated public static let serverURLKey = "server.url"

    public var serverURLText: String
    public var tokenText: String
    public private(set) var connection: ConnectionState = .untested
    public private(set) var saveError: String?

    private let defaults: UserDefaults
    private let tokenStore: any TokenStore
    private let makeClient: @Sendable (ServerCredentials) -> any APIClient

    public init(
        defaults: UserDefaults = .standard,
        tokenStore: any TokenStore = KeychainTokenStore(),
        makeClient: @escaping @Sendable (ServerCredentials) -> any APIClient = { creds in
            LiveAPIClient(credentials: { creds })
        }
    ) {
        self.defaults = defaults
        self.tokenStore = tokenStore
        self.makeClient = makeClient
        serverURLText = defaults.string(forKey: Self.serverURLKey) ?? ""
        tokenText = (try? tokenStore.read()) ?? ""
    }

    /// The saved credentials, or nil until both a valid URL and a token are saved.
    public var savedCredentials: ServerCredentials? {
        guard let text = defaults.string(forKey: Self.serverURLKey),
              let address = try? ServerAddress(text),
              let token = try? tokenStore.read(), !token.isEmpty
        else { return nil }
        return ServerCredentials(address: address, token: token)
    }

    /// Validation message for the URL field as typed, or nil when it's valid (or still empty).
    public var addressProblem: String? {
        guard !serverURLText.trimmingCharacters(in: .whitespaces).isEmpty else { return nil }
        do {
            _ = try ServerAddress(serverURLText)
            return nil
        } catch {
            return ConnectionFailure.invalidAddress(error).message
        }
    }

    /// Persists the normalized URL and the token. Returns false (and sets `saveError`) when invalid.
    @discardableResult
    public func save() -> Bool {
        saveError = nil
        let token = tokenText.trimmingCharacters(in: .whitespacesAndNewlines)
        do {
            let address = try ServerAddress(serverURLText)
            defaults.set(address.description, forKey: Self.serverURLKey)
            serverURLText = address.description
            if token.isEmpty { try tokenStore.delete() } else { try tokenStore.write(token) }
            tokenText = token
            connection = .untested
            return true
        } catch let problem as ServerAddress.Problem {
            saveError = ConnectionFailure.invalidAddress(problem).message
        } catch {
            saveError = String(localized: "The token couldn't be saved to the Keychain.", bundle: .module)
        }
        return false
    }

    /// Throws away unsaved edits: the fields go back to what's stored.
    public func revert() {
        serverURLText = defaults.string(forKey: Self.serverURLKey) ?? ""
        tokenText = (try? tokenStore.read()) ?? ""
        connection = .untested
        saveError = nil
    }

    public func clearSaveError() {
        saveError = nil
    }

    /// Tests what's in the fields (without saving): health first, then an authenticated call.
    public func testConnection() async {
        let address: ServerAddress
        do {
            address = try ServerAddress(serverURLText)
        } catch {
            connection = .failed(.invalidAddress(error))
            return
        }
        let token = tokenText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !token.isEmpty else {
            connection = .failed(.missingToken)
            return
        }
        connection = .testing
        let client = makeClient(ServerCredentials(address: address, token: token))
        do {
            try await client.health()
            connection = .connected(providers: try await client.providers())
        } catch {
            connection = .failed(.api(error))
        }
    }

    /// When a whole `polymath://connect` link is pasted into the address field, splits it into URL and token.
    public func applyPastedConnectLink(_ text: String) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.hasPrefix("polymath://"), let url = URL(string: trimmed) else { return }
        apply(connectLink: url)
    }

    /// Fills the fields from a `polymath://connect?server=…&token=…` link (the admin CLI's QR code).
    @discardableResult
    public func apply(connectLink url: URL) -> Bool {
        guard let link = ConnectLink(url) else { return false }
        serverURLText = link.server
        tokenText = link.token
        connection = .untested
        return true
    }
}

public enum ConnectionFailure: Equatable, Sendable {
    case invalidAddress(ServerAddress.Problem)
    case missingToken
    case api(APIError)

    /// Plain-language reason for the Settings screen. Never includes raw server or provider text.
    public var message: String {
        switch self {
        case .invalidAddress(.empty): String(localized: "Enter the server address.", bundle: .module)
        case .invalidAddress(.malformed): String(localized: "That doesn't look like a web address.", bundle: .module)
        case .invalidAddress(.unsupportedScheme): String(localized: "The address must start with https://.", bundle: .module)
        case .invalidAddress(.insecureRemoteHost):
            String(localized: "Use https:// for servers outside your local network.", bundle: .module)
        case .invalidAddress(.hasQueryOrFragment):
            String(localized: "Remove anything after ? or # from the address.", bundle: .module)
        case .missingToken: String(localized: "Paste the access token from create-token.", bundle: .module)
        case .api(.notConfigured): String(localized: "Enter the server address and token.", bundle: .module)
        case .api(.unreachable(let reason)): reason
        case .api(.unauthorized):
            String(localized: "The server rejected this token. It may be mistyped or revoked.", bundle: .module)
        case .api(.clientOutdated):
            String(localized: "This server needs a newer version of Polymath. Update from TestFlight.", bundle: .module)
        case .api(.rateLimited): String(localized: "Too many attempts. Wait a moment and try again.", bundle: .module)
        case .api(.invalidBrief): String(localized: "Some answers in the brief need fixing.", bundle: .module)
        case .api(.topicDeclined(let problem)):
            problem.detail ?? String(localized: "This course can't be built.", bundle: .module)
        case .api(.capabilityMissing):
            String(localized: "The AI provider can't do this. Choose another provider in Settings.", bundle: .module)
        case .api(.budgetExceeded):
            String(localized: "This build would use more AI work than the server allows for one course.", bundle: .module)
        case .api(.jobNotFound):
            String(localized: "This build is no longer on the server. Builds are kept for 30 days.", bundle: .module)
        case .api(.providerUnavailable):
            String(localized: "The AI provider isn't answering right now. Try again in a few minutes.", bundle: .module)
        case .api(.stageFailed): String(localized: "A build step failed.", bundle: .module)
        case .api(.server(let problem)): problem.title
        case .api(.unexpectedStatus(let code)):
            String(localized: "The server answered with an unexpected status (\(code)). Is this a Polymath server?", bundle: .module)
        case .api(.decoding):
            String(localized: "The server's answer wasn't understood. Is this a Polymath server?", bundle: .module)
        }
    }
}

/// `polymath://connect?server=<url>&token=<token>`
public struct ConnectLink: Equatable, Sendable {
    public let server: String
    public let token: String

    public init?(_ url: URL) {
        guard url.scheme == "polymath", url.host() == "connect",
              let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems,
              let server = items.first(where: { $0.name == "server" })?.value, !server.isEmpty,
              let token = items.first(where: { $0.name == "token" })?.value, !token.isEmpty
        else { return nil }
        self.server = server
        self.token = token
    }
}
