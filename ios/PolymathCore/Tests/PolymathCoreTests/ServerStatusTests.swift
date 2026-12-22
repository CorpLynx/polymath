import Foundation
import Testing
@testable import PolymathCore

@MainActor @Suite struct ServerStatusTests {
    final class Flag: @unchecked Sendable {
        private let lock = NSLock()
        private var value: Bool
        init(_ value: Bool) { self.value = value }
        var isOn: Bool {
            get { lock.withLock { value } }
            set { lock.withLock { value = newValue } }
        }
    }

    struct Client: APIClient {
        var fail: Flag
        func health() async throws(APIError) { if fail.isOn { throw .unreachable("down") } }
        func providers() async throws(APIError) -> [ProviderInfo] { [] }
    }

    let creds = ServerCredentials(address: try! ServerAddress("https://a.test"), token: "pm_t")

    @Test func notConfiguredShowsNoBanner() async {
        let status = ServerStatus(credentials: { nil }, makeClient: { _ in Client(fail: Flag(true)) })
        await status.check()
        #expect(status.state == .notConfigured && status.bannerMessage == nil)
    }

    @Test func unreachableShowsBannerAndRecovers() async {
        let fail = Flag(true)
        let creds = self.creds
        let status = ServerStatus(credentials: { creds }, makeClient: { _ in Client(fail: fail) })
        await status.check()
        #expect(status.state == .unreachable("down"))
        #expect(status.bannerMessage?.contains("Studying still works") == true)
        fail.isOn = false
        await status.check()
        #expect(status.state == .reachable && status.bannerMessage == nil)
    }
}
