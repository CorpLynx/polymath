import PolymathCore
import PolymathData
import SwiftUI
import UserNotifications

enum OnboardingChoice: Equatable {
    case buildCourse
    case exploreSample(UUID)
}

/// First launch: what the app does, connecting the server, a daily goal and reminder, then build or explore.
struct OnboardingView: View {
    let onFinish: (OnboardingChoice) -> Void
    @Environment(Store.self) private var store
    @Environment(ServerSettingsModel.self) private var server
    @Environment(SyncMonitor.self) private var sync: SyncMonitor?
    @Environment(DeepLinkInbox.self) private var deepLinks: DeepLinkInbox?
    @State private var step: Step = .welcome
    @State private var welcomePage = 0
    @State private var dailyGoal = 20
    @State private var wantsReminder = true
    @State private var reminderTime = Calendar.current.date(bySettingHour: 19, minute: 0, second: 0, of: .now) ?? .now
    @State private var notificationsDenied = false

    enum Step: Int, CaseIterable { case welcome, server, goal, start }

    var body: some View {
        NavigationStack {
            Group {
                switch step {
                case .welcome: welcome
                case .server: ConnectServerStep(model: server) { advance() }
                case .goal: goal
                case .start: start
                }
            }
            .padding()
            // A polymath://connect link (the admin CLI's QR code) filled in the server: show it.
            .onChange(of: deepLinks?.connectLinks ?? 0, initial: true) { _, count in
                if count > 0, step != .server { withAnimation { step = .server } }
            }
            .toolbar {
                if step == .welcome {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button("Skip") { advance() }.accessibilityIdentifier("onboarding.skip")
                    }
                }
            }
        }
        .interactiveDismissDisabled()
    }

    private func advance() {
        withAnimation { step = Step(rawValue: step.rawValue + 1) ?? .start }
    }

    // MARK: Welcome

    private struct Page: Identifiable {
        let id: Int, symbol: String, title: LocalizedStringKey, text: LocalizedStringKey
    }

    private let pages = [
        Page(id: 0, symbol: "sparkles", title: "Build a course for anything",
             text: "Tell Polymath what you want to learn. It plans a course around free, credible sources and marks what the AI wrote."),
        Page(id: 1, symbol: "sun.max", title: "Study a little every day",
             text: "Open the app, tap Start, and finish a 10 to 25 minute session of lessons and reviews."),
        Page(id: 2, symbol: "rectangle.stack", title: "Remember it for good",
             text: "Spaced reviews bring back each card just before you'd forget it, and short quizzes check what you've mastered."),
    ]

    private var welcome: some View {
        VStack(spacing: Spacing.xl) {
            TabView(selection: $welcomePage) {
                ForEach(pages) { page in
                    VStack(spacing: Spacing.l) {
                        Image(systemName: page.symbol).font(.system(size: 64)).foregroundStyle(.tint).accessibilityHidden(true)
                        Text(page.title).font(.title.bold()).multilineTextAlignment(.center)
                        Text(page.text).font(.body).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    }
                    .padding()
                    .tag(page.id)
                }
            }
            .tabViewStyle(.page(indexDisplayMode: .never))
            PageDots(count: pages.count, current: welcomePage)
            Button {
                if welcomePage < pages.count - 1 { withAnimation { welcomePage += 1 } } else { advance() }
            } label: {
                Text(welcomePage < pages.count - 1 ? "Next" : "Get started").frame(maxWidth: .infinity)
            }
            .buttonStyle(.glassProminent)
            .controlSize(.large)
            .accessibilityIdentifier("onboarding.next")
        }
    }

    // MARK: Goal

    private var goal: some View {
        Form {
            Section {
                Stepper(value: $dailyGoal, in: 5...120, step: 5) {
                    LabeledContent("Daily goal", value: "\(dailyGoal) min")
                }
                .accessibilityIdentifier("onboarding.goal")
            } header: {
                Text("How much time a day?")
            } footer: {
                Text("Most people do well with 15 to 25 minutes. You can change this any time in Settings.")
            }
            Section {
                Toggle("Daily reminder", isOn: $wantsReminder).accessibilityIdentifier("onboarding.reminder")
                if wantsReminder {
                    DatePicker("Time", selection: $reminderTime, displayedComponents: .hourAndMinute)
                }
            } footer: {
                if notificationsDenied {
                    Text("Notifications are off for Polymath. Turn them on in the Settings app to get reminders.")
                } else {
                    Text("At most one reminder a day, only when you haven't studied yet.")
                }
            }
            Section {
                Button {
                    Task { await saveGoal() }
                } label: {
                    Text("Continue").frame(maxWidth: .infinity)
                }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .listRowBackground(Color.clear)
                .accessibilityIdentifier("onboarding.goalContinue")
            }
        }
        .navigationTitle("Your daily goal")
    }

    private func saveGoal() async {
        var minute: Int?
        if wantsReminder {
            // Permission is asked here, right after a time is chosen, never at launch.
            let granted = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
            if granted {
                let c = Calendar.current.dateComponents([.hour, .minute], from: reminderTime)
                minute = (c.hour ?? 19) * 60 + (c.minute ?? 0)
            } else {
                notificationsDenied = true
            }
        }
        store.completeOnboarding(dailyGoalMinutes: dailyGoal, reminderMinuteOfDay: minute)
        advance()
    }

    // MARK: Start

    private var start: some View {
        VStack(alignment: .leading, spacing: Spacing.xl) {
            Text("Where do you want to start?").font(.title.bold())
            Button {
                onFinish(.buildCourse)
            } label: {
                OptionCard(symbol: "sparkles", title: "Build my first course",
                           text: "Answer a few questions and Polymath drafts a course for you to review.")
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("onboarding.build")
            if let sample = try? store.importSampleCourseIfNeeded(from: nil) {
                Button {
                    onFinish(.exploreSample(sample.id))
                } label: {
                    OptionCard(symbol: "flask", title: "Explore the sample course",
                               text: "Intro Chemistry: atoms, bonds and reactions, with lessons, cards and quizzes ready to go.")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("onboarding.sample")
            }
            if let note = syncNote {
                Label(note, systemImage: "icloud.slash").font(.footnote).foregroundStyle(.secondary)
            }
            Spacer()
        }
    }

    private var syncNote: String? {
        switch sync?.status ?? .notConfigured {
        case .on, .checking: nil
        case .noAccount, .restricted, .temporarilyUnavailable:
            String(localized: "iCloud is off, so your courses and progress stay on this iPhone until you turn it on.")
        case .notConfigured: String(localized: "Your courses and progress stay on this iPhone.")
        }
    }
}

/// Page indicator in the app's tint, so the current page stands out in light and dark mode.
private struct PageDots: View {
    let count: Int
    let current: Int

    var body: some View {
        HStack(spacing: Spacing.s) {
            ForEach(0..<count, id: \.self) { index in
                Circle()
                    .fill(index == current ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary.opacity(0.4)))
                    .frame(width: 8, height: 8)
            }
        }
        .accessibilityElement()
        .accessibilityLabel(Text("Page \(current + 1) of \(count)"))
    }
}

private struct OptionCard: View {
    let symbol: String
    let title: LocalizedStringKey
    let text: LocalizedStringKey

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.l) {
            Image(systemName: symbol).font(.title2).foregroundStyle(.tint).frame(width: 32).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text(title).font(.headline)
                Text(text).font(.subheadline).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding(Spacing.l)
        .glassSurface(cornerRadius: Radius.card, interactive: true)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

/// Server URL and token, with Test connection before continuing. "Set up later" keeps the sample course usable.
private struct ConnectServerStep: View {
    @Bindable var model: ServerSettingsModel
    let onContinue: () -> Void

    var body: some View {
        Form {
            Section {
                TextField("Server address", text: $model.serverURLText, prompt: Text(verbatim: "https://polymath.example.com"))
                    .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .accessibilityIdentifier("onboarding.serverURL")
                TokenField(token: $model.tokenText, identifier: "onboarding.token")
            } header: {
                Text("Connect your server")
            } footer: {
                Text("On the server, run `python -m app.admin create-token --name iphone --qr` and paste the address and token, or paste the polymath://connect link it prints into the address field.")
            }
            Section {
                Button {
                    Task { await model.testConnection() }
                } label: {
                    HStack {
                        Text("Test connection")
                        Spacer()
                        if model.connection == .testing { ProgressView() }
                    }
                }
                .disabled(model.connection == .testing)
                .accessibilityIdentifier("onboarding.test")
                switch model.connection {
                case .connected:
                    Label("Connected", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                        .accessibilityIdentifier("onboarding.status")
                case .failed(let failure):
                    Label(failure.message, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red)
                        .accessibilityIdentifier("onboarding.status")
                default:
                    EmptyView()
                }
            }
            Section {
                Button {
                    if model.save() { onContinue() }
                } label: {
                    Text("Continue").frame(maxWidth: .infinity)
                }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .disabled(!isConnected)
                .listRowBackground(Color.clear)
                .accessibilityIdentifier("onboarding.serverContinue")
                Button("Set up later", action: onContinue)
                    .frame(maxWidth: .infinity)
                    .listRowBackground(Color.clear)
                    .accessibilityIdentifier("onboarding.serverLater")
            } footer: {
                Text("Without a server you can still study the sample course. Building courses needs one.")
            }
        }
        .navigationTitle("Connect")
        .onChange(of: model.serverURLText) { _, text in model.applyPastedConnectLink(text) }
    }

    private var isConnected: Bool {
        if case .connected = model.connection { true } else { false }
    }
}

#Preview("Onboarding") {
    OnboardingView { _ in }
        .previewEnvironment(store: PreviewData.makeStore(progressed: false))
}
