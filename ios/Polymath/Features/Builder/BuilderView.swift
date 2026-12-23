import PolymathCore
import PolymathData
import SwiftData
import SwiftUI

/// The Build tab: the intake chat, the optional placement check and the brief card. Starting a build pushes its
/// progress screen; the conversation then starts over for the next course.
struct BuilderView: View {
    @Binding var showSettings: Bool
    @Environment(\.appEnvironment) private var environment
    @Environment(ServerSettingsModel.self) private var settings
    @Environment(ServerStatus.self) private var serverStatus
    @Environment(Store.self) private var store
    @State private var model: IntakeModel?
    @State private var confirmStartOver = false

    var body: some View {
        Group {
            if serverStatus.state == .notConfigured {
                ConnectServerPrompt(showSettings: $showSettings)
            } else if let model {
                switch model.step {
                case .chat:
                    IntakeChatView(model: model) { showSettings = true }
                case .placement(let quiz):
                    PlacementQuizView(quiz: quiz) { model.finishPlacement($0) }
                case .brief:
                    BriefFormView(model: model)
                }
            }
        }
        .navigationTitle("Build")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if let model, model.hasStarted {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Start over", systemImage: "arrow.counterclockwise") { confirmStartOver = true }
                        .accessibilityIdentifier("build.startOver")
                }
            }
        }
        .confirmationDialog("Start over?", isPresented: $confirmStartOver, titleVisibility: .visible) {
            Button("Start over", role: .destructive) {
                model?.reset()
                model?.start()
            }
        } message: {
            Text("This clears the conversation and the brief.")
        }
        .routeDestinations(tab: .build)
        .onAppear {
            if model == nil {
                let env = environment, settings = settings, store = store
                model = IntakeModel(makeClient: { settings.savedCredentials.map(env.makeAPIClient) },
                                    provider: { store.profile().providerPreference })
            }
        }
    }
}

/// No server yet: building needs one, the sample course doesn't.
struct ConnectServerPrompt: View {
    @Binding var showSettings: Bool

    var body: some View {
        ContentUnavailableView {
            Label("Connect your server", systemImage: "server.rack")
        } description: {
            Text("Building a course needs your Polymath server. Add its address and access token in Settings.")
        } actions: {
            Button("Open Settings") { showSettings = true }
                .buttonStyle(.glassProminent)
                .accessibilityIdentifier("build.openSettings")
        }
    }
}

#Preview("No server") {
    NavigationStack { BuilderView(showSettings: .constant(false)) }
        .previewEnvironment()
}
