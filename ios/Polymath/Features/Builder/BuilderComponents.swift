import PolymathCore
import PolymathData
import SwiftUI

// Labels and small views the builder screens share.

extension StageName {
    /// The stage as the progress list shows it (the app's own strings, so they're localized).
    var title: String {
        switch self {
        case .brief: String(localized: "Reading your brief")
        case .curriculumMap: String(localized: "Mapping what to learn")
        case .discoverSources: String(localized: "Searching open textbooks, videos and papers")
        case .verifyRank: String(localized: "Checking and ranking sources")
        case .outline: String(localized: "Outlining modules and lessons")
        case .writeModule: String(localized: "Writing module 1")
        case .critic: String(localized: "Reviewing the draft")
        case .package: String(localized: "Packaging the course")
        }
    }
}

extension StageStatus {
    var title: String {
        switch self {
        case .pending: String(localized: "Waiting")
        case .running: String(localized: "In progress")
        case .done: String(localized: "Done")
        case .warning: String(localized: "Done with a warning")
        case .failed: String(localized: "Failed")
        }
    }
}

extension LearningFormat {
    var title: String {
        switch self {
        case .read: String(localized: "Reading")
        case .watch: String(localized: "Videos")
        case .practice: String(localized: "Hands-on practice")
        case .project: String(localized: "Projects")
        }
    }

    var symbolName: String {
        switch self {
        case .read: "book"
        case .watch: "play.rectangle"
        case .practice: "pencil.and.list.clipboard"
        case .project: "hammer"
        }
    }
}

extension BookBudget {
    var title: String {
        switch self {
        case .freeOnly: String(localized: "Free books only")
        case .some: String(localized: "One or two books to buy")
        case .any: String(localized: "Any books")
        }
    }
}

/// Course languages offered on the brief card. Anything else the intake set stays selectable too.
enum CourseLanguage {
    static let common = ["en", "es", "fr", "de", "it", "pt", "nl", "ja", "zh", "la"]

    static func name(_ code: String) -> String {
        if code == "la" { return String(localized: "Latin") }
        return Locale.current.localizedString(forLanguageCode: code)?.localizedCapitalized ?? code
    }
}

extension BuildMonitor.Build {
    /// One line for a draft card: where the build is, or what it needs.
    var statusLine: String {
        switch status {
        case nil, .queued?:
            if let position = queuePosition, position > 0 { return String(localized: "Waiting in line (\(position) ahead)") }
            return String(localized: "Building…")
        case .running?:
            return currentStage.map { String(localized: "Building: \($0.name.title)") } ?? String(localized: "Building…")
        case .succeeded?: return String(localized: "Ready to review")
        case .failed?: return String(localized: "Build stopped")
        case .needsInput?: return String(localized: "Build paused")
        case .cancelled?: return String(localized: "Build cancelled")
        }
    }

    var statusSymbol: String {
        switch status {
        case .succeeded?: "checkmark.circle.fill"
        case .failed?: "exclamationmark.octagon.fill"
        case .needsInput?: "pause.circle.fill"
        case .cancelled?: "xmark.circle"
        default: "sparkles"
        }
    }
}

/// A draft's build status for its card, live from the monitor.
struct DraftStatusLine: View {
    let course: Course
    @Environment(BuildMonitor.self) private var builds

    var body: some View {
        let build = builds.build(course.buildJobID)
        HStack(spacing: Spacing.xs) {
            // The text says it all; a spinner inside a button also confuses UI automation.
            Group {
                if build?.isInFlight ?? true {
                    ProgressView().controlSize(.mini)
                } else {
                    Image(systemName: build?.statusSymbol ?? "sparkles").foregroundStyle(.tint)
                }
            }
            .accessibilityHidden(true)
            Text(build?.statusLine ?? String(localized: "Building…"))
                .lineLimit(2)
                .multilineTextAlignment(.leading)
        }
        .font(.footnote)
        .foregroundStyle(.secondary)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("draft.status")
    }
}

/// The drafts being built, above the intake chat, so a build you left is one tap away.
struct DraftsStrip: View {
    let drafts: [Course]

    var body: some View {
        if !drafts.isEmpty {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Text("Drafts").font(.headline).accessibilityAddTraits(.isHeader)
                ForEach(drafts) { draft in
                    NavigationLink(value: Route.build(draft.id)) {
                        HStack(spacing: Spacing.m) {
                            Image(systemName: "sparkles").foregroundStyle(.tint).accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(draft.title).font(.subheadline.weight(.semibold)).multilineTextAlignment(.leading)
                                DraftStatusLine(course: draft)
                            }
                            Spacer(minLength: 0)
                            Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
                                .accessibilityHidden(true)
                        }
                        .padding(Spacing.m)
                        .glassSurface(cornerRadius: Radius.chip, interactive: true)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("build.draft.\(draft.title)")
                }
            }
            .padding(.bottom, Spacing.s)
        }
    }
}

/// Says why a draft disappeared: its build was gone from the server (`job_not_found`).
struct ExpiredDraftsNotice: View {
    @Environment(BuildMonitor.self) private var builds

    var body: some View {
        ForEach(builds.expiredDrafts.sorted { $0.value < $1.value }, id: \.key) { id, title in
            HStack(alignment: .top, spacing: Spacing.m) {
                Image(systemName: "clock.badge.xmark").foregroundStyle(.secondary).accessibilityHidden(true)
                Text("\(title) was removed from Drafts: the server no longer has its build. Builds are kept for 30 days.")
                    .font(.footnote)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Button("Dismiss", systemImage: "xmark") { builds.forgetExpired(id) }
                    .labelStyle(.iconOnly)
                    .font(.footnote)
                    .buttonStyle(.plain)
                    .foregroundStyle(.secondary)
                    .frame(minWidth: 44, minHeight: 44)
            }
            .padding(.leading, Spacing.m)
            .glassSurface(cornerRadius: Radius.chip, tint: .orange.opacity(0.15))
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("drafts.expired")
        }
    }
}

/// Three dots while the AI is writing its reply; a still "…" with Reduce Motion.
struct TypingIndicator: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: 5) {
            ForEach(0..<3, id: \.self) { i in
                let dot = Circle().fill(.secondary).frame(width: 7, height: 7)
                if reduceMotion {
                    dot.opacity(0.6)
                } else {
                    dot.phaseAnimator([0.3, 1.0]) { dot, phase in
                        dot.opacity(phase)
                    } animation: { _ in
                        .easeInOut(duration: 0.5).delay(Double(i) * 0.15)
                    }
                }
            }
        }
        .padding(.horizontal, Spacing.l)
        .padding(.vertical, Spacing.m)
        .glassSurface(cornerRadius: Radius.card)
        .accessibilityElement()
        .accessibilityLabel(Text("Polymath is writing"))
        .accessibilityIdentifier("intake.typing")
    }
}
