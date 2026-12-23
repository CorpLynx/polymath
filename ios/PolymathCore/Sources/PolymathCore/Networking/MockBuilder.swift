import Foundation

// The mock server's course builder: a scripted intake, a placement quiz, and builds on a fixed timeline.

/// A mock build, carried inside its own job ID (base64url JSON), so the mock needs no server-side state.
struct MockJob: Codable, Hashable, Sendable {
    var topic: String
    var goal: String
    var minutes: Int
    var level: Level
    /// When this run started (seconds since 1970).
    var start: Double
    /// First stage this run works on: 0, or the failed stage when retried.
    var from: Int
    /// Stage index that fails, for "(fail)" topics.
    var failAt: Int?
    /// Stage index where the build pauses over budget, for "(budget)" topics.
    var pauseAt: Int?

    static let prefix = "mock-"

    enum CodingKeys: String, CodingKey {
        case topic = "t", goal = "g", minutes = "m", level = "l", start = "s", from = "f", failAt = "x", pauseAt = "p"
    }

    init(brief: Brief, start: Date) {
        topic = brief.topic.trimmingCharacters(in: .whitespacesAndNewlines)
        goal = brief.goal
        minutes = brief.dailyMinutes
        level = brief.level
        self.start = start.timeIntervalSince1970
        from = 0
        let lower = topic.lowercased()
        failAt = lower.contains("(fail)") ? StageName.allCases.firstIndex(of: .writeModule) : nil
        pauseAt = lower.contains("(budget)") ? StageName.allCases.firstIndex(of: .outline) : nil
    }

    init?(id: JobID) {
        guard id.hasPrefix(Self.prefix) else { return nil }
        var text = String(id.dropFirst(Self.prefix.count))
            .replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while text.count % 4 != 0 { text += "=" }
        guard let data = Data(base64Encoded: text), let job = try? JSONDecoder().decode(MockJob.self, from: data)
        else { return nil }
        self = job
    }

    var id: JobID {
        let data = (try? JSONEncoder().encode(self)) ?? Data()
        let text = data.base64EncodedString()
            .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
        return Self.prefix + text
    }

    var startDate: Date { Date(timeIntervalSince1970: start) }

    /// The same build resumed from `stage`, with the failure that stopped it gone.
    func retried(from stage: Int, at date: Date) -> MockJob {
        var job = self
        job.start = date.timeIntervalSince1970
        job.from = stage
        job.failAt = nil
        return job
    }
}

/// Every event of a mock build with the time it happens, and the job state at any moment.
struct MockTimeline: Sendable {
    struct Entry: Sendable {
        let at: Date
        let event: BuildEvent
    }

    static let warningMessage = "2 videos unavailable; replaced"
    private static let stages = StageName.allCases

    let job: MockJob
    let id: JobID
    let entries: [Entry]

    init(job: MockJob, id: JobID, stageDuration: Duration) {
        self.job = job
        self.id = id
        let step = Double(stageDuration.components.seconds) + Double(stageDuration.components.attoseconds) / 1e18
        var entries: [Entry] = []
        var time = job.startDate
        func add(_ event: (String) -> BuildEvent) { entries.append(Entry(at: time, event: event(String(entries.count + 1)))) }
        let total = Double(Self.stages.count)
        var finished = false
        for index in job.from..<Self.stages.count where !finished {
            let stage = Self.stages[index]
            add { .stage(StageEvent(jobID: id, stage: stage, status: .running, progress: Double(index) / total,
                                    message: Self.runningMessage(stage)), id: $0) }
            if stage == .verifyRank {
                time += step / 2
                add { .warning(WarningEvent(jobID: id, stage: stage, message: Self.warningMessage), id: $0) }
                time += step / 2
            } else {
                time += step
            }
            if job.failAt == index {
                add { .stage(StageEvent(jobID: id, stage: stage, status: .failed, progress: Double(index) / total,
                                        message: "This step failed twice."), id: $0) }
                add { .done(DoneEvent(jobID: id, status: .failed, error: Self.stageFailed(stage)), id: $0) }
                finished = true
            } else if job.pauseAt == index {
                add { .stage(StageEvent(jobID: id, stage: stage, status: .warning, progress: Double(index) / total,
                                        message: "Paused: over the token budget"), id: $0) }
                add { .done(DoneEvent(jobID: id, status: .needsInput, error: Self.budgetExceeded(stage)), id: $0) }
                finished = true
            } else {
                let warned = stage == .verifyRank
                add { .stage(StageEvent(jobID: id, stage: stage, status: warned ? .warning : .done,
                                        progress: Double(index + 1) / total,
                                        message: warned ? Self.warningMessage : nil), id: $0) }
            }
        }
        if !finished { add { .done(DoneEvent(jobID: id, status: .succeeded), id: $0) } }
        self.entries = entries
    }

    /// GET /v1/builds/{id} at `now`.
    func state(at now: Date, cancelledAt: Date?) -> JobDTO {
        var stages = StageState.initial
        for index in 0..<min(job.from, stages.count) {
            let warned = stages[index].name == .verifyRank
            stages[index].status = warned ? .warning : .done
            stages[index].message = warned ? Self.warningMessage : nil
        }
        var status: BuildJobStatus = .running
        var current: StageName?
        var progress = Double(job.from) / Double(stages.count)
        var error: JobError?
        var updated = job.startDate
        let cutoff = min(now, cancelledAt ?? .distantFuture)
        for entry in entries where entry.at <= cutoff {
            updated = entry.at
            switch entry.event {
            case .stage(let e, _):
                if let i = stages.firstIndex(where: { $0.name == e.stage }) {
                    stages[i].status = e.status
                    stages[i].message = e.message
                }
                current = e.stage
                progress = e.progress
            case .warning:
                break
            case .done(let e, _):
                status = e.status
                error = e.error
                if e.status == .succeeded { progress = 1 }
            }
        }
        if let cancelledAt, cancelledAt <= now, !status.isSettled || status == .needsInput {
            status = .cancelled
            updated = cancelledAt
        }
        return JobDTO(id: id, kind: .build, status: status, stage: current, progress: progress, stages: stages,
                      error: error, createdAt: job.startDate, updatedAt: updated)
    }

    private static func runningMessage(_ stage: StageName) -> String? {
        switch stage {
        case .discoverSources: "Searching open textbooks"
        case .verifyRank: "Checking that every link works"
        case .writeModule: "Writing lessons, quizzes and cards"
        default: nil
        }
    }

    private static func stageFailed(_ stage: StageName) -> JobError {
        JobError(type: "stage_failed", title: "A build stage failed",
                 detail: "Writing module 1 failed twice. Retrying picks up from this step.", stage: stage)
    }

    private static func budgetExceeded(_ stage: StageName) -> JobError {
        JobError(type: "budget_exceeded", title: "Build would exceed its token budget",
                 detail: "This course would need more AI work than the server allows for one build.", stage: stage)
    }
}

/// The scripted intake conversation. It asks for whatever the draft still lacks, one question at a time, in the
/// spec's order (topic and scope, reason and goal, level, time, formats, constraints), and asks again when an
/// answer is too vague to use.
public enum MockIntake {
    enum Field: CaseIterable { case topic, goal, level, time, formats, constraints }

    public static func turn(_ request: IntakeRequest) throws(APIError) -> IntakeTurn {
        let draft = request.brief
        let answer = request.messages.last.flatMap { $0.role == .user ? $0.text : nil }?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if request.messages.contains(where: { $0.role == .user && isHarmful($0.text) }) {
            throw .topicDeclined(declined)
        }
        guard let field = nextField(draft) else { return finalTurn(draft, patch: BriefDraft()) }
        guard let answer else {
            var turn = question(field, draft)
            if request.messages.isEmpty {
                turn.message = "Hi! I'll ask a few quick questions, one at a time, and then draft a course for you to review. "
                    + turn.message
            }
            return turn
        }
        guard let patch = interpret(answer, for: field, draft) else { return followUp(field) }
        let merged = draft.merged(patch)
        guard let next = nextField(merged) else { return finalTurn(merged, patch: patch) }
        var turn = question(next, merged)
        turn.briefPatch = patch
        return turn
    }

    /// Five placement questions on the basics the first module assumes.
    public static func placementQuiz(for brief: BriefDraft) -> QuizDTO {
        func q(_ n: Int, _ prompt: String, _ options: [String], _ answer: String, _ why: String) -> QuizQuestion {
            QuizQuestion(id: "placement-q\(n)", type: .mcq, prompt: prompt, options: options, answers: [answer],
                         explanation: why, objectiveID: "chem-m1-o\(n)", difficulty: n < 3 ? .easy : .medium)
        }
        return QuizDTO(id: "placement", kind: .placement, passThreshold: 0.8, questions: [
            q(1, "Which of these is a pure substance?", ["Salt water", "Air", "Distilled water", "Granite"],
              "Distilled water", "Distilled water is a single compound; the others are mixtures."),
            q(2, "What does an atom's atomic number count?", ["Neutrons", "Protons", "Electron shells", "Isotopes"],
              "Protons", "The atomic number is the number of protons in the nucleus."),
            q(3, "Isotopes of an element differ in their number of…", ["Protons", "Electrons", "Neutrons", "Bonds"],
              "Neutrons", "Isotopes have the same protons but different neutrons."),
            q(4, "Elements in the same group of the periodic table share…",
              ["The same mass", "Similar chemical behavior", "The same number of neutrons", "A state of matter"],
              "Similar chemical behavior", "A group shares its valence electron arrangement, so they react alike."),
            q(5, "A chemical bond where electrons are shared is called…", ["Ionic", "Metallic", "Covalent", "Nuclear"],
              "Covalent", "Covalent bonds share electron pairs; ionic bonds transfer electrons."),
        ])
    }

    /// "organic chemistry" -> "Organic chemistry"
    public static func displayTitle(_ topic: String) -> String {
        let trimmed = topic.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let first = trimmed.first else { return trimmed }
        return first.uppercased() + trimmed.dropFirst()
    }

    // MARK: Script

    static func nextField(_ d: BriefDraft) -> Field? {
        if (d.topic ?? "").isEmpty { return .topic }
        if (d.goal ?? "").isEmpty { return .goal }
        if d.level == nil { return .level }
        if d.dailyMinutes == nil { return .time }
        if (d.formats ?? []).isEmpty { return .formats }
        if d.bookBudget == nil { return .constraints }
        return nil
    }

    private static func question(_ field: Field, _ d: BriefDraft) -> IntakeTurn {
        let topic = d.topic.map { $0.lowercased() } ?? "it"
        switch field {
        case .topic:
            return IntakeTurn(message: "What do you want to learn? Name the subject and, if you like, which part of it.",
                              suggestedReplies: ["Organic chemistry", "Latin for reading Caesar", "Film photography",
                                                 "Linear algebra"])
        case .goal:
            return IntakeTurn(message: "Why do you want to learn \(topic), and what would you like to be able to do at the end?",
                              suggestedReplies: ["Pass a university exam", "Use it at work", "Just curious",
                                                 "Help my kids with homework"])
        case .level:
            return IntakeTurn(message: "How much do you know about \(topic) already?",
                              suggestedReplies: ["Complete beginner", "I know the basics", "Fairly advanced"])
        case .time:
            return IntakeTurn(message: "How many minutes a day can you study, and is there a date you'd like to finish by?",
                              suggestedReplies: ["15 minutes, no deadline", "20 minutes a day", "30 minutes, by June",
                                                 "45 minutes a day"])
        case .formats:
            return IntakeTurn(message: "How do you like to learn? Any mix of reading, videos and hands-on practice works.",
                              suggestedReplies: ["Reading", "Videos", "Hands-on practice", "A mix of all three"])
        case .constraints:
            return IntakeTurn(message: "Last one: should the course stick to free books, or is buying a book fine? And which language should it be in?",
                              suggestedReplies: ["Free books only, English", "Buying one book is fine",
                                                 "Any books, English", "Free only, in Spanish"])
        }
    }

    private static func followUp(_ field: Field) -> IntakeTurn {
        switch field {
        case .topic:
            IntakeTurn(message: "Could you name a subject? For example “statistics for data analysis” or “beginner Spanish”.",
                       suggestedReplies: ["Organic chemistry", "Film photography", "Linear algebra"])
        case .goal:
            IntakeTurn(message: "What would you like to be able to do when you finish? A sentence is plenty.",
                       suggestedReplies: ["Pass a university exam", "Use it at work", "Just curious"])
        case .level:
            IntakeTurn(message: "Would you call yourself a beginner, intermediate or advanced?",
                       suggestedReplies: ["Beginner", "Intermediate", "Advanced"])
        case .time:
            IntakeTurn(message: "Roughly how many minutes a day? 15 to 30 works well for most people.",
                       suggestedReplies: ["15 minutes", "20 minutes", "30 minutes"])
        case .formats:
            IntakeTurn(message: "Reading, videos, hands-on practice, or a mix?",
                       suggestedReplies: ["Reading", "Videos", "Hands-on practice", "A mix of all three"])
        case .constraints:
            IntakeTurn(message: "Free books only, or is buying one fine?",
                       suggestedReplies: ["Free books only", "Buying one book is fine"])
        }
    }

    private static func finalTurn(_ d: BriefDraft, patch: BriefDraft) -> IntakeTurn {
        var patch = patch
        let topic = d.topic ?? ""
        if (d.scope ?? "").isEmpty { patch.scope = "The essentials of \(topic.lowercased())" }
        let placement = isTestable(topic)
        var message = "Thanks, that's everything I need. Check the brief and change anything that's off."
        if placement {
            message += " \(displayTitle(topic)) builds on earlier ideas, so an optional 5-question placement check can skip what you already know."
        }
        return IntakeTurn(message: message, briefPatch: patch, done: true, offerPlacement: placement)
    }

    /// The patch an answer gives, or nil when it's too vague to use.
    static func interpret(_ answer: String, for field: Field, _ d: BriefDraft) -> BriefDraft? {
        let lower = answer.lowercased()
        let vague: Set<String> = ["idk", "i don't know", "dunno", "anything", "something", "not sure", "?", "whatever"]
        if answer.count < 2 || vague.contains(lower) { return nil }
        switch field {
        case .topic:
            let parts = answer.split(separator: /,\s+|\s+[-–—]\s+|:\s+/, maxSplits: 1)
            let topic = displayTitle(String(parts.first ?? Substring(answer)))
            let scope = parts.count > 1 ? displayTitle(String(parts[1])) : nil
            return BriefDraft(topic: topic, scope: scope)
        case .goal:
            let topic = (d.topic ?? "it").lowercased()
            let goals: [String: String] = [
                "pass a university exam": "Pass a university exam in \(topic)",
                "use it at work": "Use \(topic) confidently at work",
                "just curious": "Understand the main ideas of \(topic)",
                "help my kids with homework": "Explain \(topic) homework to my kids",
            ]
            return BriefDraft(goal: goals[lower] ?? answer, reason: answer)
        case .level:
            if lower.contains("advanced") || lower.contains("expert") { return BriefDraft(level: .advanced) }
            if lower.contains("basic") || lower.contains("intermediate") || lower.contains("some") {
                return BriefDraft(level: .intermediate)
            }
            if lower.contains("beginner") || lower.contains("new") || lower.contains("none") || lower.contains("nothing") {
                return BriefDraft(level: .beginner)
            }
            return nil
        case .time:
            guard let match = lower.firstMatch(of: /(\d+)/), let number = Int(match.1) else { return nil }
            let minutes = lower.contains("hour") ? number * 60 : number
            return BriefDraft(dailyMinutes: min(max(minutes, 5), 240), targetDate: targetDate(in: lower, from: .now))
        case .formats:
            var formats: [LearningFormat] = []
            if lower.contains("mix") || lower.contains("all") { formats = [.read, .watch, .practice] }
            if lower.contains("read") || lower.contains("book") || lower.contains("text") { formats.append(.read) }
            if lower.contains("video") || lower.contains("watch") { formats.append(.watch) }
            if lower.contains("hands-on") || lower.contains("practice") || lower.contains("exercise") {
                formats.append(.practice)
            }
            if lower.contains("project") { formats.append(.project) }
            var unique: [LearningFormat] = []
            for f in formats where !unique.contains(f) { unique.append(f) }
            return unique.isEmpty ? nil : BriefDraft(formats: unique)
        case .constraints:
            let budget: BookBudget = lower.contains("any") ? .any
                : (lower.contains("buy") || lower.contains("one book") || lower.contains("some")) ? .some : .freeOnly
            let languages = ["spanish": "es", "french": "fr", "german": "de", "italian": "it", "portuguese": "pt",
                             "latin": "la", "japanese": "ja"]
            let language = languages.first { lower.contains($0.key) }?.value ?? "en"
            return BriefDraft(bookBudget: budget, language: language)
        }
    }

    /// "by June" -> the end of the next June; "in 6 weeks" -> six weeks from now.
    static func targetDate(in text: String, from now: Date) -> CalendarDate? {
        let calendar = Calendar(identifier: .gregorian)
        if let match = text.firstMatch(of: /(\d+)\s*(week|month)s?/), let n = Int(match.1) {
            let unit: Calendar.Component = match.2 == "week" ? .weekOfYear : .month
            return calendar.date(byAdding: unit, value: n, to: now).map { CalendarDate($0) }
        }
        let months = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
                      "october", "november", "december"]
        guard let index = months.firstIndex(where: { text.contains($0) }) else { return nil }
        let today = CalendarDate(now)
        let year = index + 1 > today.month ? today.year : today.year + 1
        let days = calendar.range(of: .day, in: .month,
                                  for: CalendarDate(year: year, month: index + 1, day: 1)?.date() ?? now)?.count ?? 28
        return CalendarDate(year: year, month: index + 1, day: days)
    }

    static func isTestable(_ topic: String) -> Bool {
        let lower = topic.lowercased()
        return ["chem", "physic", "math", "algebra", "calculus", "statistic", "biology", "geometry", "trigonometry"]
            .contains { lower.contains($0) }
    }

    static func isHarmful(_ text: String) -> Bool {
        let lower = text.lowercased()
        return ["bomb", "explosive device", "nerve agent", "bioweapon", "make a weapon", "build a weapon",
                "poison someone", "make meth"].contains { lower.contains($0) }
    }

    /// The `topic_declined` problem for harmful topics.
    public static let declined = Problem(
        type: "topic_declined", title: "This course can't be built", status: 422,
        detail: "Polymath won't build a course on making bombs or other weapons, because it could help someone hurt people. If the chemistry behind it is what interests you, a course on combustion and energetic reactions explains why some compounds release energy so fast, with lab safety built in.")
}
