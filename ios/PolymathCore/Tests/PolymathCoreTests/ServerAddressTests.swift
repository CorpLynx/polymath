import Testing
@testable import PolymathCore

@Suite struct ServerAddressTests {
    @Test(arguments: [
        ("polymath.example.com", "https://polymath.example.com"),
        ("  HTTPS://Polymath.Example.com/  ", "https://polymath.example.com"),
        ("https://example.com/polymath/", "https://example.com/polymath"),
        ("http://192.168.254.39:8000", "http://192.168.254.39:8000"),
        ("http://localhost:8000", "http://localhost:8000"),
        ("http://dev-vm.local:8000", "http://dev-vm.local:8000"),
        ("http://100.101.102.103:8000", "http://100.101.102.103:8000"),
        ("http://172.20.0.5", "http://172.20.0.5"),
    ])
    func normalizes(input: String, expected: String) throws {
        #expect(try ServerAddress(input).description == expected)
    }

    @Test func rejectsEmpty() {
        #expect(throws: ServerAddress.Problem.empty) { try ServerAddress("   ") }
    }

    @Test(arguments: ["http://example.com", "http://8.8.8.8", "http://172.32.0.1", "http://100.128.0.1",
                      "http://192.168.1.300"])
    func rejectsPlainHTTPOutsideLocalNetwork(input: String) {
        #expect(throws: ServerAddress.Problem.self) { try ServerAddress(input) }
    }

    @Test func rejectsOtherSchemes() {
        #expect(throws: ServerAddress.Problem.unsupportedScheme("ftp")) { try ServerAddress("ftp://example.com") }
    }

    @Test func rejectsQuery() {
        #expect(throws: ServerAddress.Problem.hasQueryOrFragment) { try ServerAddress("https://a.com/?x=1") }
    }

    @Test func endpointKeepsPathPrefix() throws {
        let address = try ServerAddress("https://example.com/polymath")
        #expect(address.endpoint("/v1/providers").absoluteString == "https://example.com/polymath/v1/providers")
        #expect(try ServerAddress("https://example.com").endpoint("/health").absoluteString
                == "https://example.com/health")
    }
}
