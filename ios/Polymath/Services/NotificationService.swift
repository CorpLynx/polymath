import Foundation
import PolymathCore
import PolymathData
import UserNotifications

/// Replaces the pending study notifications with ReminderPlanner's plan for today and tomorrow. Called when the
/// app becomes active, goes to the background, and after a session, so the reminder's numbers stay current and
/// a finished session cancels today's reminder.
@MainActor
enum NotificationService {
    static let kinds: [PlannedNotification.Kind] = [.dailyReminder, .streakAtRisk]

    static func reschedule(store: Store, now: Date = .now, center: UNUserNotificationCenter = .current()) async {
        let settings = await center.notificationSettings()
        let pending = await center.pendingNotificationRequests()
        let ours = pending.map(\.identifier).filter { id in kinds.contains { id.hasPrefix($0.rawValue) } }
        center.removePendingNotificationRequests(withIdentifiers: ours)
        guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }

        for note in ReminderPlanner.plan(now: now, inputs: store.reminderInputs(now: now)) {
            let content = UNMutableNotificationContent()
            content.title = note.title
            content.body = note.body
            content.sound = .default
            content.userInfo = ["deepLink": "polymath://session/start"]
            let parts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: note.fireDate)
            let request = UNNotificationRequest(identifier: note.identifier, content: content,
                                                trigger: UNCalendarNotificationTrigger(dateMatching: parts, repeats: false))
            try? await center.add(request)
        }
    }
}
