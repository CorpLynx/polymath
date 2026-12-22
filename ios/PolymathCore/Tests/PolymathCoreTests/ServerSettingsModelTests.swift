import Foundation
import Testing
@testable import PolymathCore

private struct FakeClient: APIClient {
    var healthError: APIError?
    var providersResult: Result<[ProviderInfo], APIError> = .success([])
    func health() async throws(APIError) { if let healthError { throw healthError } }
    func providers() async throws(APIError) -> [ProviderInfo] { try providersResult.get() }
}

@MainActor
private func model(_ client: FakeClient = FakeClient(), token: String? = nil,
                   url: String? = nil) -> (ServerSettingsModel, UserDefaults, InMemoryTokenStore) {
    let defaults = UserDefaults(suiteName: "test-\(UUID().uuidString)")!
    if let url { defaults.set(url, forKey: ServerSettingsModel.serverURLKey) }
    let store = InMemoryTokenStore(token)
    return (ServerSettingsModel(defaults: defaults, tokenStore: store, makeClient: { _ in client }), defaults, store)
}

@MainActor @Suite struct ServerSettingsModelTests {
    @Test func loadsSavedValues() {
        let (m, _, _) = model(token: "pm_t", url: "https://a.test")
        #expect(m.serverURLText == "https://a.test")
        #expect(m.tokenText == "pm_t")
        #expect(m.savedCredentials?.token == "pm_t")
    }

    @Test func saveNormalizesURLAndStoresTokenInTokenStore() throws {
        let (m, defaults, store) = model()
        m.serverURLText = " Polymath.Example.com/ "
        m.tokenText = " pm_abc \n"
        #expect(m.save())
        #expect(defaults.string(forKey: ServerSettingsModel.serverURLKey) == "https://polymath.example.com")
        #expect(try store.read() == "pm_abc")
        #expect(m.savedCredentials == ServerCredentials(address: try ServerAddress("https://polymath.example.com"),
                                                        token: "pm_abc"))
    }

    @Test func saveRejectsInsecureRemoteURL() throws {
        let (m, defaults, store) = model()
        m.serverURLText = "http://example.com"
        m.tokenText = "pm_abc"
        #expect(!m.save())
        #expect(m.saveError?.contains("https://") == true)
        #expect(defaults.string(forKey: ServerSettingsModel.serverURLKey) == nil)
        #expect(try store.read() == nil)
    }

    @Test func revertDiscardsUnsavedEdits() async {
        let (m, _, _) = model(FakeClient(), token: "pm_saved", url: "https://saved.test")
        m.serverURLText = "https://edited.test"
        m.tokenText = "pm_edited"
        await m.testConnection()
        m.revert()
        #expect(m.serverURLText == "https://saved.test")
        #expect(m.tokenText == "pm_saved")
        #expect(m.connection == .untested)
    }

    @Test func emptyTokenDeletesIt() throws {
        let (m, _, store) = model(token: "pm_old", url: "https://a.test")
        m.tokenText = ""
        #expect(m.save())
        #expect(try store.read() == nil)
        #expect(m.savedCredentials == nil)
    }

    @Test func testConnectionSucceeds() async throws {
        let claude = ProviderInfo(name: "anthropic", displayName: "Claude", isDefault: true, models: [:],
                                  capabilities: .init(vision: true, webSearch: true, jsonSchema: true, tools: true,
                                                      streaming: true, maxContext: 1))
        let (m, _, _) = model(FakeClient(providersResult: .success([claude])))
        m.serverURLText = "https://a.test"
        m.tokenText = "pm_t"
        await m.testConnection()
        #expect(m.connection == .connected(providers: [claude]))
    }

    @Test(arguments: [
        (APIError.unauthorized, "rejected this token"),
        (APIError.clientOutdated(nil), "TestFlight"),
        (APIError.unreachable("The server refused the connection."), "refused"),
        (APIError.decoding("x"), "Polymath server"),
    ])
    func testConnectionFailsClearly(error: APIError, phrase: String) async {
        let (m, _, _) = model(FakeClient(providersResult: .failure(error)))
        m.serverURLText = "https://a.test"
        m.tokenText = "pm_t"
        await m.testConnection()
        guard case .failed(let failure) = m.connection else {
            Issue.record("expected failure, got \(m.connection)")
            return
        }
        #expect(failure.message.contains(phrase))
    }

    @Test func testConnectionStopsAtHealth() async {
        let (m, _, _) = model(FakeClient(healthError: .unreachable("down")))
        m.serverURLText = "https://a.test"
        m.tokenText = "pm_t"
        await m.testConnection()
        #expect(m.connection == .failed(.api(.unreachable("down"))))
    }

    @Test func testConnectionValidatesFieldsFirst() async {
        let (m, _, _) = model()
        await m.testConnection()
        #expect(m.connection == .failed(.invalidAddress(.empty)))
        m.serverURLText = "https://a.test"
        await m.testConnection()
        #expect(m.connection == .failed(.missingToken))
    }

    @Test func pastedConnectLinkSplitsIntoFields() {
        let (m, _, _) = model()
        m.applyPastedConnectLink("  polymath://connect?server=https%3A%2F%2Fa.test&token=pm_abc \n")
        #expect(m.serverURLText == "https://a.test" && m.tokenText == "pm_abc")
        m.applyPastedConnectLink("https://other.test")  // ordinary addresses are left alone
        #expect(m.serverURLText == "https://a.test")
    }

    @Test func appliesConnectLinkFromQRCode() throws {
        let (m, _, _) = model()
        let url = try #require(URL(string: "polymath://connect?server=http%3A%2F%2F192.168.254.39%3A8000&token=pm_x-y_z"))
        #expect(m.apply(connectLink: url))
        #expect(m.serverURLText == "http://192.168.254.39:8000")
        #expect(m.tokenText == "pm_x-y_z")
        #expect(!m.apply(connectLink: try #require(URL(string: "polymath://connect?server=x"))))
        #expect(!m.apply(connectLink: try #require(URL(string: "https://connect?server=x&token=y"))))
    }
}
