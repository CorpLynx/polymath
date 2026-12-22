import PolymathCore
import PolymathData
import SwiftUI
import UserNotifications

/// Daily goal, reminder and sync status. Changes apply immediately (the server fields above need Save).
struct StudySettingsSection: View {
    @Bindable var profile: LearnerProfile
    let store: Store
    @State private var notificationsDenied = false

    private var reminderOn: Binding<Bool> {
        Binding(get: { profile.reminderMinuteOfDay != nil },
                set: { on in
                    if on {
                        Task { await enableReminder(at: 19 * 60) }
                    } else {
                        profile.reminderMinuteOfDay = nil
                        store.save()
                    }
                })
    }

    private var reminderTime: Binding<Date> {
        Binding(get: {
            let minute = profile.reminderMinuteOfDay ?? 19 * 60
            return Calendar.current.date(bySettingHour: minute / 60, minute: minute % 60, second: 0, of: .now) ?? .now
        }, set: { date in
            let c = Calendar.current.dateComponents([.hour, .minute], from: date)
            profile.reminderMinuteOfDay = (c.hour ?? 19) * 60 + (c.minute ?? 0)
            store.save()
        })
    }

    var body: some View {
        Section {
            Stepper(value: Binding(get: { profile.dailyGoalMinutes },
                                   set: { profile.dailyGoalMinutes = $0; store.save() }), in: 5...120, step: 5) {
                LabeledContent("Daily goal", value: "\(profile.dailyGoalMinutes) min")
            }
            Stepper(value: Binding(get: { profile.sessionCapMinutes },
                                   set: { profile.sessionCapMinutes = $0; store.save() }), in: 10...60, step: 5) {
                LabeledContent("Longest session", value: "\(profile.sessionCapMinutes) min")
            }
            Toggle("Daily reminder", isOn: reminderOn)
            if profile.reminderMinuteOfDay != nil {
                DatePicker("Reminder time", selection: reminderTime, displayedComponents: .hourAndMinute)
            }
        } header: {
            Text("Study")
        } footer: {
            if notificationsDenied {
                Text("Notifications are off for Polymath. Turn them on in the Settings app to get reminders.")
            }
        }
        Section("Data") {
            LabeledContent("iCloud sync", value: syncStatus)
        }
    }

    private var syncStatus: String {
        switch Persistence.syncAvailability(.fromBundle()) {
        case .enabled: String(localized: "On")
        case .noAccount: String(localized: "Off: sign in to iCloud")
        case .notConfigured: String(localized: "Not available yet")
        }
    }

    private func enableReminder(at minute: Int) async {
        let granted = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
        notificationsDenied = !granted
        if granted {
            profile.reminderMinuteOfDay = minute
            store.save()
        }
    }
}
