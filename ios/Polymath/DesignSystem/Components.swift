import PolymathCore
import PolymathData
import SwiftUI

/// Free, Borrow, Buy or Yours.
struct AccessBadge: View {
    let access: SourceAccess

    var body: some View {
        Text(title)
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, Spacing.s)
            .padding(.vertical, 3)
            .foregroundStyle(color)
            .background(color.opacity(0.14), in: Capsule())
            .accessibilityLabel(Text("Access: \(title)"))
    }

    private var title: String {
        switch access {
        case .freeFullText: String(localized: "Free")
        case .borrow: String(localized: "Borrow")
        case .buy: String(localized: "Buy")
        case .userOwned: String(localized: "Yours")
        }
    }

    private var color: Color {
        switch access {
        case .freeFullText: .green
        case .borrow: .blue
        case .buy: .orange
        case .userOwned: .purple
        }
    }
}

/// Small "AI-written" marker on lessons the model wrote.
struct AIWrittenBadge: View {
    var body: some View {
        Label("AI-written", systemImage: "sparkles")
            .font(.caption.weight(.medium))
            .padding(.horizontal, Spacing.s)
            .padding(.vertical, 3)
            .background(.thinMaterial, in: Capsule())
    }
}

extension SourceProvider {
    var displayName: String {
        switch self {
        case .openstax: "OpenStax"
        case .libretexts: "LibreTexts"
        case .openlibrary: "Open Library"
        case .gutenberg: "Project Gutenberg"
        case .arxiv: "arXiv"
        case .youtube: "YouTube"
        case .web: String(localized: "Web")
        case .user: String(localized: "Your file")
        case .phet: "PhET"
        case .mitocw: "MIT OpenCourseWare"
        case .perseus: "Perseus"
        case .wikipedia: "Wikipedia"
        case .googlebooks: "Google Books"
        }
    }
}

extension LessonKind {
    var symbolName: String {
        switch self {
        case .read: "book"
        case .watch: "play.rectangle"
        case .practice: "pencil.and.list.clipboard"
        case .project: "hammer"
        case .critique: "text.bubble"
        }
    }

    var title: String {
        switch self {
        case .read: String(localized: "Read")
        case .watch: String(localized: "Watch")
        case .practice: String(localized: "Practice")
        case .project: String(localized: "Project")
        case .critique: String(localized: "Critique")
        }
    }
}

extension ModuleState {
    var symbolName: String {
        switch self {
        case .locked: "lock.fill"
        case .available: "circle"
        case .inProgress: "circle.lefthalf.filled"
        case .mastered: "checkmark.seal.fill"
        }
    }

    var title: String {
        switch self {
        case .locked: String(localized: "Locked")
        case .available: String(localized: "Available")
        case .inProgress: String(localized: "In progress")
        case .mastered: String(localized: "Mastered")
        }
    }
}

extension Course {
    var accent: Color { Color(accentHue: accentHue) }
    var accentFill: Color { Color(accentHue: accentHue, role: .fill) }
}

/// The app-wide "server unreachable" or "couldn't save" banner.
struct BannerView: View {
    let message: String
    var systemImage = "exclamationmark.triangle.fill"

    var body: some View {
        Label(message, systemImage: systemImage)
            .font(.footnote.weight(.medium))
            .padding(.horizontal, Spacing.l)
            .padding(.vertical, Spacing.s)
            .glassSurface(cornerRadius: Radius.chip, tint: .orange.opacity(0.25))
            .padding(.horizontal)
            .accessibilityAddTraits(.isStaticText)
    }
}
