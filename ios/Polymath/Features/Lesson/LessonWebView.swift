import PolymathCore
import SwiftUI
import WebKit

/// What the lesson page sends back to Swift.
enum LessonEvent: Equatable {
    case ready(fraction: Double)
    case scroll(fraction: Double)
    case cite(sourceID: String, locator: String)
    case video(VideoRequest)
    case check(objectiveID: String, correct: Bool)
    case link(URL)
    case failed(String)
}

struct VideoRequest: Identifiable, Hashable {
    var youtubeID: String
    var start: Int
    var end: Int?
    var caption: String
    var id: String { "\(youtubeID)-\(start)" }
}

/// Everything the page needs to render one lesson.
struct LessonPayload: Equatable {
    var markdown: String
    var position: Double
    var language: String
    var accentHue: Double
    var serif: Bool
    var sources: [String: String]  // source id -> title, for citation labels

    var javaScriptValue: [String: Any] {
        [
            "markdown": markdown,
            "position": position,
            "language": language,
            "font": serif ? "serif" : "system",
            "accent": AccentPalette.hex(hue: accentHue, .light),
            "accentDark": AccentPalette.hex(hue: accentHue, .dark),
            "sources": sources.mapValues { ["title": $0] },
            "labels": LessonPayload.labels,
        ]
    }

    /// Strings the page shows, from the app's String Catalog.
    static var labels: [String: String] {
        [
            "checkYourself": String(localized: "Check yourself"),
            "choices": String(localized: "Choices"),
            "check": String(localized: "Check"),
            "showAnswer": String(localized: "Show answer"),
            "answer": String(localized: "Answer"),
            "yourAnswer": String(localized: "Your answer"),
            "correct": String(localized: "Correct"),
            "notQuite": String(localized: "Not quite"),
            "exercise": String(localized: "Exercise"),
            "showHint": String(localized: "Show a hint"),
            "showSolution": String(localized: "Show solution"),
            "video": String(localized: "Video"),
            "playVideo": String(localized: "Play video"),
            "source": String(localized: "Source"),
            "callout.note": String(localized: "Note"),
            "callout.tip": String(localized: "Tip"),
            "callout.warning": String(localized: "Warning"),
            "callout.safety": String(localized: "Safety"),
        ]
    }
}

/// The bundled, offline lesson renderer (markdown-it, KaTeX, mhchem) in a WKWebView.
struct LessonWebView: UIViewRepresentable {
    let payload: LessonPayload
    let onEvent: (LessonEvent) -> Void

    static let rendererDirectory = Bundle.main.url(forResource: "LessonRenderer", withExtension: nil)

    func makeCoordinator() -> Coordinator { Coordinator(onEvent: onEvent) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.userContentController.add(context.coordinator, name: "polymath")
        config.defaultWebpagePreferences.allowsContentJavaScript = true
        config.dataDetectorTypes = []
        let web = WKWebView(frame: .zero, configuration: config)
        web.isOpaque = false
        web.backgroundColor = .clear
        web.scrollView.backgroundColor = .clear
        web.scrollView.contentInsetAdjustmentBehavior = .automatic
        web.navigationDelegate = context.coordinator
        web.isInspectable = true
        web.accessibilityIdentifier = "lesson.web"
        context.coordinator.payload = payload
        if let dir = Self.rendererDirectory {
            web.loadFileURL(dir.appending(path: "index.html"), allowingReadAccessTo: dir)
        } else {
            onEvent(.failed("renderer missing from bundle"))
        }
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        context.coordinator.onEvent = onEvent
        if context.coordinator.payload?.markdown != payload.markdown {
            context.coordinator.payload = payload
            context.coordinator.render(in: web)
        }
    }

    static func dismantleUIView(_ web: WKWebView, coordinator: Coordinator) {
        web.configuration.userContentController.removeScriptMessageHandler(forName: "polymath")
    }

    final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
        var onEvent: (LessonEvent) -> Void
        var payload: LessonPayload?
        private var loaded = false

        init(onEvent: @escaping (LessonEvent) -> Void) { self.onEvent = onEvent }

        func render(in web: WKWebView) {
            guard loaded, let payload else { return }
            web.callAsyncJavaScript("return await Polymath.render(payload)", arguments: ["payload": payload.javaScriptValue],
                                    in: nil, in: .page) { [weak self] result in
                if case .failure(let error) = result { self?.onEvent(.failed(error.localizedDescription)) }
            }
        }

        func webView(_ web: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
            render(in: web)
        }

        func webView(_ web: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
            guard let url = action.request.url else { return .cancel }
            if url.isFileURL { return .allow }
            // Links in lesson text open outside the renderer.
            if action.navigationType == .linkActivated, url.scheme == "https" || url.scheme == "http" {
                onEvent(.link(url))
            }
            return .cancel
        }

        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
            let number = { (key: String) in (body[key] as? NSNumber)?.doubleValue }
            switch type {
            case "ready": onEvent(.ready(fraction: number("fraction") ?? 0))
            case "scroll": onEvent(.scroll(fraction: number("fraction") ?? 0))
            case "cite":
                onEvent(.cite(sourceID: body["sourceId"] as? String ?? "", locator: body["locator"] as? String ?? ""))
            case "video":
                guard let id = body["youtubeId"] as? String else { return }
                onEvent(.video(VideoRequest(youtubeID: id, start: Int(number("start") ?? 0),
                                            end: number("end").map { Int($0) }, caption: body["caption"] as? String ?? "")))
            case "check":
                onEvent(.check(objectiveID: body["objective"] as? String ?? "", correct: body["correct"] as? Bool ?? false))
            case "error": onEvent(.failed(body["message"] as? String ?? "render error"))
            default: break
            }
        }
    }
}
