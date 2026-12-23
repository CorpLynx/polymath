import PolymathCore
import PolymathData
import SwiftUI

/// A draft's build, live from the event stream, and its review once it's done. The learner can leave at any
/// point: the draft keeps the job ID, and coming back (or relaunching) fetches the job and resumes the stream.
struct BuildProgressView: View {
    let draftID: UUID
    @Environment(Store.self) private var store
    @Environment(BuildMonitor.self) private var builds
    /// Set just before the draft is accepted or discarded, so nothing reads it after it's deleted.
    @State private var leaving = false

    var body: some View {
        if leaving {
            Color.clear
        } else if let draft = store.course(id: draftID), draft.status == .draft, let jobID = draft.buildJobID {
            BuildProgressContent(draftID: draftID, jobID: jobID, title: draft.title, leaving: $leaving)
                .id(jobID)  // a retry continues under a new job ID
        } else if let title = builds.expiredDrafts[draftID] {
            ExpiredBuildView(draftID: draftID, title: title)
        } else {
            ContentUnavailableView("Draft not found", systemImage: "questionmark.folder",
                                   description: Text("It may have been accepted or discarded already."))
        }
    }
}

private struct BuildProgressContent: View {
    let draftID: UUID
    let jobID: JobID
    let title: String
    @Binding var leaving: Bool
    @Environment(Store.self) private var store
    @Environment(BuildMonitor.self) private var builds
    @Environment(Router.self) private var router
    @Environment(\.dismiss) private var dismiss
    @State private var confirmCancel = false
    @State private var retrying = false
    @State private var actionError: String?

    var body: some View {
        let build = builds.build(jobID) ?? BuildMonitor.Build(jobID: jobID)
        Group {
            if build.status == .succeeded {
                if let package = build.package {
                    CourseReviewView(package: package, buildWarnings: build.warnings, accept: accept, discard: discard)
                } else if let failure = build.packageFailure {
                    ContentUnavailableView {
                        Label("The draft couldn't be downloaded", systemImage: "icloud.slash")
                    } description: {
                        Text(failure)
                    } actions: {
                        Button("Retry") { builds.reconnect(jobID) }
                            .buttonStyle(.glassProminent)
                            .accessibilityIdentifier("build.retryPackage")
                    }
                } else {
                    ProgressView("Getting your draft…").accessibilityIdentifier("build.loadingPackage")
                }
            } else {
                stages(build)
            }
        }
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if build.status != .succeeded {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Cancel build", systemImage: "xmark.circle", role: .destructive) { confirmCancel = true }
                        .accessibilityIdentifier("build.cancel")
                }
            }
        }
        .confirmationDialog("Cancel this build?", isPresented: $confirmCancel, titleVisibility: .visible) {
            Button("Cancel build and discard draft", role: .destructive, action: discard)
        } message: {
            Text("The draft is deleted, and the build stops on the server.")
        }
        .alert("That didn't work", isPresented: Binding(get: { actionError != nil }, set: { if !$0 { actionError = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(actionError ?? "")
        }
        .onAppear { builds.follow(jobID) }
    }

    private func stages(_ build: BuildMonitor.Build) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.l) {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text(title).font(.title2.bold())
                    Text(build.statusLine).font(.subheadline).foregroundStyle(.secondary)
                        .accessibilityIdentifier("build.status")
                    ProgressView(value: build.progress)
                        .accessibilityLabel("Build progress")
                        .accessibilityValue("\(ProgressMath.percent(build.progress)) percent")
                }
                ConnectionNote(connection: build.connection) { builds.reconnect(jobID) }
                GlassCard {
                    VStack(alignment: .leading, spacing: Spacing.m) {
                        ForEach(build.stages, id: \.name) { StageRow(stage: $0) }
                    }
                }
                switch build.status {
                case .failed?: failedCard(build)
                case .needsInput?: pausedCard(build)
                case .cancelled?: cancelledCard
                default: EmptyView()
                }
                if !build.warnings.isEmpty {
                    VStack(alignment: .leading, spacing: Spacing.s) {
                        Text("Notes from the build").font(.headline).accessibilityAddTraits(.isHeader)
                        ForEach(build.warnings, id: \.self) { warning in
                            Label(warning, systemImage: "exclamationmark.triangle").font(.subheadline)
                        }
                    }
                }
                if build.isInFlight {
                    Label("You can leave this screen. Polymath tells you when the draft is ready.", systemImage: "bell")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .padding()
        }
    }

    private func failedCard(_ build: BuildMonitor.Build) -> some View {
        let stage = build.error?.stage ?? build.stages.first { $0.status == .failed }?.name
        return GlassCard(tint: .red.opacity(0.12)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Label("A build step failed", systemImage: "xmark.octagon.fill").font(.headline)
                if let stage { Text("Step: \(stage.title)").font(.subheadline.weight(.medium)) }
                Text(build.error?.detail ?? String(localized: "This step didn't finish after two tries."))
                    .font(.subheadline).foregroundStyle(.secondary)
                    .accessibilityIdentifier("build.failure")
                Button {
                    Task { await retry() }
                } label: {
                    HStack(spacing: Spacing.s) {
                        if retrying { ProgressView() }
                        Text("Retry from this stage")
                    }
                }
                .buttonStyle(.glassProminent)
                .disabled(retrying)
                .accessibilityIdentifier("build.retry")
            }
        }
    }

    private func pausedCard(_ build: BuildMonitor.Build) -> some View {
        GlassCard(tint: .orange.opacity(0.15)) {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Label("Build paused", systemImage: "pause.circle.fill").font(.headline)
                    .accessibilityIdentifier("build.paused")
                Text(build.error?.detail ?? ConnectionFailure.api(.budgetExceeded(
                    Problem(type: "budget_exceeded", title: "", status: 409))).message)
                    .font(.subheadline).foregroundStyle(.secondary)
                Text("To build a smaller course, cancel this one and start again with a narrower topic.")
                    .font(.subheadline).foregroundStyle(.secondary)
                Button("Cancel build", role: .destructive) { confirmCancel = true }
                    .buttonStyle(.glass)
                    .accessibilityIdentifier("build.cancelPaused")
            }
        }
    }

    private var cancelledCard: some View {
        GlassCard {
            VStack(alignment: .leading, spacing: Spacing.m) {
                Label("Build cancelled", systemImage: "xmark.circle").font(.headline)
                Button("Remove the draft", role: .destructive, action: discard).buttonStyle(.glass)
            }
        }
    }

    private func retry() async {
        guard let draft = store.course(id: draftID) else { return }
        retrying = true
        defer { retrying = false }
        do {
            try await builds.retry(draft)
        } catch {
            actionError = ConnectionFailure.api(error).message
        }
    }

    private func accept() {
        guard let draft = store.course(id: draftID) else { return }
        do {
            leaving = true
            guard let course = try builds.accept(draft) else {
                leaving = false
                return
            }
            router.buildPath = []
            router.showCourse(course.id)
        } catch {
            leaving = false
            actionError = String(localized: "The course couldn't be added on this iPhone.")
        }
    }

    private func discard() {
        guard let draft = store.course(id: draftID) else { return }
        leaving = true
        builds.discard(draft)
        dismiss()
    }
}

/// One pipeline stage: a spinner while it runs, then a check mark (bouncing in), a warning or a failure.
private struct StageRow: View {
    let stage: StageState
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(alignment: .top, spacing: Spacing.m) {
            ZStack {
                Image(systemName: symbol)
                    .foregroundStyle(color)
                    .symbolEffect(.bounce, value: stage.status == .done || stage.status == .warning)
                    .symbolEffectsRemoved(reduceMotion)
                    .opacity(stage.status == .running ? 0 : 1)
                if stage.status == .running { ProgressView() }
            }
            .font(.title3)
            .frame(width: 28, height: 28)
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(stage.name.title)
                    .font(stage.status == .running ? .body.weight(.semibold) : .body)
                    .foregroundStyle(stage.status == .pending ? .secondary : .primary)
                if let message = stage.message, !message.isEmpty {
                    Text(message).font(.footnote).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
        }
        .animation(reduceMotion ? nil : .snappy, value: stage.status)
        .accessibilityElement(children: .combine)
        .accessibilityValue(Text(stage.status.title))
        .accessibilityIdentifier("build.stage.\(stage.name.rawValue)")
    }

    private var symbol: String {
        switch stage.status {
        case .pending, .running: "circle.dashed"
        case .done: "checkmark.circle.fill"
        case .warning: "exclamationmark.triangle.fill"
        case .failed: "xmark.octagon.fill"
        }
    }

    private var color: Color {
        switch stage.status {
        case .pending, .running: .secondary
        case .done: .green
        case .warning: .orange
        case .failed: .red
        }
    }
}

/// Reconnecting, offline or not configured, above the stage list.
private struct ConnectionNote: View {
    let connection: BuildMonitor.Build.Connection
    let retry: () -> Void

    var body: some View {
        switch connection {
        case .reconnecting(let reason):
            Label {
                Text("Reconnecting… \(reason)")
            } icon: {
                Image(systemName: "wifi.exclamationmark")
            }
            .font(.footnote)
            .foregroundStyle(.secondary)
            .accessibilityIdentifier("build.reconnecting")
        case .failed(let reason):
            GlassCard(tint: .orange.opacity(0.15)) {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Label("Can't follow the build", systemImage: "wifi.slash").font(.headline)
                    Text(reason).font(.subheadline).foregroundStyle(.secondary)
                    Text("It keeps running on the server.").font(.subheadline).foregroundStyle(.secondary)
                    Button("Retry", action: retry).buttonStyle(.glassProminent).accessibilityIdentifier("build.reconnect")
                }
            }
        case .notConfigured:
            Label("Connect your server in Settings to follow this build.", systemImage: "server.rack")
                .font(.footnote).foregroundStyle(.secondary)
        case .idle, .connecting, .live:
            EmptyView()
        }
    }
}

/// `job_not_found`: the server no longer has the build, so the draft was removed.
private struct ExpiredBuildView: View {
    let draftID: UUID
    let title: String
    @Environment(BuildMonitor.self) private var builds
    @Environment(Router.self) private var router

    var body: some View {
        ContentUnavailableView {
            Label("This build is gone", systemImage: "clock.badge.xmark")
        } description: {
            Text("The server no longer has the build for \(title), so the draft was removed. Builds are kept for 30 days.")
        } actions: {
            Button("Build a new course") {
                router.buildPath = []
                router.tab = .build
            }
            .buttonStyle(.glassProminent)
        }
        .accessibilityIdentifier("build.expired")
        .onDisappear { builds.forgetExpired(draftID) }
    }
}

// MARK: - Previews

@MainActor
private func previewDraft(_ build: BuildMonitor.Build, store: Store) -> UUID {
    let draft = store.createDraft(for: Brief(topic: "Organic chemistry", goal: "Pass the exam"), jobID: build.jobID)
    PreviewData.builds(store).preview(build)
    return draft.id
}

private func stages(running index: Int) -> [StageState] {
    StageName.allCases.enumerated().map { i, name in
        StageState(name: name, status: i < index ? (name == .verifyRank ? .warning : .done) : i == index ? .running : .pending,
                   message: name == .verifyRank && i < index ? "2 videos unavailable; replaced"
                       : i == index && name == .writeModule ? "Writing lessons, quizzes and cards" : nil)
    }
}

#Preview("Building") {
    let store = PreviewData.makeStore(progressed: false)
    let id = previewDraft(BuildMonitor.Build(jobID: "preview-1", status: .running, stages: stages(running: 5), progress: 0.62,
                                             warnings: ["2 videos unavailable; replaced"], connection: .live), store: store)
    return NavigationStack { BuildProgressView(draftID: id) }.previewEnvironment(store: store)
}

#Preview("Failed, dark") {
    let store = PreviewData.makeStore(progressed: false)
    var failed = stages(running: 5)
    failed[5].status = .failed
    let id = previewDraft(BuildMonitor.Build(jobID: "preview-2", status: .failed, stages: failed, progress: 0.62,
                                             error: JobError(type: "stage_failed", title: "A build stage failed",
                                                             detail: "Writing module 1 failed twice.", stage: .writeModule)),
                          store: store)
    return NavigationStack { BuildProgressView(draftID: id) }
        .previewEnvironment(store: store)
        .preferredColorScheme(.dark)
}

#Preview("Paused, large text") {
    let store = PreviewData.makeStore(progressed: false)
    let id = previewDraft(BuildMonitor.Build(jobID: "preview-3", status: .needsInput, stages: stages(running: 4), progress: 0.5,
                                             error: JobError(type: "budget_exceeded", title: "Over budget",
                                                             detail: "This course would need more AI work than the server allows for one build.",
                                                             stage: .outline)),
                          store: store)
    return NavigationStack { BuildProgressView(draftID: id) }
        .previewEnvironment(store: store)
        .dynamicTypeSize(.accessibility2)
}
