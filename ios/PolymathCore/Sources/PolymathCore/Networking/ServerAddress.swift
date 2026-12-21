import Foundation

/// The backend's base URL as the user typed it, normalized and validated.
///
/// HTTPS is required, except for hosts on the local network (localhost, private and tailnet IPv4 ranges,
/// `.local` names), where plain HTTP is allowed for development. A missing scheme means `https`.
public struct ServerAddress: Hashable, Sendable, CustomStringConvertible {
    public let url: URL

    public enum Problem: Error, Equatable, Sendable {
        case empty
        case malformed
        case unsupportedScheme(String)
        case insecureRemoteHost(String)
        case hasQueryOrFragment
    }

    public init(_ input: String) throws(Problem) {
        var text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { throw .empty }
        if !text.contains("://") { text = "https://" + text }
        guard var parts = URLComponents(string: text),
              let scheme = parts.scheme?.lowercased(),
              let host = parts.host?.lowercased(), !host.isEmpty
        else { throw .malformed }
        guard scheme == "https" || scheme == "http" else { throw .unsupportedScheme(scheme) }
        if scheme == "http", !Self.isLocal(host) { throw .insecureRemoteHost(host) }
        guard parts.query == nil, parts.fragment == nil else { throw .hasQueryOrFragment }
        parts.scheme = scheme
        parts.host = host
        while parts.path.hasSuffix("/") { parts.path.removeLast() }
        guard let url = parts.url else { throw .malformed }
        self.url = url
    }

    public var description: String { url.absoluteString }

    /// `base` + `path`, keeping any path prefix the server lives under (for example behind a reverse proxy).
    public func endpoint(_ path: String) -> URL {
        url.appending(path: path.hasPrefix("/") ? String(path.dropFirst()) : path)
    }

    static func isLocal(_ host: String) -> Bool {
        if host == "localhost" || host.hasSuffix(".local") || host == "::1" || host == "[::1]" { return true }
        let octets = host.split(separator: ".").compactMap { UInt8($0) }
        guard octets.count == 4, host.split(separator: ".").count == 4 else { return false }
        switch (octets[0], octets[1]) {
        case (10, _), (127, _), (192, 168): return true
        case (172, 16...31): return true
        case (100, 64...127): return true  // CGNAT range, used by Tailscale
        case (169, 254): return true
        default: return false
        }
    }
}
