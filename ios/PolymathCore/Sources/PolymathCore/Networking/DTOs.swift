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
    public var retryAfter: Int?
}
