import CryptoKit
import Foundation
import PolymathCore
import SwiftData

/// Course files dropped into the app's Documents/Import folder (over USB with `xcrun devicectl device copy to`, or
/// from the Files app) become active courses. Each file is imported once: its course remembers the file's hash.
public struct PackageImportResult: Equatable, Sendable {
    public var imported: [String] = []  // course titles
    public var skipped: [String] = []  // file names already imported
    public var failed: [String] = []  // file names that aren't course packages (moved to Import/Failed)
}

extension Store {
    public static let importFolderName = "Import"

    /// The app's Documents/Import folder, created if needed.
    public static func importFolder(documents: URL) throws -> URL {
        let folder = documents.appending(path: importFolderName, directoryHint: .isDirectory)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder
    }

    /// Imports every `.json` course package in `folder` as an active course, then deletes the file. A file that
    /// doesn't decode is moved to `folder/Failed`, so it isn't tried again on every launch.
    @discardableResult
    public func importPackages(in folder: URL) -> PackageImportResult {
        var result = PackageImportResult()
        let fm = FileManager.default
        let files = (try? fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []
        for file in files.filter({ $0.pathExtension.lowercased() == "json" }).sorted(by: { $0.path < $1.path }) {
            do {
                let data = try Data(contentsOf: file)
                let key = "import:" + SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
                var existing = FetchDescriptor<Course>(predicate: #Predicate { $0.originKey == key })
                existing.fetchLimit = 1
                if try context.fetch(existing).isEmpty {
                    let package = try CoursePackage.decode(from: data)
                    let course = try LivePackageImporter(status: .active, originKey: key)
                        .importPackage(package, into: context)
                    save()
                    result.imported.append(course.title)
                } else {
                    result.skipped.append(file.lastPathComponent)
                }
                try? fm.removeItem(at: file)
            } catch {
                result.failed.append(file.lastPathComponent)
                let failed = folder.appending(path: "Failed", directoryHint: .isDirectory)
                try? fm.createDirectory(at: failed, withIntermediateDirectories: true)
                try? fm.removeItem(at: failed.appending(path: file.lastPathComponent))
                try? fm.moveItem(at: file, to: failed.appending(path: file.lastPathComponent))
            }
        }
        return result
    }
}
