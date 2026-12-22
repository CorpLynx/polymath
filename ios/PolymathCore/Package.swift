// swift-tools-version: 6.2
// App code that isn't UI. PolymathCore is pure logic and networking (Foundation only); PolymathData holds the
// SwiftData models, persistence, the package importer and Store. The Xcode app links both as a local package,
// and `swift test` runs everything on macOS.
import PackageDescription

let package = Package(
    name: "PolymathCore",
    defaultLocalization: "en",
    platforms: [.iOS(.v26), .macOS(.v26)],
    products: [
        .library(name: "PolymathCore", targets: ["PolymathCore"]),
        .library(name: "PolymathData", targets: ["PolymathData"]),
    ],
    targets: [
        .target(name: "PolymathCore", resources: [.process("Resources")]),
        .target(name: "PolymathData", dependencies: ["PolymathCore"], resources: [.process("Resources")]),
        .testTarget(name: "PolymathCoreTests", dependencies: ["PolymathCore"]),
        .testTarget(name: "PolymathDataTests", dependencies: ["PolymathData", "PolymathCore"]),
    ],
    swiftLanguageModes: [.v6]
)
