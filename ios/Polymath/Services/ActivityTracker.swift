import Foundation
import Observation
import PolymathCore
import PolymathData

/// Counts active study time: only while the app is in front and the learner interacted in the last two minutes.
/// Screens call `interaction(course:)` on taps, scrolls and ratings; time is written to today's StudyDay.
@MainActor @Observable
final class ActivityTracker {
    // No view reads these, and interaction(course:) runs on every scroll report, so changing them notifies nobody.
    @ObservationIgnored private var clock = ActiveTimeClock()
    @ObservationIgnored private var courseID: UUID?
    @ObservationIgnored private var unsaved: TimeInterval = 0
    @ObservationIgnored private weak var store: Store?
    @ObservationIgnored private var flushTask: Task<Void, Never>?

    /// Active seconds in the current session player run, for its summary.
    @ObservationIgnored private(set) var sessionSeconds: TimeInterval = 0
    @ObservationIgnored private var sessionRunning = false

    func attach(_ store: Store) {
        self.store = store
        flushTask?.cancel()
        flushTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(30))
                self?.flush(now: .now)
            }
        }
    }

    func interaction(course: UUID?, at now: Date = .now) {
        if course != courseID {
            add(clock.accrue(to: now))
            flushUnsaved(now: now)
            courseID = course
        }
        add(clock.interaction(at: now))
    }

    func didEnterBackground(at now: Date = .now) {
        add(clock.pause(at: now))
        flushUnsaved(now: now)
    }

    func startSession() {
        sessionSeconds = 0
        sessionRunning = true
    }

    func endSession(at now: Date = .now) -> TimeInterval {
        add(clock.accrue(to: now))
        flushUnsaved(now: now)
        sessionRunning = false
        return sessionSeconds
    }

    private func add(_ seconds: TimeInterval) {
        guard seconds > 0 else { return }
        unsaved += seconds
        if sessionRunning { sessionSeconds += seconds }
    }

    private func flush(now: Date) {
        add(clock.accrue(to: now))
        flushUnsaved(now: now)
    }

    private func flushUnsaved(now: Date) {
        guard unsaved > 0, let store else { return }
        store.addStudyTime(seconds: unsaved, courseID: courseID, at: now)
        unsaved = 0
    }
}
