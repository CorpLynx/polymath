import Foundation

// Mirrors backend/app/schemas/jobs.py: build jobs as the app sees them (GET /v1/builds/{id}) and the SSE events
// of GET /v1/builds/{id}/events. Job status is `BuildJobStatus` (StateMachines.swift).

public typealias JobID = String

public enum StageName: String, Codable, Sendable, CaseIterable {
    case brief
    case curriculumMap = "curriculum_map"
    case discoverSources = "discover_sources"
    case verifyRank = "verify_rank"
    case outline
    case writeModule = "write_module"
    case critic
    case `package`

    /// The server's label for the stage (`STAGE_LABELS`), as it sends it in `StageState.label`.
    public var serverLabel: String {
        switch self {
        case .brief: "Reading your brief"
        case .curriculumMap: "Mapping what to learn"
        case .discoverSources: "Searching open textbooks, videos and papers"
        case .verifyRank: "Checking and ranking sources"
        case .outline: "Outlining modules and lessons"
        case .writeModule: "Writing module 1"
        case .critic: "Reviewing the draft"
        case .package: "Packaging the course"
        }
    }
}

public enum StageStatus: String, Codable, Sendable, CaseIterable { case pending, running, done, warning, failed }

public enum JobKind: String, Codable, Sendable {
    case build, revise
    case moduleContent = "module_content"
    case fileMap = "file_map"
}

extension BuildJobStatus {
    /// Nothing more happens without the learner: finished, cancelled, or paused waiting for input. The event stream
    /// ends with `done` in each of these.
    public var isSettled: Bool { self == .succeeded || self == .failed || self == .cancelled || self == .needsInput }
}

public struct StageState: Codable, Hashable, Sendable {
    public var name: StageName
    public var label: String
    public var status: StageStatus
    public var message: String?

    public init(name: StageName, label: String? = nil, status: StageStatus = .pending, message: String? = nil) {
        self.name = name
        self.label = label ?? name.serverLabel
        self.status = status
        self.message = message
    }

    enum CodingKeys: String, CodingKey { case name, label, status, message }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decode(StageName.self, forKey: .name)
        label = try c.decode(String.self, forKey: .label)
        status = try c.decodeIfPresent(StageStatus.self, forKey: .status) ?? .pending
        message = try c.decodeIfPresent(String.self, forKey: .message)
    }

    /// Every stage, pending, in pipeline order.
    public static var initial: [StageState] { StageName.allCases.map { StageState(name: $0) } }
}

/// Same slugs as problem+json (`stage_failed`, `budget_exceeded`, ...), without stack traces or provider text.
public struct JobError: Codable, Hashable, Sendable {
    public var type: String
    public var title: String
    public var detail: String?
    public var stage: StageName?

    public init(type: String, title: String, detail: String? = nil, stage: StageName? = nil) {
        self.type = type
        self.title = title
        self.detail = detail
        self.stage = stage
    }
}

/// GET /v1/builds/{id}
public struct JobDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: JobID
    public var kind: JobKind
    public var status: BuildJobStatus
    public var stage: StageName?
    /// 0...1
    public var progress: Double
    public var stages: [StageState]
    /// Builds ahead of this one while it's queued.
    public var queuePosition: Int?
    public var error: JobError?
    public var createdAt: Date
    public var updatedAt: Date

    public init(id: JobID, kind: JobKind = .build, status: BuildJobStatus, stage: StageName? = nil,
                progress: Double = 0, stages: [StageState] = StageState.initial, queuePosition: Int? = nil,
                error: JobError? = nil, createdAt: Date = .now, updatedAt: Date = .now) {
        self.id = id
        self.kind = kind
        self.status = status
        self.stage = stage
        self.progress = progress
        self.stages = stages
        self.queuePosition = queuePosition
        self.error = error
        self.createdAt = createdAt
        self.updatedAt = updatedAt
    }

    enum CodingKeys: String, CodingKey {
        case id, kind, status, stage, progress, stages, queuePosition, error, createdAt, updatedAt
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = try c.decode(JobKind.self, forKey: .kind)
        status = try c.decode(BuildJobStatus.self, forKey: .status)
        stage = try c.decodeIfPresent(StageName.self, forKey: .stage)
        progress = try c.decodeIfPresent(Double.self, forKey: .progress) ?? 0
        stages = try c.decode([StageState].self, forKey: .stages)
        queuePosition = try c.decodeIfPresent(Int.self, forKey: .queuePosition)
        error = try c.decodeIfPresent(JobError.self, forKey: .error)
        createdAt = try c.decode(Date.self, forKey: .createdAt)
        updatedAt = try c.decode(Date.self, forKey: .updatedAt)
    }
}

/// SSE `event: stage`
public struct StageEvent: Codable, Hashable, Sendable {
    public var jobID: JobID
    public var stage: StageName
    public var status: StageStatus
    public var progress: Double
    public var message: String?

    public init(jobID: JobID, stage: StageName, status: StageStatus, progress: Double, message: String? = nil) {
        self.jobID = jobID
        self.stage = stage
        self.status = status
        self.progress = progress
        self.message = message
    }

    enum CodingKeys: String, CodingKey {
        case jobID = "jobId"
        case stage, status, progress, message
    }
}

/// SSE `event: warning`
public struct WarningEvent: Codable, Hashable, Sendable {
    public var jobID: JobID
    public var stage: StageName
    public var message: String

    public init(jobID: JobID, stage: StageName, message: String) {
        self.jobID = jobID
        self.stage = stage
        self.message = message
    }

    enum CodingKeys: String, CodingKey {
        case jobID = "jobId"
        case stage, message
    }
}

/// SSE `event: done`
public struct DoneEvent: Codable, Hashable, Sendable {
    public var jobID: JobID
    public var status: BuildJobStatus
    public var error: JobError?

    public init(jobID: JobID, status: BuildJobStatus, error: JobError? = nil) {
        self.jobID = jobID
        self.status = status
        self.error = error
    }

    enum CodingKeys: String, CodingKey {
        case jobID = "jobId"
        case status, error
    }
}

/// POST /v1/builds
public struct StartBuildRequest: Codable, Hashable, Sendable {
    public var brief: Brief
    public var provider: String?

    public init(brief: Brief, provider: String? = nil) {
        self.brief = brief
        self.provider = provider
    }
}

/// 202 from POST /v1/builds, and POST /v1/builds/{id}/retry.
public struct JobCreated: Codable, Hashable, Sendable {
    public var jobID: JobID

    public init(jobID: JobID) { self.jobID = jobID }

    enum CodingKeys: String, CodingKey { case jobID = "jobId" }
}

/// Timestamps as Pydantic writes them: ISO 8601 with or without fractional seconds (up to microseconds), with `Z`
/// or an offset. A timestamp without a zone is read as UTC.
public enum ISOTimestamp {
    public static func parse(_ text: String) -> Date? {
        var s = text.trimmingCharacters(in: .whitespaces)
        if s.firstMatch(of: /(Z|z|[+-]\d{2}:?\d{2})$/) == nil { s += "Z" }
        // Keep at most milliseconds: the formatter rejects longer fractions on some OS versions.
        s = s.replacing(/(\.\d{3})\d+/) { $0.output.1 }
        if let date = try? Date(s, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true)) { return date }
        return try? Date(s, strategy: Date.ISO8601FormatStyle())
    }

    public static func format(_ date: Date) -> String {
        date.formatted(Date.ISO8601FormatStyle(includingFractionalSeconds: true))
    }
}

extension JSONDecoder {
    /// Decoder for API responses: timestamps in `ISOTimestamp` form.
    public static func api() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let c = try decoder.singleValueContainer()
            let text = try c.decode(String.self)
            guard let date = ISOTimestamp.parse(text) else {
                throw DecodingError.dataCorruptedError(in: c, debugDescription: "not an ISO 8601 timestamp: \(text)")
            }
            return date
        }
        return decoder
    }
}

extension JSONEncoder {
    /// Encoder for API requests and the mock server: timestamps in ISO 8601.
    public static func api() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .custom { date, encoder in
            var c = encoder.singleValueContainer()
            try c.encode(ISOTimestamp.format(date))
        }
        return encoder
    }
}
