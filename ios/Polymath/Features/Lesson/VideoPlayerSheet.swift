import SwiftUI
import WebKit

/// Plays one YouTube video, limited to the lesson's range, and reports how far through the range the learner got.
///
/// The player loads with an https origin and the strict-origin referrer policy, which YouTube's embedded player
/// requires; a file:// page (the lesson renderer) can't embed it directly.
struct VideoPlayerSheet: View {
    let request: VideoRequest
    var onProgress: (Double) -> Void = { _ in }
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: Spacing.l) {
                YouTubePlayerView(request: request, onProgress: onProgress)
                    .aspectRatio(16 / 9, contentMode: .fit)
                    .clipShape(RoundedRectangle(cornerRadius: Radius.card, style: .continuous))
                Text(request.caption).font(.headline)
                if let end = request.end {
                    Text("Plays \(clock(request.start))–\(clock(end))").font(.subheadline).foregroundStyle(.secondary)
                }
                Text("Needs an internet connection.").font(.footnote).foregroundStyle(.secondary)
                Spacer()
            }
            .padding()
            .navigationTitle("Video")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark", role: .confirm) { dismiss() }
                }
            }
        }
        .presentationDetents([.large])
    }

    private func clock(_ seconds: Int) -> String { String(format: "%d:%02d", seconds / 60, seconds % 60) }
}

private struct YouTubePlayerView: UIViewRepresentable {
    let request: VideoRequest
    let onProgress: (Double) -> Void

    static let origin = URL(string: "https://polymath.corplynx.com/")!

    func makeCoordinator() -> Coordinator { Coordinator(onProgress: onProgress) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        config.userContentController.add(context.coordinator, name: "player")
        let web = WKWebView(frame: .zero, configuration: config)
        web.isOpaque = false
        web.backgroundColor = .black
        web.scrollView.isScrollEnabled = false
        web.loadHTMLString(html, baseURL: Self.origin)
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}

    static func dismantleUIView(_ web: WKWebView, coordinator: Coordinator) {
        web.configuration.userContentController.removeScriptMessageHandler(forName: "player")
    }

    private var html: String {
        let id = request.youtubeID.filter { $0.isLetter || $0.isNumber || $0 == "-" || $0 == "_" }
        let end = request.end.map(String.init) ?? "null"
        return """
        <!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
        <meta name="referrer" content="strict-origin-when-cross-origin">
        <style>html,body{margin:0;height:100%;background:#000}#p{position:absolute;inset:0;width:100%;height:100%}</style>
        </head><body><div id="p"></div>
        <script>
          var start = \(request.start), end = \(end), best = 0, player;
          function report() {
            if (!player || !player.getCurrentTime) return;
            var stop = end || player.getDuration() || 0;
            if (stop <= start) return;
            var f = Math.min(1, Math.max(0, (player.getCurrentTime() - start) / (stop - start)));
            if (f > best) { best = f; window.webkit.messageHandlers.player.postMessage(best); }
          }
          function onYouTubeIframeAPIReady() {
            var vars = { playsinline: 1, rel: 0, start: start, origin: location.origin };
            if (end) vars.end = end;
            player = new YT.Player("p", { videoId: "\(id)", host: "https://www.youtube-nocookie.com", playerVars: vars,
              events: { onStateChange: function (e) { if (e.data === 0) { best = 1; window.webkit.messageHandlers.player.postMessage(1); } } } });
            setInterval(report, 2000);
          }
        </script>
        <script src="https://www.youtube.com/iframe_api"></script>
        </body></html>
        """
    }

    final class Coordinator: NSObject, WKScriptMessageHandler {
        let onProgress: (Double) -> Void
        init(onProgress: @escaping (Double) -> Void) { self.onProgress = onProgress }

        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            if let value = (message.body as? NSNumber)?.doubleValue { onProgress(value) }
        }
    }
}
