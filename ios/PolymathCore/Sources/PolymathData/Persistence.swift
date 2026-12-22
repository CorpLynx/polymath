import Foundation
import PolymathCore
import SwiftData

/// Where the store lives and whether it syncs.
public struct PersistenceConfiguration: Sendable {
    /// App Group shared with the widget extension. When the app lacks the entitlement (no signing team yet),
    /// the store falls back to the app's own Application Support folder.
    public var appGroupID: String?
    /// CloudKit container, for example "iCloud.com.corplynx.polymath"; nil keeps the store on this device.
    public var cloudKitContainerID: String?
    public var inMemory: Bool
    /// Overrides the file location (tests).
    public var storeURL: URL?

    public init(appGroupID: String? = nil, cloudKitContainerID: String? = nil, inMemory: Bool = false,
                storeURL: URL? = nil) {
        self.appGroupID = appGroupID
        self.cloudKitContainerID = cloudKitContainerID
        self.inMemory = inMemory
        self.storeURL = storeURL
    }

    public static let inMemory = PersistenceConfiguration(inMemory: true)

    /// Reads `PolymathAppGroup` and `PolymathCloudKitContainer` from the app's Info.plist (empty = off).
    public static func fromBundle(_ bundle: Bundle = .main) -> PersistenceConfiguration {
        func value(_ key: String) -> String? {
            (bundle.object(forInfoDictionaryKey: key) as? String).flatMap { $0.isEmpty ? nil : $0 }
        }
        return PersistenceConfiguration(appGroupID: value("PolymathAppGroup"),
                                        cloudKitContainerID: value("PolymathCloudKitContainer"))
    }
}

public enum SyncAvailability: Equatable, Sendable {
    /// CloudKit isn't configured in this build (no paid developer team yet).
    case notConfigured
    /// Configured, but no iCloud account is signed in on this device.
    case noAccount
    case enabled
}

public enum Persistence {
    public static let storeFileName = "Polymath.store"

    public static func makeContainer(_ config: PersistenceConfiguration) throws -> ModelContainer {
        let schema = Schema(versionedSchema: SchemaV1.self)
        let configuration: ModelConfiguration
        if config.inMemory {
            configuration = ModelConfiguration(schema: schema, isStoredInMemoryOnly: true, cloudKitDatabase: .none)
        } else {
            configuration = ModelConfiguration(
                schema: schema,
                url: try storeURL(config),
                cloudKitDatabase: config.cloudKitContainerID.map { .private($0) } ?? .none
            )
        }
        return try ModelContainer(for: schema, migrationPlan: PolymathMigrationPlan.self,
                                  configurations: [configuration])
    }

    /// The App Group container when the app can write there, else Application Support.
    public static func storeURL(_ config: PersistenceConfiguration) throws -> URL {
        if let url = config.storeURL { return url }
        let fm = FileManager.default
        if let group = config.appGroupID, let shared = fm.containerURL(forSecurityApplicationGroupIdentifier: group) {
            // Without the entitlement, iOS returns nil and macOS returns a folder it won't let us write to.
            let directory = shared.appending(path: "Library/Application Support", directoryHint: .isDirectory)
            if (try? fm.createDirectory(at: directory, withIntermediateDirectories: true)) != nil {
                return directory.appending(path: storeFileName)
            }
        }
        let directory = try fm.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil,
                                   create: true)
        try fm.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory.appending(path: storeFileName)
    }

    /// Removes the store files (UI tests start from a clean first launch with --reset-data).
    public static func deleteStore(_ config: PersistenceConfiguration) throws {
        guard !config.inMemory else { return }
        let path = try storeURL(config).path(percentEncoded: false)
        for suffix in ["", "-shm", "-wal"] {
            try? FileManager.default.removeItem(atPath: path + suffix)
        }
    }

    public static func syncAvailability(_ config: PersistenceConfiguration) -> SyncAvailability {
        guard config.cloudKitContainerID != nil else { return .notConfigured }
        return FileManager.default.ubiquityIdentityToken == nil ? .noAccount : .enabled
    }
}
