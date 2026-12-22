import Foundation

public struct InvalidTransition: Error, Equatable, Sendable, CustomStringConvertible {
    public let from: String
    public let to: String
    public var description: String { "can't go from \(from) to \(to)" }
}

/// A finite set of states with one allowed-moves table. `transition(to:)` is the only way to change state.
public protocol StateMachine: RawRepresentable, CaseIterable, Hashable, Sendable where RawValue == String {
    static var transitions: [Self: Set<Self>] { get }
}

extension StateMachine {
    public func canTransition(to next: Self) -> Bool { Self.transitions[self]?.contains(next) ?? false }

    public func transition(to next: Self) throws(InvalidTransition) -> Self {
        guard canTransition(to: next) else { throw InvalidTransition(from: rawValue, to: next.rawValue) }
        return next
    }
}

/// Mirrors backend/app/statemachines.py.
public enum BuildJobStatus: String, Codable, StateMachine {
    case queued, running, succeeded, failed, cancelled
    case needsInput = "needs_input"

    public static let transitions: [Self: Set<Self>] = [
        .queued: [.running, .cancelled],
        .running: [.succeeded, .needsInput, .failed, .cancelled],  // needsInput: over budget
        .needsInput: [.running, .cancelled],  // scope narrowed
        .failed: [.running, .cancelled],  // retry from the last finished stage
        .succeeded: [],
        .cancelled: [],
    ]
}

public enum ModuleState: String, Codable, StateMachine {
    case locked, available, inProgress, mastered

    public static let transitions: [Self: Set<Self>] = [
        .locked: [.available],  // previous gate passed
        .available: [.inProgress],  // first lesson opened
        .inProgress: [.mastered],  // gate passed (a failed gate stays inProgress: remediation, then retake)
        .mastered: [],
    ]

    /// Module 1 starts available; the rest wait for the gate before them.
    public static func initial(order: Int) -> ModuleState { order == 1 ? .available : .locked }

    public var isOpen: Bool { self != .locked }
}

public enum CourseStatus: String, Codable, Sendable, CaseIterable {
    case draft, active, paused, completed, archived
}

/// Course status plus what it was before archiving, because unarchiving returns to that status.
public struct CourseLifecycle: Hashable, Sendable {
    public private(set) var status: CourseStatus
    public private(set) var statusBeforeArchive: CourseStatus?

    public init(status: CourseStatus = .draft, statusBeforeArchive: CourseStatus? = nil) {
        self.status = status
        self.statusBeforeArchive = status == .archived ? statusBeforeArchive : nil
    }

    public func canTransition(to next: CourseStatus) -> Bool {
        switch (status, next) {
        case (.draft, .active): true  // Accept
        case (.active, .paused), (.paused, .active): true
        case (.active, .completed): true  // capstone gate passed
        case (.active, .archived), (.paused, .archived), (.completed, .archived): true
        case (.archived, let previous): previous == statusBeforeArchive
        default: false
        }
    }

    public func transition(to next: CourseStatus) throws(InvalidTransition) -> CourseLifecycle {
        guard canTransition(to: next) else { throw InvalidTransition(from: status.rawValue, to: next.rawValue) }
        return next == .archived
            ? CourseLifecycle(status: .archived, statusBeforeArchive: status)
            : CourseLifecycle(status: next)
    }

    /// Archived courses return to the status they had when they were archived.
    public func unarchived() throws(InvalidTransition) -> CourseLifecycle {
        guard status == .archived, let previous = statusBeforeArchive else {
            throw InvalidTransition(from: status.rawValue, to: "unarchived")
        }
        return try transition(to: previous)
    }
}
