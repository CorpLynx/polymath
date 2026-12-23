import CloudKit
import CoreData
import Foundation
import Observation
import PolymathData

/// iCloud sync for the screens: whether this iPhone can sync (from CloudKit's account status, which also covers
/// iCloud being turned off for Polymath), and the clean-up after changes arrive from another device.
@MainActor @Observable
final class SyncMonitor {
    enum Status: Equatable {
        /// This build keeps data on the device (in-memory store, or no container configured).
        case notConfigured
        case checking
        case on
        case noAccount
        case restricted
        /// Signed in, but iCloud needs attention (for example a password prompt in the Settings app).
        case temporarilyUnavailable
    }

    private(set) var status: Status

    private let containerID: String?
    private let store: Store
    private var observers: [any NSObjectProtocol] = []
    private var pendingMerge: Task<Void, Never>?

    init(containerID: String?, store: Store) {
        self.containerID = containerID
        self.store = store
        status = containerID == nil ? .notConfigured : .checking
    }

    /// Checks the account and starts listening for account changes and imported changes. Call once.
    func start() {
        guard let containerID, observers.isEmpty else { return }
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: .CKAccountChanged, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.checkAccount() }
        })
        // Posted after each batch CloudKit imports. Batches come in bursts, so merge once they settle.
        observers.append(center.addObserver(forName: .NSPersistentStoreRemoteChange, object: nil,
                                            queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.scheduleMerge() }
        })
        checkAccount(containerID)
    }

    private func checkAccount(_ id: String? = nil) {
        guard let id = id ?? containerID else { return }
        Task {
            let account = try? await CKContainer(identifier: id).accountStatus()
            status = switch account {
            case .available: .on
            case .noAccount: .noAccount
            case .restricted: .restricted
            case .temporarilyUnavailable: .temporarilyUnavailable
            default: .checking
            }
        }
    }

    private func scheduleMerge() {
        pendingMerge?.cancel()
        pendingMerge = Task {
            try? await Task.sleep(for: .seconds(2))
            guard !Task.isCancelled else { return }
            store.mergeSyncDuplicates()
        }
    }
}
