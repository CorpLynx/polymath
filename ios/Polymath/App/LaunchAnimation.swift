import AVFoundation
import SwiftUI
import UIKit

/// The logo kit's 3-second app-open animation, played over the app when it launches fresh (a new process, not a
/// return from the background). It starts on the launch screen's pine color, so the hand-off is seamless. A tap
/// skips it; Reduce Motion, UI tests (`--skip-launch-animation`) and a missing file skip it entirely. VoiceOver
/// reads it as "Polymath".
struct LaunchAnimationOverlay: View {
    @State private var visible = LaunchAnimationOverlay.shouldPlay
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static var shouldPlay: Bool {
        !ProcessInfo.processInfo.arguments.contains("--skip-launch-animation")
            && Bundle.main.url(forResource: "LaunchAnimation", withExtension: "mp4") != nil
    }

    var body: some View {
        if visible && !reduceMotion {
            ZStack {
                Color("LaunchBackground")
                LaunchVideo { finish() }
            }
            .ignoresSafeArea()
            .contentShape(Rectangle())
            .onTapGesture { finish() }
            .accessibilityElement()
            .accessibilityLabel(Text(verbatim: "Polymath"))
            .accessibilityHint(Text("Double-tap to skip"))
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier("launchAnimation")
            .transition(.opacity)
            .zIndex(1)
        }
    }

    private func finish() {
        withAnimation(.easeOut(duration: 0.35)) { visible = false }
    }
}

/// Plays LaunchAnimation.mp4 once, muted and filling the screen, then calls `onEnd` (also if it can't play).
private struct LaunchVideo: UIViewRepresentable {
    let onEnd: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onEnd: onEnd) }

    func makeUIView(context: Context) -> PlayerView {
        let view = PlayerView()
        guard let url = Bundle.main.url(forResource: "LaunchAnimation", withExtension: "mp4") else {
            DispatchQueue.main.async(execute: onEnd)
            return view
        }
        let item = AVPlayerItem(url: url)
        let player = AVPlayer(playerItem: item)
        player.isMuted = true  // never interrupts the learner's music
        player.preventsDisplaySleepDuringVideoPlayback = false
        view.playerLayer.player = player
        view.playerLayer.videoGravity = .resizeAspectFill
        context.coordinator.observe(item)
        player.play()
        return view
    }

    func updateUIView(_ uiView: PlayerView, context: Context) {}

    static func dismantleUIView(_ uiView: PlayerView, coordinator: Coordinator) {
        uiView.playerLayer.player?.pause()
        coordinator.stop()
    }

    @MainActor final class Coordinator {
        private let onEnd: () -> Void
        private var observers: [any NSObjectProtocol] = []
        private var status: NSKeyValueObservation?

        init(onEnd: @escaping () -> Void) { self.onEnd = onEnd }

        func observe(_ item: AVPlayerItem) {
            let center = NotificationCenter.default
            for name in [AVPlayerItem.didPlayToEndTimeNotification, AVPlayerItem.failedToPlayToEndTimeNotification] {
                observers.append(center.addObserver(forName: name, object: item, queue: .main) { [weak self] _ in
                    MainActor.assumeIsolated { self?.onEnd() }
                })
            }
            status = item.observe(\.status) { [weak self] item, _ in
                guard item.status == .failed else { return }
                DispatchQueue.main.async { self?.onEnd() }
            }
        }

        func stop() {
            observers.forEach(NotificationCenter.default.removeObserver)
            observers = []
            status = nil
        }
    }

    final class PlayerView: UIView {
        override static var layerClass: AnyClass { AVPlayerLayer.self }
        var playerLayer: AVPlayerLayer { layer as! AVPlayerLayer }  // swiftlint:disable:this force_cast
    }
}
