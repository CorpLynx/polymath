import PolymathCore
import PolymathData
import SwiftUI

struct SettingsView: View {
    @Bindable var model: ServerSettingsModel
    @Environment(\.dismiss) private var dismiss
    @Environment(Store.self) private var store
    @FocusState private var focusedField: Field?

    private enum Field { case url, token }

    var body: some View {
        NavigationStack {
            Form {
                serverSection
                connectionSection
                StudySettingsSection(profile: store.profile(), store: store)
                Section("Appearance") {
                    NavigationLink {
                        AppIconPicker()
                    } label: {
                        LabeledContent("App icon", value: AppIconChoice.current(UIApplication.shared.alternateIconName).name)
                    }
                    .accessibilityIdentifier("settings.appIcon")
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel", systemImage: "xmark", role: .cancel) {
                        model.revert()
                        dismiss()
                    }
                    .accessibilityIdentifier("settings.cancel")
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save", systemImage: "checkmark", role: .confirm) {
                        if model.save() { dismiss() }
                    }
                    .accessibilityIdentifier("settings.save")
                }
            }
            .alert(
                "Couldn't save",
                isPresented: Binding(get: { model.saveError != nil }, set: { if !$0 { model.clearSaveError() } })
            ) {
                Button("OK", role: .cancel) {}
            } message: {
                Text(model.saveError ?? "")
            }
        }
    }

    private var serverSection: some View {
        Section {
            TextField("Server address", text: $model.serverURLText, prompt: Text(verbatim: "https://polymath.example.com"))
                .keyboardType(.URL)
                .textContentType(.URL)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .submitLabel(.next)
                .focused($focusedField, equals: .url)
                .onSubmit { focusedField = .token }
                .onChange(of: model.serverURLText) { _, text in model.applyPastedConnectLink(text) }
                .accessibilityIdentifier("settings.serverURL")
            TokenField(token: $model.tokenText, identifier: "settings.token") {
                Task { await model.testConnection() }
            }
            .focused($focusedField, equals: .token)
        } header: {
            Text("Server")
        } footer: {
            if let problem = model.addressProblem {
                Text(problem).foregroundStyle(.red)
            } else {
                Text("Create a token on the server with `python -m app.admin create-token`. It's stored in the Keychain.")
            }
        }
    }

    private var connectionSection: some View {
        Section {
            Button {
                focusedField = nil
                Task { await model.testConnection() }
            } label: {
                HStack {
                    Text("Test connection")
                    Spacer()
                    if model.connection == .testing {
                        ProgressView()
                    }
                }
            }
            .disabled(model.connection == .testing)
            .accessibilityIdentifier("settings.test")

            ConnectionStatusRow(state: model.connection)
        }
    }
}

private struct ConnectionStatusRow: View {
    let state: ServerSettingsModel.ConnectionState

    var body: some View {
        switch state {
        case .untested, .testing:
            EmptyView()
        case .connected(let providers) where providers.isEmpty:
            Label(
                "Connected. The server has no AI provider configured yet.",
                systemImage: "checkmark.circle.trianglebadge.exclamationmark"
            )
            .foregroundStyle(.orange)
            .accessibilityIdentifier("settings.status")
        case .connected(let providers):
            VStack(alignment: .leading, spacing: 4) {
                Label("Connected", systemImage: "checkmark.circle.fill")
                    .foregroundStyle(.green)
                Text("AI: \(providers.map(\.displayName).formatted(.list(type: .and)))")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("settings.status")
        case .failed(let failure):
            Label(failure.message, systemImage: "exclamationmark.triangle.fill")
                .foregroundStyle(.red)
                .accessibilityIdentifier("settings.status")
        }
    }
}

#Preview("Empty") {
    SettingsView(model: AppEnvironment.mock().makeServerSettings())
        .previewEnvironment()
}

#Preview("Connected") {
    let model = AppEnvironment.mock(latency: .zero).makeServerSettings()
    model.serverURLText = "https://polymath.example.com"
    model.tokenText = MockAPIClient.validToken
    return SettingsView(model: model)
        .task { await model.testConnection() }
        .previewEnvironment()
}

#Preview("Wrong token, large text") {
    let model = AppEnvironment.mock(latency: .zero).makeServerSettings()
    model.serverURLText = "https://polymath.example.com"
    model.tokenText = "pm_wrong"
    return SettingsView(model: model)
        .task { await model.testConnection() }
        .dynamicTypeSize(.accessibility2)
        .preferredColorScheme(.dark)
        .previewEnvironment()
}
