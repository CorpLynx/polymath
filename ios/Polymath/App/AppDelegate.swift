import Observation
import UIKit
import UserNotifications

/// Deep links that arrive outside `onOpenURL`, such as a tapped notification. RootTabView handles them like any
/// other polymath:// link.
@MainActor @Observable
final class DeepLinkInbox {
    var pending: URL?
    /// Bumped when a polymath://connect link fills in the server settings during onboarding, so onboarding can
    /// go to its Connect step.
    var connectLinks = 0
}

/// Routes taps on local notifications (study reminders, build finished) to the deep link they carry.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    let deepLinks = DeepLinkInbox()

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    /// Main-actor isolated, so the system's completion handler runs on the main thread when this returns (UIKit
    /// asserts it does).
    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        let link = response.notification.request.content.userInfo["deepLink"] as? String
        guard let url = link.flatMap(URL.init(string:)) else { return }
        deepLinks.pending = url
    }
}
