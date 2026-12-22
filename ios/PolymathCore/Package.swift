// swift-tools-version: 6.2
// Non-UI app code (networking, settings, pure logic). The Xcode app target links it as a local package,
// and `swift test` runs it on a Mac without Xcode (see scripts/test.sh).
import PackageDescription

let package = Package(
    name: "PolymathCore",
    defaultLocalization: "en",
    platforms: [.iOS(.v26), .macOS(.v26)],
    products: [.library(name: "PolymathCore", targets: ["PolymathCore"])],
    targets: [
        .target(name: "PolymathCore", resources: [.process("Resources")]),
        .testTarget(name: "PolymathCoreTests", dependencies: ["PolymathCore"]),
    ],
    swiftLanguageModes: [.v6]
)
