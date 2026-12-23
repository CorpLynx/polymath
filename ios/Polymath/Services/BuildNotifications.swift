import BackgroundTasks
import Foundation
import PolymathCore
import UserNotifications

/// "Your course draft is ready", posted when a build finishes while the app is in the background. Until the
/// backend sends APNs pushes, the app finds out by polling (BuildBackground) and on every return to the
/// foreground.
enum BuildNotifications {
    static let identifierPrefix = "build."
    private static let toldKey = "build.toldJobIDs"

    /// The deep link a build notification opens.
    static func deepLink(_ jobID: JobID) -> String { "polymath://build/\(jobID)" }

    /// Records that the learner has been told how this build ended. Returns false if they already were.
    static func markTold(_ jobID: JobID, defaults: UserDefaults) -> Bool {
        var told = defaults.stringArray(forKey: toldKey) ?? []
        guard !told.contains(jobID) else { return false }
        told.append(jobID)
        defaults.set(Array(told.suffix(50)), forKey: toldKey)
        return true
    }

    static func post(jobID: JobID, title: String, status: BuildJobStatus,
                     center: UNUserNotificationCenter = .current()) async {
        let settings = await center.notificationSettings()
        guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }
        let content = UNMutableNotificationContent()
        switch status {
        case .succeeded:
            content.title = String(localized: "Your course draft is ready")
            content.body = String(localized: "\(title) is ready to review.")
        case .failed:
            content.title = String(localized: "Your course build stopped")
            content.body = String(localized: "A step of \(title) failed. Open Polymath to retry from that step.")
        case .needsInput:
            content.title = String(localized: "Your course build is paused")
            content.body = String(localized: "\(title) needs more AI work than the server allows for one build.")
        default:
            return
        }
        content.sound = .default
        content.userInfo = ["deepLink": deepLink(jobID)]
        // Same identifier per build, so a repeat replaces the earlier one instead of stacking.
        let request = UNNotificationRequest(identifier: identifierPrefix + jobID, content: content, trigger: nil)
        try? await center.add(request)
    }

    /// Asked right before the first build, never at launch. UI tests pass `--skip-notification-prompt`, because
    /// CI's simulators don't always show the system alert, and the build waits for its answer.
    static func requestPermissionIfUndetermined(center: UNUserNotificationCenter = .current()) async {
        guard !ProcessInfo.processInfo.arguments.contains("--skip-notification-prompt") else { return }
        guard await center.notificationSettings().authorizationStatus == .notDetermined else { return }
        _ = try? await center.requestAuthorization(options: [.alert, .sound, .badge])
    }
}

/// The BGAppRefreshTask that checks unfinished builds while the app is in the background.
enum BuildBackground {
    /// Also in Info.plist's BGTaskSchedulerPermittedIdentifiers (project.yml).
    static let refreshIdentifier = "com.corplynx.polymath.build-refresh"

    /// Asks iOS to wake the app in about 5 minutes (it decides when). Fails quietly where background refresh is
    /// off or unavailable, as on the simulator; the foreground check still catches finished builds.
    static func scheduleRefresh(after interval: TimeInterval = 5 * 60) {
        let request = BGAppRefreshTaskRequest(identifier: refreshIdentifier)
        request.earliestBeginDate = Date(timeIntervalSinceNow: interval)
        try? BGTaskScheduler.shared.submit(request)
    }
}
