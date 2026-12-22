import SwiftUI

/// The access token: a plain text field while pasting, masked once saved ("pm_••••••••a1b2") with Replace.
///
/// Not a SecureField: iOS treats a secure field next to an address field as a login form and offers to save
/// the token to Passwords, which would copy it into iCloud Keychain. The token must stay in this device's
/// Keychain only.
struct TokenField: View {
    @Binding var token: String
    let identifier: String
    var onSubmit: () -> Void = {}
    @State private var revealed: Bool

    init(token: Binding<String>, identifier: String, onSubmit: @escaping () -> Void = {}) {
        _token = token
        self.identifier = identifier
        self.onSubmit = onSubmit
        _revealed = State(initialValue: token.wrappedValue.isEmpty)
    }

    var body: some View {
        if revealed {
            TextField("Access token", text: $token, prompt: Text(verbatim: "pm_…"))
                .font(.body.monospaced())
                .textContentType(.oneTimeCode)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .submitLabel(.go)
                .onSubmit(onSubmit)
                .accessibilityIdentifier(identifier)
        } else {
            HStack {
                Text(Self.masked(token))
                    .font(.body.monospaced())
                    .foregroundStyle(.secondary)
                    .accessibilityLabel("Access token saved, ending in \(String(token.suffix(4)))")
                Spacer()
                Button("Replace") {
                    token = ""
                    revealed = true
                }
                .accessibilityIdentifier(identifier + ".replace")
            }
        }
    }

    static func masked(_ token: String) -> String {
        guard token.count > 8 else { return String(repeating: "•", count: token.count) }
        return String(token.prefix(3)) + String(repeating: "•", count: 8) + String(token.suffix(4))
    }
}
