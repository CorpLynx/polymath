import Foundation

// Network types mirror the backend's Pydantic schemas (camelCase on the wire). They are never SwiftData models.

public enum ModelRole: String, Codable, Sendable, CaseIterable {
    case planner, writer, fast, vision
}

public struct ProviderCapabilities: Codable, Hashable, Sendable {
    public var vision: Bool
    public var webSearch: Bool
    public var jsonSchema: Bool
    public var tools: Bool
    public var streaming: Bool
    public var maxContext: Int
}

public struct ProviderInfo: Codable, Hashable, Sendable, Identifiable {
    public var name: String
    public var displayName: String
    public var isDefault: Bool
    public var models: [String: String]
    public var capabilities: ProviderCapabilities

    public var id: String { name }
    public func model(for role: ModelRole) -> String? { models[role.rawValue] }
}

/// `application/problem+json` body. `type` is one of the backend's fixed slugs.
public struct Problem: Codable, Hashable, Sendable {
    public var type: String
    public var title: String
    public var status: Int
    public var detail: String?
    /// Field problems, for `invalid_brief` (and request validation).
    public var errors: [FieldProblem]?
    public var retryAfter: Int?

    public init(type: String, title: String, status: Int, detail: String? = nil, errors: [FieldProblem]? = nil,
                retryAfter: Int? = nil) {
        self.type = type
        self.title = title
        self.status = status
        self.detail = detail
        self.errors = errors
        self.retryAfter = retryAfter
    }

    enum CodingKeys: String, CodingKey { case type, title, status, detail, errors, retryAfter }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        type = try c.decode(String.self, forKey: .type)
        title = try c.decode(String.self, forKey: .title)
        status = try c.decode(Int.self, forKey: .status)
        detail = try c.decodeIfPresent(String.self, forKey: .detail)
        // A malformed list shouldn't hide the problem itself.
        errors = (try? c.decodeIfPresent([FieldProblem].self, forKey: .errors)) ?? nil
        retryAfter = try c.decodeIfPresent(Int.self, forKey: .retryAfter)
    }
}

/// One entry of a problem's `errors`: `{"loc": ["brief", "dailyMinutes"], "msg": "..."}`. Path parts can be
/// strings or list indexes on the wire; both are kept as strings.
public struct FieldProblem: Codable, Hashable, Sendable {
    public var loc: [String]
    public var msg: String

    public init(loc: [String], msg: String) {
        self.loc = loc
        self.msg = msg
    }

    /// The field the problem is about: the last name in `loc` (list indexes skipped).
    public var field: String? { loc.last { Int($0) == nil } }

    enum CodingKeys: String, CodingKey { case loc, msg }

    private struct PathPart: Decodable {
        let value: String
        init(from decoder: any Decoder) throws {
            let c = try decoder.singleValueContainer()
            if let int = try? c.decode(Int.self) { value = String(int) } else { value = try c.decode(String.self) }
        }
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        loc = try c.decodeIfPresent([PathPart].self, forKey: .loc)?.map(\.value) ?? []
        msg = try c.decode(String.self, forKey: .msg)
    }
}
