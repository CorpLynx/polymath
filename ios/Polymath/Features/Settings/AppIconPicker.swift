import SwiftUI
import UIKit

/// The app icons from the Polymath logo kit. `iconName` is the alternate icon set in Assets.xcassets (nil for
/// the primary icon); every set has its own dark and tinted variants.
enum AppIconChoice: String, CaseIterable, Identifiable {
    case dark, pine, map, graphite

    var id: Self { self }

    var iconName: String? {
        switch self {
        case .dark: nil
        case .pine: "AppIcon-Pine"
        case .map: "AppIcon-Map"
        case .graphite: "AppIcon-Graphite"
        }
    }

    var title: LocalizedStringKey {
        switch self {
        case .dark: "Dark"
        case .pine: "Pine"
        case .map: "Contour map"
        case .graphite: "Graphite"
        }
    }

    var detail: LocalizedStringKey {
        switch self {
        case .dark: "Green mark on near-black"
        case .pine: "Ivory mark on pine green; switches to the dark icon in Dark Mode"
        case .map: "The mark drawn as a contour map"
        case .graphite: "Light gray mark on charcoal"
        }
    }

    var preview: String { "IconPreview-\(rawValue)" }

    var name: String {
        switch self {
        case .dark: String(localized: "Dark")
        case .pine: String(localized: "Pine")
        case .map: String(localized: "Contour map")
        case .graphite: String(localized: "Graphite")
        }
    }

    static func current(_ name: String?) -> AppIconChoice {
        allCases.first { $0.iconName == name } ?? .dark
    }
}

/// Settings → App icon: choose among the logo kit's icons.
struct AppIconPicker: View {
    @State private var selected = AppIconChoice.current(UIApplication.shared.alternateIconName)
    @State private var failed = false

    var body: some View {
        Form {
            Section {
                ForEach(AppIconChoice.allCases) { choice in
                    Button {
                        Task { await select(choice) }
                    } label: {
                        HStack(spacing: Spacing.m) {
                            Image(choice.preview)
                                .resizable()
                                .frame(width: 60, height: 60)
                                .clipShape(RoundedRectangle(cornerRadius: 13.5, style: .continuous))
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(choice.title).foregroundStyle(.primary)
                                Text(choice.detail).font(.footnote).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if choice == selected {
                                Image(systemName: "checkmark").foregroundStyle(.tint).accessibilityHidden(true)
                            }
                        }
                    }
                    .accessibilityAddTraits(choice == selected ? .isSelected : [])
                    .accessibilityIdentifier("appIcon.\(choice.rawValue)")
                }
            } footer: {
                if failed {
                    Text("iOS didn't change the icon. Try again in a moment.")
                }
            }
        }
        .navigationTitle("App icon")
        .navigationBarTitleDisplayMode(.inline)
        .disabled(!UIApplication.shared.supportsAlternateIcons)
    }

    private func select(_ choice: AppIconChoice) async {
        guard choice != selected else { return }
        do {
            try await UIApplication.shared.setAlternateIconName(choice.iconName)
            selected = choice
            failed = false
        } catch {
            failed = true
        }
    }
}

#Preview {
    NavigationStack { AppIconPicker() }
}
