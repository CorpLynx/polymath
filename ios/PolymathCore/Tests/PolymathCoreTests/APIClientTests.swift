import Foundation
import Testing
@testable import PolymathCore

private let providersJSON = Data("""
[{"name":"anthropic","displayName":"Claude","isDefault":true,
  "models":{"planner":"claude-sonnet-5-5","writer":"claude-sonnet-5-5","fast":"claude-haiku-5-5",
            "vision":"claude-sonnet-5-5"},
  "capabilities":{"vision":true,"webSearch":true,"jsonSchema":true,"tools":true,"streaming":true,
                  "maxContext":200000}}]
""".utf8)

private func problem(_ type: String, _ status: Int, detail: String? = nil) -> Data {
    var body: [String: Any] = ["type": type, "title": "t", "status": status]
    if let detail { body["detail"] = detail }
    return try! JSONSerialization.data(withJSONObject: body)
}

private func client(_ handler: @escaping StubURLProtocol.Handler) throws -> LiveAPIClient {
    let creds = ServerCredentials(address: try ServerAddress("https://api.test"), token: "pm_secret")
    return LiveAPIClient(credentials: { creds }, session: StubURLProtocol.session(handler), clientVersion: "1.2.3")
}

@Suite struct APIClientTests {
    @Test func sendsAuthAndVersionHeadersAndDecodesProviders() async throws {
        let api = try client { request in
            #expect(request.url?.absoluteString == "https://api.test/v1/providers")
            #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer pm_secret")
            #expect(request.value(forHTTPHeaderField: "X-Client-Version") == "1.2.3")
            #expect(request.value(forHTTPHeaderField: "X-Client-Schema") == "1")
            return (200, providersJSON)
        }
        let providers = try await api.providers()
        #expect(providers.count == 1)
        #expect(providers[0].displayName == "Claude")
        #expect(providers[0].model(for: .fast) == "claude-haiku-5-5")
        #expect(providers[0].capabilities.webSearch)
    }

    @Test func healthIsUnauthenticated() async throws {
        let api = try client { request in
            #expect(request.url?.path() == "/health")
            #expect(request.value(forHTTPHeaderField: "Authorization") == nil)
            return (200, Data(#"{"ok":true}"#.utf8))
        }
        try await api.health()
    }

    @Test(arguments: [
        (401, "unauthorized", APIError.unauthorized),
        (426, "client_outdated", APIError.clientOutdated("update")),
        (406, "schema_unsupported", APIError.clientOutdated("update")),
        (429, "rate_limited", APIError.rateLimited(retryAfter: nil)),
    ])
    func mapsProblemTypes(status: Int, type: String, expected: APIError) async throws {
        let api = try client { _ in (status, problem(type, status, detail: "update")) }
        await #expect(throws: expected) { try await api.providers() }
    }

    @Test func keepsOtherProblemsWhole() async throws {
        // Slugs the app has no special handling for (provider_unavailable and the other builder slugs do: see
        // BuilderAPITests).
        let api = try client { _ in (500, problem("internal_error", 500)) }
        do {
            _ = try await api.providers()
            Issue.record("expected an error")
        } catch {
            guard case .server(let p) = error else { Issue.record("got \(error)"); return }
            #expect(p.type == "internal_error" && p.status == 500)
        }
    }

    @Test func nonPolymathServer() async throws {
        let html = try client { _ in (200, Data("<html>".utf8)) }
        await #expect { try await html.providers() } throws: { error in
            if case APIError.decoding = error { true } else { false }
        }
        let teapot = try client { _ in (418, Data()) }
        await #expect(throws: APIError.unexpectedStatus(418)) { try await teapot.providers() }
    }

    @Test func transportFailureIsUnreachable() async throws {
        let api = try client { _ in throw URLError(.cannotConnectToHost) }
        await #expect { try await api.health() } throws: { error in
            if case APIError.unreachable = error { true } else { false }
        }
    }

    @Test func noCredentialsIsNotConfigured() async {
        let api = LiveAPIClient(credentials: { nil })
        await #expect(throws: APIError.notConfigured) { try await api.health() }
    }
}
