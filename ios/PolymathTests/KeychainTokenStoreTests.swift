import Foundation
import PolymathCore
import Testing

/// Runs inside the app on the simulator, so it uses the app's real Keychain access.
@Suite(.serialized) struct KeychainTokenStoreTests {
    let store = KeychainTokenStore(service: "polymath.tests.\(UUID().uuidString)")

    @Test func roundTripUpdateAndDelete() throws {
        defer { try? store.delete() }
        #expect(try store.read() == nil)
        try store.write("pm_first")
        #expect(try store.read() == "pm_first")
        try store.write("pm_second")
        #expect(try store.read() == "pm_second")
        try store.delete()
        #expect(try store.read() == nil)
        try store.delete()  // deleting nothing is not an error
    }

    @Test func storesAreSeparatedByService() throws {
        let other = KeychainTokenStore(service: "polymath.tests.\(UUID().uuidString)")
        defer { try? store.delete(); try? other.delete() }
        try store.write("pm_a")
        #expect(try other.read() == nil)
    }
}
