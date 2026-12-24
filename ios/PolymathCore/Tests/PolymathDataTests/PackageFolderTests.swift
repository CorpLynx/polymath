import Foundation
import PolymathCore
@testable import PolymathData
import SwiftData
import Testing

/// Imports every course package in a folder, as the app does from Documents/Import. Runs only when asked, for
/// checking real build output before copying it to a device:
///   POLYMATH_PACKAGES_DIR=/path/to/packages swift test --filter PackageFolderTests
@MainActor @Suite(.enabled(if: ProcessInfo.processInfo.environment["POLYMATH_PACKAGES_DIR"] != nil))
struct PackageFolderTests {
    @Test func everyPackageInTheFolderImports() throws {
        let source = URL(filePath: ProcessInfo.processInfo.environment["POLYMATH_PACKAGES_DIR"] ?? "")
        let files = try FileManager.default.contentsOfDirectory(at: source, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "json" }
        #expect(!files.isEmpty)
        let (store, container) = try makeStore()
        let inbox = FileManager.default.temporaryDirectory.appending(path: "packages-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: inbox) }
        try FileManager.default.createDirectory(at: inbox, withIntermediateDirectories: true)
        for file in files { try FileManager.default.copyItem(at: file, to: inbox.appending(path: file.lastPathComponent)) }
        let result = store.importPackages(in: inbox)
        #expect(result.failed.isEmpty, "\(result.failed)")
        #expect(result.imported.count == files.count)
        for course in try container.mainContext.fetch(FetchDescriptor<Course>()) {
            #expect(course.orderedModules.first?.allLessonsHaveBodies == true, "\(course.title)")
        }
    }
}

private extension Module {
    var allLessonsHaveBodies: Bool { orderedLessons.allSatisfy { ($0.bodyMarkdown ?? "").isEmpty == false } }
}
