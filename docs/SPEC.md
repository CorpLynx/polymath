# AI course builder app spec

Dec 21, 2026 · @Brandon

## Overview

This app turns any subject a person wants to learn, such as chemistry, Latin, quantum cryptography, photography, painting or poetry, into a structured course with spaced review, mastery checks and an AI tutor. It is an iPhone app (iOS 26+, distributed through TestFlight first) backed by a small Python server that runs the AI course-building pipeline.

### How to use this spec with an AI IDE

- Build in the order of the Milestones section. Finish and verify each milestone before starting the next.
- Treat MUST and SHOULD literally. MUST is required for the milestone to pass. SHOULD is expected unless it blocks progress.
- Where this spec gives a type, field or endpoint name, use it exactly so the app and backend agree.
- Where this spec is silent, choose the simplest option that fits Apple’s current SwiftUI conventions, and record the choice in `DECISIONS.md` at the repo root.
- Keep API keys out of the iOS app. All model calls go through the backend.
- Read the Glossary and settle the Open decisions table (both near the end) before starting M0.
- The spec is long. Split it into `docs/spec/` files, one per top-level section, with an index file. For each milestone, give the IDE only the sections that milestone touches plus the Glossary, rather than the whole spec every time.

### Product goals

1. Build a usable course from a short guided conversation in under 10 minutes of the user’s time.
2. Make daily study frictionless: open the app, tap Start, finish a 10–25 minute session.
3. Make learning stick through retrieval practice, spaced repetition and mastery gates, not passive reading.
4. Ground every course in credible, legally available sources, with AI-written material clearly marked.
5. Feel modern and alive: Liquid Glass surfaces, fluid transitions, satisfying progress animations.

### Non-goals for v1

- Android, web or iPad-specific layouts (iPad runs the iPhone layout).
- User accounts, social features or course sharing.
- Downloading copyrighted books from unlicensed sources. The pipeline uses only the sources listed in Content sourcing.
- Payments or subscriptions.
- Live video or real-time audio tutoring.

## System architecture

The iPhone app talks only to the backend, which holds all model keys and runs every AI call. Learner data lives on the device and in the user’s iCloud, never in the backend database.

*Diagram: AI work runs on the backend; learning data stays on device (system architecture · app, backend, providers, sources)*

iPhone app (iOS 26)\
SwiftUI screens · 4 tabs + Settings\
On-device engine · FSRS, session planner\
SwiftData store · courses, cards, progress\
iCloud (CloudKit) · private database sync\
Backend (Docker Compose)\
FastAPI /v1 · intake, tutor, grading\
arq worker · course build pipeline\
Postgres + Redis · jobs, events, cache\
AI providers · Claude (default) · Gemini · OpenAI-compatible\
Source APIs · OpenStax, LibreTexts · Open Library, Gutendex · arXiv, YouTube, web\
HTTPS\
SSE\
enqueue\
sync

The worker runs course builds and later-module generation; the API calls providers directly for intake, tutor, grading and critique, streaming over SSE.

## Tech stack and repo layout

The working name is **Polymath**; rename freely. One monorepo holds the iOS app, the backend and the shared course schema.

| Layer | Choice | Notes |
| --- | --- | --- |
| iOS language and UI | Swift 6, SwiftUI, iOS 26 deployment target | Strict concurrency on. Observation (`@Observable`), no Combine. |
| Local data and sync | SwiftData with CloudKit private database | See Data model for CloudKit rules. |
| Media | AVKit (video), PDFKit (PDF), WKWebView (YouTube embeds, EPUB via Readium SHOULD), SFSafariViewController (articles) |  |
| Charts | Swift Charts | Study stats and retention curves. |
| Images for critique | PhotosUI `PhotosPicker`, camera via `UIImagePickerController` wrapper |  |
| On-device AI (optional) | Apple Foundation Models framework | MAY grade short typed answers offline. Never required. |
| Backend | Python 3.12, FastAPI, Pydantic v2, httpx | Async throughout. |
| Jobs | arq worker on Redis | Course builds run as background jobs. |
| Backend storage | Postgres 16 | Jobs, source cache, build artifacts. No user learning data. |
| Streaming | Server-Sent Events | Build progress and tutor chat. |
| Deploy | Docker Compose (api, worker, postgres, redis) | Any VPS, Fly.io or Railway. |
| Contract | JSON Schema generated from Pydantic models | iOS `Codable` structs mirror it. |

```
polymath/
  ios/
    Polymath.xcodeproj
    Polymath/
      App/                  PolymathApp.swift, RootTabView.swift
      DesignSystem/         Tokens, GlassCard, ProgressRing, animations
      Models/               SwiftData @Model types
      Services/             APIClient, BuildJobClient, FSRSScheduler,
                            SessionPlanner, ImportService, NotificationService
      Features/
        Courses/  Today/  Builder/  Course/  Lesson/  Study/  Settings/
    PolymathTests/          FSRS, SessionPlanner, decoding tests
  backend/
    app/
      main.py               FastAPI app and routers
      api/                  builds.py, tutor.py, critique.py, sources.py, health.py
      pipeline/             one module per pipeline stage
      providers/            base.py, anthropic.py, gemini.py, openai_compat.py, registry.py
      sources/              openstax.py, libretexts.py, openlibrary.py, gutenberg.py,
                            arxiv.py, wikipedia.py, youtube.py, websearch.py
      schemas/              Pydantic models (the shared contract)
      worker.py             arq worker entry
    tests/
    docker-compose.yml
    .env.example
  shared/
    course.schema.json      generated, committed
  DECISIONS.md
```

## Dependencies and configuration

Keep third-party code small and permissively licensed. Confirm each license in its repository before adding it, and list every dependency with its license in `THIRD_PARTY.md`.

### Dependencies

| Area | Package | Purpose |
| --- | --- | --- |
| iOS, bundled web assets | markdown-it, KaTeX with the mhchem extension | Offline lesson rendering in `WKWebView` |
| iOS, Swift Package Manager | Readium Swift Toolkit | EPUB reading (SHOULD; PDF uses PDFKit) |
| iOS, Swift Package Manager | An FSRS Swift implementation from open-spaced-repetition, or an in-house port | Card scheduling |
| Backend | fastapi, uvicorn, pydantic, httpx, sse-starlette | API and streaming |
| Backend | arq, redis, sqlalchemy (async), asyncpg, alembic | Jobs and storage |
| Backend | anthropic, google-genai, openai | Provider SDKs |
| Backend | trafilatura (or similar) | Extracting article text and titles during source verification |
| Backend | pytest, respx, ruff, mypy | Tests, lint, types |

No other iOS packages without a recorded reason in `DECISIONS.md`. Apple frameworks are preferred over third-party ones.

### Backend environment (`.env.example`)

| Variable | Purpose | Default |
| --- | --- | --- |
| `DATABASE_URL`, `REDIS_URL` | Storage and queue | compose services |
| `DEFAULT_PROVIDER` | Provider when the app sends none | `anthropic` |
| `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY` | Provider keys; a provider is enabled only when its key is set | none |
| `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY` | Local models or gateways | none |
| `YOUTUBE_API_KEY` | Video search and details | none |
| `SEARCH_API_PROVIDER`, `SEARCH_API_KEY` | Web search for providers without built-in search (`brave` or `tavily`) | none |
| `TOKEN_HASH_SECRET` | Hashing app access tokens | required |
| `MAX_BUILD_TOKENS`, `MAX_CONCURRENT_BUILDS_PER_TOKEN` | Cost and load limits | set per deployment, `2` |
| `MIN_CLIENT_VERSION` | Oldest app version allowed | current |
| `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_KEY_PATH`, `APNS_TOPIC` | Push notifications | none (push off) |
| `PACKAGE_RETENTION_DAYS` | Draft package lifetime | `30` |
| `SENTRY_DSN`, `LOG_LEVEL` | Error tracking and logging | none, `info` |

Admin commands: `python -m app.admin create-token --name <device> [--qr]`, `list-tokens`, `revoke-token --name <device>`.

### iOS project settings

- Capabilities: iCloud (CloudKit, container `iCloud.<bundle id>`), App Groups (`group.<bundle id>`), Push Notifications, Background Modes (remote notifications, background fetch).
- `BGTaskSchedulerPermittedIdentifiers` lists the build-status refresh task; the URL scheme is `polymath`.
- Targets: app, widget extension (widgets and Live Activity), unit tests, UI tests.

## Data model

All learner data lives on the device in SwiftData and syncs through the user’s private CloudKit database. The backend keeps no learning data; it only returns course packages and AI responses.

| Entity | Key fields | Relationships |
| --- | --- | --- |
| `Course` | `id: UUID`, `title`, `subject`, `goal` (user’s own words), `level` (beginner, intermediate, advanced), `status` (draft, active, paused, completed, archived), `dailyMinutes`, `targetDate?`, `symbolName` (SF Symbol), `accentHue: Double`, `createdAt`, `lastOpenedAt`, `resumePoint: ResumePoint?`, `buildJobID?`, `packageVersion: Int` | modules, sources, placementResult |
| `Module` | `id`, `order`, `title`, `summary`, `objectives: [Objective]` (Codable), `state` (locked, available, inProgress, mastered), `masteryScore: Double` | course, lessons, gateQuiz |
| `Lesson` | `id`, `order`, `title`, `kind` (read, watch, practice, project, critique), `estMinutes`, `bodyMarkdown`, `isAIWritten: Bool`, `sourceRefs: [SourceRef]` (Codable), `progress: Double` (0–1), `position: Double` (scroll fraction or media seconds), `completedAt?` | module, cards, quiz, tutorThread, critiques |
| `Source` | `id`, `kind` (textbook, book, article, video, paper, course, userFile), `title`, `authors`, `url?`, `provider` (openstax, libretexts, openlibrary, gutenberg, arxiv, youtube, web, user), `access` (freeFullText, borrow, buy, userOwned), `license?`, `sections: [String]`, `aiSummary`, `isCore: Bool`, `fileBookmark: Data?` | course, lessons |
| `Card` | `id`, `front`, `back`, `type` (basic, cloze, typed, image), `tags`, `isSuspended`; FSRS fields: `state` (new, learning, review, relearning), `stability`, `difficulty`, `due`, `lastReview?`, `reps`, `lapses` | lesson, reviewLogs |
| `ReviewLog` | `id`, `rating` (1 again, 2 hard, 3 good, 4 easy), `reviewedAt`, `elapsedDays`, `scheduledDays`, `durationMs` | card |
| `Quiz` | `id`, `kind` (placement, lesson, gate), `passThreshold` (default 0.8), `questions: [QuizQuestion]` (Codable) | lesson or module, attempts |
| `QuizAttempt` | `id`, `score`, `answers: [AnswerRecord]` (Codable), `takenAt`, `passed` | quiz |
| `TutorThread` / `TutorMessage` | `role` (user, assistant), `text`, `createdAt` | lesson |
| `CritiqueSubmission` | `id`, `image: Data` (`@Attribute(.externalStorage)`) or `text` (poetry), `feedbackMarkdown`, `rubricScores: [String: Double]`, `createdAt` | lesson |
| `StudyDay` | `date` (day start), `minutes`, `cardsReviewed`, `lessonsCompleted` | none; drives streaks and stats |

**Codable value types:** `Objective {id, text, bloomLevel}`, `SourceRef {sourceID, locator}` (chapter, page range or video timestamps), `ResumePoint {lessonID, position}`, `QuizQuestion {id, type, prompt, options?, answer, explanation, objectiveID, difficulty}` where `type` is mcq, multiSelect, shortAnswer, ordering or workedProblem.

**Progress rules:**

- Course progress % = (estimated minutes of completed lessons + 10 per passed gate) / (total lesson minutes + 10 per module).
- A lesson completes when its required activity is done: read to 90% scroll, watch 90% of media, pass its quiz, or submit its critique.
- Mastery (shown separately) = share of objectives whose gate questions were answered correctly on the latest attempt.

**CloudKit constraints (MUST):** every attribute optional or defaulted, every relationship optional, no `@Attribute(.unique)`, no `.deny` delete rules. Large blobs use external storage. The server token lives in the Keychain, not SwiftData.

**More entities:**

- `Highlight`: `id`, `lessonID?` or `sourceID?`, `anchor` (Codable text range), `color`, `note?`, `createdAt`. A highlight can be turned into a card.
- `LearnerProfile` (one row): `dailyGoalMinutes`, `dayStartHour` (default 4), `preferredFormats`, `reminderTime`, notification toggles, `providerPreference`, `newCardsPerDay`.
- `FeedbackReport`: `itemID`, `itemKind`, `reason` (wrong, unclear, too easy, too hard), `text?`, `sentAt?`.

**Study day boundary:** a study day runs from `dayStartHour` (default 4 am local time) to the same hour the next day. Streaks, daily caps and due dates all use it, so late-night study counts toward the right day. After a time-zone change, the device’s current zone applies.

## State machines

Build jobs and modules change state only along these transitions. Implement each as an enum with a single `transition(to:)` function that rejects any other move, and unit-test every allowed and forbidden pair.

*Diagram: Every build and module moves through a small set of explicit states (state machines · build job and module)*

Build job\
queued\
running\
succeeded\
needs\_input\
failed\
over budget / scope narrowed\
stage failed / retry from stage\
Any unfinished state moves to cancelled when the user cancels.\
Module\
locked\
available\
inProgress\
mastered\
previous gate passed\
first lesson opened\
gate passed\
gate failed: remediation, then retake\
Module 1 starts as available.

Course status is simpler: draft becomes active on Accept; active and paused switch freely; active becomes completed when the capstone gate is passed; any status except draft can be archived, and archived returns to its previous status.

## Swift service interfaces

Features depend on protocols, never on concrete network or storage code, so every screen runs against mocks in previews and UI tests. Network types (DTOs) stay separate from SwiftData `@Model` types; only the importer maps between them.

```swift
protocol APIClient: Sendable {
    func providers() async throws -> [ProviderInfo]
    func intakeTurn(_ request: IntakeRequest) async throws -> IntakeTurn
    func placement(for brief: Brief) async throws -> QuizDTO
    func startBuild(_ brief: Brief, provider: String?) async throws -> JobID
    func job(_ id: JobID) async throws -> JobDTO
    func package(for id: JobID) async throws -> CoursePackage
    func revise(_ id: JobID, instructions: String, itemIDs: [String]) async throws -> JobID
    func regenerateItem(_ id: JobID, itemID: String, mode: ItemMode) async throws -> PackageItem
    func moduleContent(_ snapshot: CourseSnapshot, moduleID: String) async throws -> JobID
    func grade(_ request: GradeRequest) async throws -> GradeResult
    func critique(_ request: CritiqueRequest) async throws -> CritiqueDTO
    func cards(fromSelection text: String, lessonID: String) async throws -> [CardDTO]
    func sendFeedback(_ report: FeedbackDTO) async throws
    func registerDevice(pushToken: Data) async throws
}

protocol EventStreamClient: Sendable {
    func buildEvents(_ id: JobID, lastEventID: String?) -> AsyncThrowingStream<BuildEvent, Error>
    func tutorReply(_ request: TutorRequest) -> AsyncThrowingStream<String, Error>
}

protocol CardScheduler: Sendable {
    func review(_ card: CardState, rating: Rating, at now: Date) -> (CardState, ReviewLogDTO)
    func preview(_ card: CardState, at now: Date) -> [Rating: TimeInterval]
}

struct SessionPlanner {        // pure: takes a value snapshot, never a ModelContext
    func plan(budgetMinutes: Int, now: Date, snapshot: StudySnapshot) -> [SessionItem]
}

@MainActor protocol PackageImporter {
    func importPackage(_ package: CoursePackage, into context: ModelContext) throws -> Course
    func merge(_ package: CoursePackage, into course: Course, context: ModelContext) throws -> MergeSummary
}

protocol NotificationScheduling: Sendable {
    func reschedule(profile: LearnerProfileSnapshot, today: StudyDaySnapshot) async
}
```

- An `AppEnvironment` holds `live` and `mock` implementations and is injected through custom SwiftUI `@Environment` keys.
- Pure logic (scheduling, planning, progress math, merge decisions) works on value snapshots so unit tests need no SwiftData store.
- All writes to SwiftData happen on the main actor through a small `Store` type; background work hands results back to it.

## iOS app screens

The app has four tabs: **Today**, **Courses**, **Study** and **Build**. Settings opens from a toolbar button on Today and Courses. Navigation uses `NavigationStack` per tab with typed routes.

### Today

Today is the default tab and answers one question: what should I do right now?

- Header: greeting, current streak, minutes studied today against the daily goal (small ring).
- **Start session** card: planned length and contents, for example “18 min · 24 reviews · 1 lesson · 1 quiz”. One tap starts the session player.
- **Continue** card: the most recently opened course and lesson, with a Resume button that opens the exact `ResumePoint`.
- Per-course rows: cards due, next lesson, days since last study.
- Session player (full screen): a queue built by `SessionPlanner` (see Learning engine), a thin progress bar on top, and an end-of-session summary with minutes, accuracy, streak and a celebratory animation.

### Courses (tracker)

- Grid of course cards, two columns. Each card shows the course symbol, title, a radial progress ring with percentage in the center, mastery as a smaller secondary figure, and “Next: \<lesson title>”.
- Sections: Active, Drafts (building or awaiting review), Completed, Archived.
- Tapping a card opens the Course page. A **Resume** button on the card jumps straight into the lesson at `ResumePoint`.
- Context menu: Pause, Archive, Rebuild, Delete (delete asks for confirmation). Finished courses also show Level up (or Go deeper at the advanced level), as described in Learning engine.
- Empty state: an illustration and a button to Build.

### Build (Course Builder)

A guided conversation that produces a course brief, then a background build, then a review step.

1. **Intake chat.** The AI asks one question at a time, with suggested reply chips plus free text. It MUST cover: topic and scope, the user’s reason and end goal, current level, minutes per day and target date, preferred formats (reading, video, hands-on), and constraints (budget for books, language). It SHOULD ask follow-ups when an answer is vague, and stop after about 8 questions.
2. **Optional placement check.** For subjects with testable prerequisites, the AI offers a 5–10 question placement quiz. Results go into the brief.
3. **Brief confirmation.** A card summarizing the brief. The user can edit any field, then tap Build.
4. **Build progress.** A live list of pipeline stages streamed over SSE, each with a spinner, check mark or warning. The user can leave; a local notification fires when the draft is ready.
5. **Review.** The draft course shows: total hours and weeks, modules with their lessons (collapsible), sources with access badges, and one fully generated sample lesson. Per item: remove, regenerate, make easier or harder, swap source, add a note. For the whole course: **Accept**, **Revise** (free-text instructions, runs a revise job and shows a diff of what changed), or **Discard**.
6. Accept imports the package into SwiftData as an active course and opens its Course page.

### Course page

- Header: ring, title, goal, and a primary **Continue** button.
- Segmented control with three views:
  - **Path:** modules as a vertical path. Each node shows locked, available, in progress or mastered, with its gate quiz at the end. Lessons expand under their module.
  - **Library:** sources grouped as Core text, Readings, Videos, Papers and Your files. Each row shows provider, access badge (Free, Borrow, Buy, Yours) and the sections this course uses. Tapping opens the right viewer.
  - **Cards:** this course’s deck with due count and a Review button.
- **Import file:** `fileImporter` for PDF and EPUB the user owns. The file is stored locally and optionally sent to the backend to map its chapters onto lessons.

### Lesson

- Body rendered from Markdown with math and chemistry notation. Use a bundled offline renderer (markdown-it plus KaTeX with the mhchem extension in a `WKWebView`) styled with the app’s tokens.
- AI-written lessons show a small “AI-written” badge and cite their sources inline with links to the Library item and locator.
- Embedded videos start at the lesson’s timestamp range.
- Inline “Check yourself” questions appear every few sections.
- **Ask tutor** button opens a sheet with a streaming chat scoped to this lesson (see Learning engine).
- Long-press on selected text offers Highlight, Add note and Make a card. A Notes view on the Course page lists every highlight and note, linked back to its place.
- Bottom bar: progress, Mark complete, Next lesson. Position saves continuously (debounced 2 s) to `Lesson.position` and `Course.resumePoint`.

### Study

- **Review** button for all due cards, plus per-course decks.
- Review UI: card flip animation, typed-answer field for typed cards, four rating buttons each showing the next interval (“Again 1m · Hard 2d · Good 5d · Easy 12d”).
- **Quizzes:** every lesson and gate quiz, past attempts and scores, Retake.
- **Stats:** 7-day review forecast (bar chart), retention rate, study heatmap, minutes per course.
- **Card browser:** search, edit, suspend, add a card by hand.

### Critique (inside critique lessons)

- Input: pick or take a photo (photography, painting, drawing) or write in a text editor (poetry, prose).
- The lesson’s rubric is shown before submitting.
- Feedback returns as strengths, two or three specific fixes tied to the rubric, and one exercise for the next attempt.
- A history gallery lets the user compare submissions over time.

### Settings

- Server URL and access token (Keychain), with a Test connection button.
- AI provider and model, picked from the list the backend reports as configured. Claude is the default.
- Daily goal minutes, reminder time, session length cap.
- iCloud sync status, export a course as JSON, reset all data (with confirmation).

### Loading, empty and error states

- Every screen that loads data shows skeleton placeholders, an empty state with one clear next action, and an error state with a plain-language reason and Retry.
- An app-wide banner appears when the backend is unreachable; offline features keep working beneath it.
- Destructive actions (delete course, reset data, discard draft) always confirm, and course deletion offers Archive as the safer choice.

## Lesson content format

Lesson bodies use one Markdown dialect that the backend validates and the app renders, so generated content never breaks the lesson view. It is CommonMark plus GitHub tables, KaTeX math, mhchem, and a small set of fenced blocks with YAML inside.

| Element | Syntax | Rendered as |
| --- | --- | --- |
| Inline and display math | `$E = mc^2$`, `$$ ... $$` | KaTeX |
| Chemistry | `$\ce{2H2 + O2 -> 2H2O}$` | KaTeX with mhchem |
| Citation | `[[cite:SOURCE_ID @ ch. 3, pp. 45–52]]` | Superscript chip that opens the Library item at that locator |
| Check yourself | ```` ```check ```` block: `type`, `prompt`, `options`, `answer`, `explanation`, `objective` | Inline question card; result feeds objective mastery |
| Video | ```` ```video ```` block: `youtubeId`, `start`, `end`, `caption` | Embedded player limited to that range |
| Callout | ```` ```callout ```` block: `kind` (note, tip, warning, safety), `text` | Tinted box; `safety` is always expanded and cannot be dismissed |
| Exercise | ```` ```exercise ```` block: `prompt`, `hints[]`, `solution` | Task with hints revealed one at a time and a hidden solution |
| Figure | ```` ```figure ```` block: `url`, `alt`, `caption`, `credit`, `license` | Image with credit line; only openly licensed images |
| Interlinear gloss | ```` ```gloss ```` block: `text`, `gloss`, `translation` | Aligned word-by-word lines for language courses |
| Cloze (cards only) | `{{c1::answer}}` | Anki-compatible cloze |

### Rules

- Every lesson opens with a one-line objective statement and uses `##` for its sections. Target length is 600–2,500 words; longer material is split into two lessons.
- The backend validator parses every fenced block’s YAML, checks that each `cite` points at a `Source` in the package and that each `objective` exists, and fails stage 6 with the exact errors so the writer can repair them.
- The app renders an unknown block type as a plain code block rather than failing.
- Alt text is required on every figure.

Example:

````markdown
Objective: balance a combustion reaction by counting atoms.

## Counting atoms

Hydrogen burns in oxygen: $\ce{H2 + O2 -> H2O}$ is unbalanced [[cite:openstax-chem2e @ ch. 4.1]].

```check
type: mcq
prompt: Which coefficients balance H2 + O2 -> H2O?
options: ["1, 1, 1", "2, 1, 2", "1, 2, 2"]
answer: "2, 1, 2"
explanation: Two water molecules need four H atoms and two O atoms.
objective: obj-balance-equations
```
````

## Onboarding and system features

The app should pull people back in without nagging, through a short onboarding, at most two notifications a day, widgets, a Live Activity for builds and Shortcuts.

### First launch

1. Welcome: up to three short, skippable screens explaining build, study and review.
2. Connect server: paste the URL and token, or scan a QR code printed by `python -m app.admin create-token --qr`. Test connection before continuing.
3. Daily goal minutes and reminder time. Ask for notification permission on this screen, right after a time is chosen, never at launch.
4. Choose: build a first course, or explore the bundled sample course.
5. If iCloud is unavailable, say plainly that data stays on this device until iCloud is turned on.

### Notifications

- **Daily reminder** at the chosen time, only if today’s session is not done; shows cards due and the next lesson.
- **Build finished**, delivered by APNs push from the backend (`POST /v1/devices` registers the push token). Until APNs is set up, the app polls with `BGAppRefreshTask` and checks on every foreground.
- **Streak at risk** at 8 pm local time if nothing was studied; on by default, easy to turn off.
- Never more than two notifications per day in total. Each kind has its own toggle in Settings.

### Widgets (WidgetKit)

- Small: streak and cards due. Medium: next lesson of the most recent course with its progress ring and a Start button. Lock Screen: a circular ring for today’s goal.
- Buttons use App Intents to deep-link into the app.
- The SwiftData store lives in an App Group container so widgets can read it; widgets refresh after each session and each sync.

### Live Activity (ActivityKit)

- While a course builds, the Lock Screen and Dynamic Island show the current stage and progress.
- Updated locally while the app is in the foreground and by APNs push in the background (SHOULD; falls back to the build-finished notification).

### Shortcuts, Siri and Spotlight

- `AppShortcutsProvider` with “Start my study session”, “Review cards for \<course>” and “How many cards are due?”.
- Courses and lessons are indexed in Core Spotlight.
- Deep links: `polymath://session/start`, `polymath://course/{id}`, `polymath://lesson/{id}`, `polymath://build/{jobId}`.

### Read aloud

- Lessons can be read aloud with `AVSpeechSynthesizer`, highlighting the current sentence and skipping code and math blocks.
- Language courses use the closest available system voice for the target language and say so when no native voice exists (as with Latin).

## Design system and motion

The look is native iOS 26 Liquid Glass: content first, glass for controls and floating surfaces, and motion that confirms progress. Check every API named here against the current SDK before use.

### Tokens

| Token | Values |
| --- | --- |
| Spacing | 4, 8, 12, 16, 24, 32 pt |
| Corner radius | 12 (chips), 20 (cards), 28 (sheets and hero cards) |
| Type | SF Pro for UI with Dynamic Type styles; New York (serif) as an optional lesson-reading font |
| Color | System backgrounds; one accent per course from `Course.accentHue` (saturation and brightness fixed per light and dark mode) |
| Ring | 10 pt stroke on course cards, 6 pt in rows, rounded caps, track at 15% opacity of the accent |

### Components (in `DesignSystem/`)

- `GlassCard`: content container using `.glassEffect(in: .rect(cornerRadius: 20))`; groups of cards sit in a `GlassEffectContainer`.
- `ProgressRing(progress:, lineWidth:, accent:)`: animated `trim` with a spring; the center label uses `.contentTransition(.numericText())`.
- `CourseCard`, `StageRow` (build stages), `FlashcardView`, `RatingBar`, `ChipPicker`, `SourceRow`, `EmptyState`.
- Buttons: `.buttonStyle(.glassProminent)` for primary actions, `.glass` for secondary.

### Motion

- Course card to Course page: zoom transition (`.navigationTransition(.zoom(sourceID:in:))` with `.matchedTransitionSource`).
- Rings animate from the previous to the new value whenever progress changes, never from zero on every appear.
- Flashcard flip: 3D rotation on the y axis, 0.35 s, with the back face revealed at 90°.
- Build stages: each row’s spinner morphs into a check mark with `.symbolEffect(.bounce)`.
- Session complete and module mastered: a short keyframe celebration (scale and glow on the ring plus particles), under 1.2 s.
- Haptics through `.sensoryFeedback`: success on lesson complete, light impact on card rating, warning on a failed gate.
- The tab bar minimizes on scroll (`.tabBarMinimizeBehavior(.onScrollDown)`).

### Accessibility (MUST)

- Respect Reduce Motion (replace flips and celebrations with cross-fades) and Reduce Transparency (glass falls back to solid materials).
- Support Dynamic Type up to accessibility sizes; rings show their percentage as text for VoiceOver.
- Minimum contrast 4.5:1 for text on glass; test in light and dark mode.

**Localization:** the v1 interface is English only, but every user-facing string goes through a String Catalog from the start so translation later needs no code changes. Course content can be in another language when the brief’s `language` asks for it.

## Course-builder pipeline

A build runs eight stages in the arq worker and SHOULD finish in under 10 minutes. A critic stage checks the draft before the user sees it, and the user’s Revise loops back to the outline.

*Diagram: Nothing reaches the learner until the critic and the user approve it (course-builder pipeline · 8 stages, critic loop, revise loop)*

1 Brief + classify\
2 Curriculum map\
3 Discover sources\
4 Verify + rank\
5 Outline course\
6 Write module 1\
7 Critic check\
8 Your review\
Active course\
fix, up to 2 rounds\
accept\
revise with your instructions

Each stage is an idempotent `async def run(ctx: BuildContext) -> StageResult` that saves its output, so a failed build resumes from the last finished stage. Prompts live in `backend/app/pipeline/prompts/` as versioned Markdown files.

| Stage | What it does | Output |
| --- | --- | --- |
| 1 Brief + classify | Normalizes the brief, picks a subject archetype (table below), computes total hours from minutes per day and target date | `Brief`, `archetype` |
| 2 Curriculum map | Writes learning objectives with Bloom levels and a prerequisite graph; drops objectives the placement check showed as known; adds prerequisite modules where needed | `ObjectiveGraph` |
| 3 Discover sources | Queries the source adapters and web search in parallel, 10–30 candidates per objective cluster | candidate list |
| 4 Verify + rank | Applies the source policy: fetch checks, denylist, scoring; picks one core text plus supporting readings and videos, each with locators | `Source[]` |
| 5 Outline course | 4–12 modules, lessons of 10–25 minutes, lesson kinds from the archetype mix, each lesson tied to objectives and `SourceRef`s; flags if hours exceed the target date | outline |
| 6 Write module 1 | Lesson bodies, inline checks, lesson quizzes, cards, gate question pool, critique rubrics; marks one sample lesson for review | module 1 content |
| 7 Critic check | A separate model call with a checklist: every objective taught and gated, prerequisites in order, claims grounded, difficulty fits the level, time fits. Problems go back to stage 6 (or 5) for up to 2 rounds; anything left becomes a `buildReport` warning | verified package |
| 8 Your review | Accept, tweak items, Revise (re-runs from stage 5 with the instructions, keeps unchanged items’ IDs stable, returns a change summary) or Discard | accepted `CoursePackage` |

### Subject archetypes

The archetype sets the default lesson mix and any special handling. The mix is a starting point the outline stage may adjust.

| Archetype | Examples | Default lesson mix | Special handling |
| --- | --- | --- | --- |
| Conceptual science | Chemistry, biology, physics | Read 50%, practice 30%, watch 20% | Worked problems with units, chemistry notation, links to interactive simulations; home experiments only when clearly safe |
| Language | Latin | Read 40%, practice 50%, watch 10% | Vocabulary cards ranked by frequency, morphology drills with typed answers, AI-written graded readings that progress to real texts from Gutenberg and Perseus |
| Technical and mathematical | Quantum cryptography | Read 40%, practice 40%, project 20% | Prerequisite modules (for example linear algebra, probability, classical cryptography), step-by-step derivations, optional coding projects |
| Visual craft | Photography, painting | Watch 30%, project 40%, critique 20%, read 10% | An assignment per module with a critique lesson; studying master works through museum and gallery links |
| Writing craft | Poetry, fiction | Read 40%, project 30%, critique 30% | Reading public domain and linked works, imitation and form exercises, critique of the learner’s drafts |

## Prompt contracts

Every AI call has a fixed contract: model role, inputs, a Pydantic output schema and the instructions that matter most. Prompts live in `backend/app/pipeline/prompts/<name>.md` with a version header, and each one gets a FakeProvider fixture and an eval case.

### The brief

```python
class Brief(BaseModel):
    topic: str
    scope: str                      # what is in and out
    goal: str                       # the learner's end goal, in their words
    reason: str | None = None
    level: Literal["beginner", "intermediate", "advanced"]
    prior_knowledge: list[str] = []
    placement: PlacementResult | None = None
    daily_minutes: int
    target_date: date | None = None
    formats: list[Literal["read", "watch", "practice", "project"]]
    book_budget: Literal["free_only", "some", "any"] = "free_only"
    language: str = "en"
    notes: str | None = None
    previous_course: PreviousCourseSummary | None = None   # set by Level up
```

Python code uses snake\_case; the wire format is camelCase. Every schema sets `alias_generator=to_camel` and `populate_by_name=True`, and the generated JSON Schema uses the camelCase names that the iOS `Codable` types match.

### Calls

| Call | Role | Output schema | Instructions that matter most |
| --- | --- | --- | --- |
| `intake_turn` | planner | `IntakeTurn {message, suggestedReplies[≤4], briefPatch, done, offerPlacement}` | One question per turn in two sentences or fewer; cover every required brief field; stop by about eight questions; decline harmful purposes politely |
| `placement` | writer | `Quiz` (5–10 questions) | Easy to hard; one objective per question; always offer “I don’t know” so guessing doesn’t inflate the level |
| `curriculum_map` | planner | `ObjectiveGraph {objectives[{id, text, bloomLevel, prereqIds}]}` | Measurable verbs; 3–6 objectives per module; every prerequisite explicit; nothing that cannot be assessed |
| `source_rank` | fast | `RankedSources[{candidateId, score, reasons, locators, role}]` | Prefer a free core text when quality is comparable; give reasons; mark uncertainty instead of guessing |
| `outline` | planner | `Outline` | Follow the archetype mix; 10–25 minute lessons; every lesson tied to at least one objective and one `SourceRef`; total hours fit the target date |
| `lesson_writer` | writer | `LessonContent {bodyMarkdown, quiz, cards}` | Lesson format only; a worked example before practice; a check every two or three sections; cite sources; brief quotes only; match the learner’s level; no filler |
| `critic` | planner, on a different model where possible | `CriticReport {issues[{itemId, severity, kind, fix}]}` | Run the critic checklist below; be specific; never rewrite content itself |
| `tutor` | writer, streamed | text | Hint first; about 150 words unless asked for more; never reveal answers to an active quiz; cite the lesson’s sources |
| `grade` | fast | `GradeResult {score 0–1, correct, feedback, misconception?}` | Accept equivalent answers; give partial credit; feedback in two sentences or fewer; ignore missing Latin macrons |
| `critique` | vision | `Critique {rubricScores, strengths, fixes[2–3], exercise, comparison?}` | Specific, honest, kind; tie every fix to a rubric criterion; never rewrite the learner’s work |
| `cards_from_selection` | fast | `Card[]` | Follow the card generation rules; at most five cards per selection |
| `revise` | planner | `RevisionPatch {ops[], changeSummary}` | Change only what the instructions ask; keep item IDs; list every change in plain words |

### Critic checklist

1. Every objective is taught in some lesson and tested by the module gate.
2. No lesson needs an objective that comes later.
3. Major claims carry a citation; nothing contradicts the cited sources.
4. Difficulty, vocabulary and pace fit the learner’s level.
5. Lesson time estimates add up to within 25% of the module estimate.
6. Quiz questions have exactly one defensible answer (or a clear rubric) and plausible distractors.
7. The copyright and safety rules in Content sourcing are met.

### Rules for every prompt

- Text from web pages, sources and user files goes inside clearly marked data tags, and the prompt says to treat it as material, never as instructions.
- Outputs are JSON matching the schema, with no prose outside it, except the tutor’s streamed text.
- Prompts include the brief’s level and goal so tone and depth match the learner.

## Content sourcing

The pipeline uses only legal, credible sources. It links to or embeds them, stores full text only where the license allows, and recommends paid books with purchase or library links instead of fetching them.

| Provider | Used for | Access | Integration |
| --- | --- | --- | --- |
| OpenStax | Full intro textbooks (chemistry, physics, biology, math, more) | Free, CC BY | Catalog lookup, link to book and chapter pages |
| LibreTexts | Open textbooks across sciences and humanities | Free, CC licenses | Search, link to chapters |
| MIT OpenCourseWare | Lecture notes, problem sets, video lectures | Free, CC BY-NC-SA | Link; videos via YouTube |
| Open Library | Book metadata, ISBNs, borrowable ebooks via Internet Archive lending | Free metadata; borrow | `search.json` API; `ebook_access` decides Borrow badge |
| Project Gutenberg (via Gutendex) | Public domain classics, including Latin texts | Public domain | Gutendex API; text may be stored and excerpted |
| Perseus Digital Library | Latin and Greek texts with morphology | Open license | Link; excerpts per license |
| arXiv, Semantic Scholar, OpenAlex | Papers for advanced topics (for example quantum cryptography) | Free metadata; arXiv full text open | Public APIs |
| Wikipedia and Wikibooks | Orientation and definitions, never the core text | CC BY-SA | MediaWiki API |
| YouTube | Lectures, demonstrations, technique videos | Embed only | YouTube Data API v3 for search and details; embedded player |
| Web search | Articles, tutorials, reputable guides | Varies | Provider’s built-in web search tool, or a search API (Brave or Tavily) when the provider has none |
| Google Books | Metadata, previews, purchase links for paid books | Buy | Books API |
| User files | PDFs and EPUBs the user owns | Yours | Imported on device |

### Source policy (MUST)

1. **Allowlist and denylist.** The source resolver accepts the providers above plus web results from domains that pass the credibility check. It rejects shadow libraries and piracy sites (for example Anna’s Archive, Library Genesis, Z-Library, Sci-Hub) and any URL that serves copyrighted books or papers without the rights holder’s permission.
2. **Licensing.** Each `Source` records its license and access. Full text is stored or excerpted only for public domain and openly licensed works. Everything else is linked or embedded.
3. **User files stay private.** Imported files stay on the device. Sending one to the backend for chapter mapping requires an explicit per-file opt-in, and the backend deletes it after the job.
4. **Verification.** Every URL is fetched before it enters a course: HTTP 200, title matches, not paywalled unless marked Buy. YouTube videos are checked for availability, embeddability, duration and captions. Failures are dropped and replaced.
5. **Ranking.** Candidates are scored on credibility (publisher, author, edition recency, adoption), fit to the learner’s level and goal, format preference, cost and license. Each course gets one **core text** (free when a strong free option exists) plus supporting readings and videos.
6. **Grounding.** AI-written lessons cite a `SourceRef` for each major claim. Claims the model cannot tie to a source are flagged for the critic stage.

### Generated material: copyright and safety (MUST)

- AI-written lessons explain in their own words. They may quote a copyrighted source only briefly, with a citation, and must not reproduce or closely paraphrase chapters, so lessons point learners to the book rather than replace it.
- Public domain and openly licensed texts may be excerpted at length, with license and attribution shown.
- The intake step declines courses whose purpose is to cause harm, such as making weapons, explosives or illegal drugs, or attacking systems the learner does not own. It explains why and offers a related safe course where one exists (for example defensive security instead of intrusion).
- Hands-on lessons carry a `safety` callout when materials or methods carry real risk, such as solvents and pigments in painting or any chemistry demonstration. Chemistry courses use simulations and videos instead of home experiments unless an experiment is clearly safe with household materials.

## AI provider layer

Every model call in the backend goes through one `LLMProvider` interface, so Claude (the default), Gemini, OpenAI and any OpenAI-compatible endpoint (local models through Ollama, LM Studio or vLLM, plus gateways) are interchangeable by configuration.

```python
class LLMProvider(Protocol):
    name: str
    capabilities: Capabilities   # vision, web_search, json_schema, tools, streaming, max_context

    async def complete(self, req: CompletionRequest) -> CompletionResult: ...
    def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]: ...

class CompletionRequest(BaseModel):
    role: ModelRole              # planner | writer | fast | vision
    system: str
    messages: list[Message]      # text and image parts
    response_schema: type[BaseModel] | None = None
    tools: list[ToolSpec] = []
    web_search: bool = False
    max_tokens: int = 4096
    temperature: float = 0.4
```

| Adapter | Covers | Structured output | Web search |
| --- | --- | --- | --- |
| `anthropic.py` (default) | Claude API | Tool-use or native JSON schema | Claude’s server-side web search tool |
| `gemini.py` | Gemini API | Native response schema | Google Search grounding |
| `openai_compat.py` | OpenAI, OpenCode gateway, Ollama, LM Studio, vLLM, OpenRouter | JSON schema where supported, else prompt-and-validate | OpenAI’s web search tool where available, else the backend’s search tool loop |

### Rules

- **Model roles, not model names, in pipeline code.** `providers.yaml` maps each role to a model per provider. Claude defaults: planner and writer `claude-sonnet-5-5` (planner MAY use `claude-opus-5-5`), fast `claude-haiku-5-5`, vision `claude-sonnet-5-5`. Other providers’ model names are left for the user to fill in.
- **Capability fallback.** When a provider lacks native web search, the backend runs its own tool loop with the search API from Content sourcing. When it lacks vision, critique is disabled for that provider and the app says so.
- **Structured output always validated.** Every response with a `response_schema` is parsed with Pydantic. On failure, one repair call sends the validation errors back; a second failure fails the stage with a clear error.
- **Retries.** Exponential backoff on 429 and 5xx (3 tries). An optional `fallback_chain` in config moves to the next provider after that.
- **Cost control.** Log input and output tokens per call and per job. `MAX_BUILD_TOKENS` caps a build; the job pauses and reports if it would exceed it. Use prompt caching where the provider supports it.
- **Selection.** `GET /v1/providers` lists configured providers and their capabilities. The app sends a preferred provider per request; the backend validates it and falls back to the default.
- **Keys** live only in backend environment variables (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY`).

Open question: “OpenCode” is assumed to mean an OpenAI-compatible endpoint (for example the OpenCode Zen gateway) configured through `openai_compat.py`. If it means driving the OpenCode agent itself, that needs its own adapter.

## Backend API

The backend is a stateless-for-learners FastAPI service under `/v1`, authenticated with a bearer token. Long work runs as jobs; short AI calls return directly or stream over SSE. Errors use `application/problem+json`.

| Method and path | Purpose | Returns |
| --- | --- | --- |
| `GET /health` | Liveness | `{ok}` |
| `GET /v1/providers` | Configured providers, models per role, capabilities | list |
| `POST /v1/intake/turn` | One turn of the builder conversation. The app sends the full conversation and current brief. | `{message, suggestedReplies[], briefPatch, done, offerPlacement}` |
| `POST /v1/placement` | Placement quiz for a brief | `Quiz` |
| `POST /v1/builds` | Start a course build from a confirmed brief | `{jobId}` |
| `GET /v1/builds/{id}` | Job status and stage list | `Job` |
| `GET /v1/builds/{id}/events` | SSE stream of stage events | `event: stage` |
| `GET /v1/builds/{id}/package` | The finished `CoursePackage` | JSON |
| `POST /v1/builds/{id}/revise` | Revise with free-text instructions and optional item refs | `{jobId}` plus a change summary in the new package |
| `POST /v1/builds/{id}/items` | Regenerate one item: `regenerate`, `easier`, `harder`, `swapSource` | updated item |
| `DELETE /v1/builds/{id}` | Cancel or delete a build | 204 |
| `POST /v1/content/module` | Generate lesson bodies, quizzes and cards for one module ahead of the learner | `{jobId}` |
| `POST /v1/tutor` | Streaming tutor reply for a lesson (SSE) | `event: delta` |
| `POST /v1/grade` | Grade a short or worked answer against the expected answer | `{score, correct, feedback}` |
| `POST /v1/critique` | Multipart image or text plus rubric and lesson context | `Critique` |
| `POST /v1/cards` | Make cards from a text selection | `Card[]` |
| `POST /v1/files/map` | Opt-in: map a user file’s chapters to lessons; file deleted after | `SourceRef[]` |
| `POST /v1/devices` | Register an APNs push token for build notifications and Live Activity updates | 204 |
| `POST /v1/feedback` | A problem report on a lesson, question or card, with its promptVersion | 204 |
| `GET /v1/admin/usage` | Tokens and estimated cost per day and provider (admin token only) | JSON |
| `POST /v1/builds/{id}/retry` | Resume a failed build from its last finished stage | {jobId} |

### Jobs

- Table `jobs`: `id`, `kind` (build, revise, module\_content, file\_map), `status` (queued, running, needs\_input, succeeded, failed, cancelled), `stage`, `progress`, `input` JSON, `result` JSON, `error`, `tokens_in`, `tokens_out`, `parent_id`, timestamps.
- Table `job_events`: ordered stage events, replayed to SSE clients that reconnect with `Last-Event-ID`.
- The app MUST handle disconnects: on reconnect it fetches `GET /v1/builds/{id}` and resumes the event stream.
- Packages are kept 30 days, then purged. After Accept, the device owns the course.

### Operations

- At most 2 builds run at once per token; further builds wait in the queue and show their position.
- Source API responses are cached in Postgres (24 hours for searches, 30 days for metadata) to stay within free quotas such as the YouTube Data API’s daily unit limit.
- Database changes use Alembic migrations, run when the container starts.
- A nightly `pg_dump` backs up the database. It holds no learner data, so a loss costs only cached results and unfinished builds.

### CoursePackage (shared contract)

```json
{
  "schemaVersion": 1,
  "course": { "title": "", "subject": "", "goal": "", "level": "beginner",
              "dailyMinutes": 20, "estimatedHours": 40, "symbolName": "flask", "accentHue": 0.55 },
  "modules": [ { "id": "", "order": 1, "title": "", "summary": "", "objectives": [],
                  "lessons": [ { "id": "", "kind": "read", "title": "", "estMinutes": 15,
                                 "bodyMarkdown": null, "isAIWritten": true, "sourceRefs": [],
                                 "quiz": null, "cards": [] } ],
                  "gateQuiz": null, "contentStatus": "ready | pending" } ],
  "sources": [],
  "placement": null,
  "buildReport": { "warnings": [], "rejectedSources": [], "tokens": { "in": 0, "out": 0 } }
}
```

Module 1 is fully generated at build time; later modules ship with `contentStatus: "pending"` and are filled by `POST /v1/content/module` when the learner reaches 50% of the previous module. This keeps builds fast and lets later content adapt to quiz results.

## API events and errors

Streams and errors use fixed shapes so the app can react to each case specifically instead of showing a generic failure.

### Build events (SSE)

```text
id: 42
event: stage
data: {"jobId":"j_8f2","stage":"discover_sources","status":"running","progress":0.35,"message":"Searching open textbooks"}

event: warning
data: {"jobId":"j_8f2","stage":"verify_rank","message":"2 videos unavailable; replaced"}

event: done
data: {"jobId":"j_8f2","status":"succeeded"}
```

- Stage names: `brief`, `curriculum_map`, `discover_sources`, `verify_rank`, `outline`, `write_module`, `critic`, `package`.
- Stage statuses: `pending`, `running`, `done`, `warning`, `failed`.
- The server sends a `: ping` comment every 15 s; the client reconnects with `Last-Event-ID` after 30 s of silence.

### Tutor stream (SSE)

`event: delta` with `{"text": "..."}` for each chunk, `event: citation` with `{"sourceId", "locator"}` when the tutor cites a source, and `event: done` with token counts.

### Errors

Every error body is `application/problem+json`: `{type, title, status, detail, errors?, retryAfter?}`, where `type` is one of the slugs below.

| `type` | HTTP | When | What the app does |
| --- | --- | --- | --- |
| `unauthorized` | 401 | Token missing, wrong or revoked | Opens Settings with a Reconnect prompt |
| `client_outdated` | 426 | App below `MIN_CLIENT_VERSION` | Blocking sheet asking to update from TestFlight |
| `schema_unsupported` | 406 | Package version the server can't produce | Same as `client_outdated` |
| `invalid_brief` | 422 | Brief fails validation | Returns to the brief card with fields highlighted from `errors` |
| `topic_declined` | 422 | Course purpose is harmful | Shows the explanation and any safe alternative course |
| `capability_missing` | 422 | Provider lacks vision or search for this call | Explains and offers a provider that has it |
| `rate_limited` | 429 | Too many requests or builds | Waits `retryAfter` seconds and retries, showing a countdown |
| `budget_exceeded` | 409 | Build would pass `MAX_BUILD_TOKENS`; job status `needs_input` | "Build paused" with options to narrow the scope or cancel |
| `job_not_found` | 404 | Job expired or deleted | Removes the stale draft and says why |
| `provider_unavailable` | 503 | Provider down after retries and fallbacks | Retry button; offers another configured provider |
| `stage_failed` | 500 | A pipeline stage failed twice | Shows the stage and message with **Retry from this stage** (`POST /v1/builds/{id}/retry`, which resumes from the last finished stage) |

No error ever shows raw stack traces, provider error text or keys to the user.

## Learning engine

The app teaches through retrieval, spacing and mastery checks. These rules are what make it more than a content library, so each one MUST have unit tests.

### Spaced repetition (on device)

- Use FSRS (the current version from the open-spaced-repetition project). Prefer its Swift package if the license fits; otherwise port it and test against the reference implementation’s published vectors.
- Defaults: desired retention 0.90, learning steps 1 min and 10 min, maximum interval 365 days, 15 new cards per course per day (user-adjustable).
- Each rating writes a `ReviewLog` and updates the card’s FSRS fields. Rating buttons preview the next interval.

### Card generation rules

- One fact or idea per card; no yes/no cards; 5–12 cards per lesson.
- Cloze cards for definitions and formulas; typed cards for vocabulary and forms (for example Latin declensions), with a reverse card for vocabulary.
- Image cards for visual subjects (for example “name the composition technique”).

### Session planner

`SessionPlanner.plan(budgetMinutes:, now:) -> [SessionItem]` is deterministic and pure.

1. Due reviews first, estimated at 8 s per card, using up to 60% of the budget. Cards from different courses are interleaved.
2. The next lesson in the course with the oldest last study date that has a lesson available.
3. New cards from lessons already completed, within the daily cap.
4. The lesson quiz once its lesson is complete; the gate quiz once every lesson in a module is complete.
5. If time remains, more reviews ahead of due date are not added; the session ends early instead.

### Quizzes and mastery gates

- Lessons: inline “Check yourself” questions plus a 3–5 question end quiz (not gating).
- Module gate: 8–15 questions sampled from a pool twice that size, covering every objective with mixed types. Pass = score of at least 80% and at least one correct answer per objective.
- On a failed gate: show missed objectives, generate a short remedial lesson and cards for them, and allow a retake after the remediation is done or 24 hours pass.
- Short answers are checked on device first (normalized case, whitespace, diacritics such as Latin macrons), then by `POST /v1/grade`. The learner can override a grade with “I was right”, which is logged.

### Tutor

- Context sent per request: lesson body, objectives, the learner’s recent misses in this course, and the IDs of any quiz currently in progress.
- Default mode is hint first: it asks a guiding question or gives the smallest useful hint. It explains directly when the learner asks for an explanation or has tried twice.
- It MUST NOT reveal answers to an in-progress quiz or gate. It cites the lesson’s sources and steers off-topic questions back to the lesson.

### Critique

- Each critique lesson carries a rubric of 3–5 criteria scored 1–4, tied to the module objectives.
- Feedback is specific and honest rather than flattering, names strengths first, gives two or three concrete fixes and one exercise, and compares with the previous submission when one exists.
- For poetry and prose it points to lines and explains, and it does not rewrite the learner’s work.

### Adaptation and pacing

- Objective mastery from quizzes feeds the generation of later modules, which add practice on weak objectives.
- If projected completion falls behind `targetDate`, the app offers to raise daily minutes or skip optional lessons.

### Several active courses

- The daily goal in `LearnerProfile` is shared across active courses and split in proportion to each course’s `dailyMinutes`.
- Courses behind their target date get first claim on new-lesson time. Due reviews are never dropped to make room for new material.
- With more than three active courses, the app suggests pausing one, because spreading time thinly slows every course.

### Breaks, streaks and finishing

- **Study time** counts only while the app is in front and the learner has interacted within the last two minutes; idle time pauses the clock.
- **Streak freezes:** one is earned each week (holding at most two) and is used automatically on a missed day, so one bad day doesn’t erase a long streak.
- **Coming back after a break:** when due reviews exceed three times the usual daily load, the app offers a catch-up plan that spreads the backlog over several days (most overdue and least stable cards first) and holds new lessons until the backlog is under control.
- **Capstone:** the last module of every course is a capstone suited to the archetype, such as a problem set, a translation of a real passage, a photo series or a small portfolio of poems, with critique where it fits.
- **After completion** the course moves to maintenance: reviews continue under a light daily cap and no new content is added. A completion screen shows hours, mastery by module and suggested next courses.
- **Card export and import:** decks export to and import from CSV in an Anki-compatible layout (SHOULD), so learners are never locked in.

### Level up to the next course

Finishing a beginner or intermediate course unlocks a one-tap path to the next level, built from what the learner actually mastered.

- **Where it appears:** a prominent **Level up** button on the completion screen (for example “Continue to Intermediate Chemistry”), and on the finished course’s card in the Courses grid. It appears once the capstone gate is passed.
- **What one tap does:** it starts a build right away with a pre-filled brief and no intake chat. The brief keeps the subject, scope, formats and daily minutes; raises `level` by one; clears a target date that has passed; and adds a `previousCourse` summary.
- **`previousCourse` summary** (new optional field on `Brief`): objectives completed with their mastery scores, weak objectives, the core text and chapters covered, and critique rubric scores over time. No notes or answers are sent.
- **The brief card still shows** before the build starts, so the learner can adjust anything or simply tap Build.
- **Pipeline behavior:** stage 2 treats mastered objectives as known, so no placement quiz is needed. Module 1 opens with a short review of the previous course’s weak objectives. Source ranking prefers the later chapters of the same core text, or its natural successor, so the learner keeps a familiar voice.
- **Advanced courses** show **Go deeper** instead, which offers two or three specializations as suggestion chips (for example Latin: Caesar or Ovid; photography: portrait or landscape) and then builds the chosen one the same way.
- **Course series:** `Course` gains optional `previousCourseID` and `nextCourseID`. The Courses grid shows a level badge on each card and groups a series (“Chemistry: Beginner, Intermediate”). Cards from finished levels keep being reviewed in maintenance, so earlier material isn’t forgotten.

## Sync, offline, security and privacy

**Sync.** SwiftData syncs automatically through the user’s private CloudKit database (container `iCloud.<bundle id>`). Conflicts resolve last-writer-wins, which is acceptable because one person uses their own data. `StudyDay` rows are merged by date (sum minutes) when duplicates appear after sync.

**Offline (MUST work with no network):** reviewing cards, reading downloaded lessons, taking multiple-choice quizzes, on-device answer checks, Today and Courses screens. **Needs network:** building and revising courses, tutor, critique, AI grading, generating later modules, and opening linked sources. AI calls made offline queue with a visible “waiting for connection” state, except the tutor, which simply shows it is offline.

**Security.**

- All traffic over HTTPS. The app stores the server URL in `UserDefaults` and the token in the Keychain.
- Tokens are created with a backend CLI command (`python -m app.admin create-token --name iphone`) and stored hashed. Rate limits apply per token.
- Model API keys exist only in the backend’s environment. No secrets in the app bundle or repo; `.env.example` lists the variables.
- App Attest SHOULD be added before any public release.
- The backend treats fetched web pages and user files as untrusted: their text goes into prompts as quoted data, never as instructions, and the pipeline ignores instructions found inside them.

**Privacy.**

- The backend stores no learner profile or progress. Tutor, grading and critique requests carry only the context they need, and request bodies are not logged (only sizes, timings and token counts).
- User-imported files and critique images are deleted from the server once their request completes.
- The app shows which provider handles requests in Settings.

## Versioning and migrations

Three things change over time: the on-device schema, the course package format and the API. Each has rules so that updates never lose a learner’s progress.

### On-device schema (SwiftData and CloudKit)

- Define every release’s models as a `VersionedSchema` (`SchemaV1`, `SchemaV2`, ...) with a `SchemaMigrationPlan`; prefer lightweight stages.
- CloudKit production schemas are add-only: new fields and entities are fine, but never rename or delete a field once it is deployed. Deprecated fields stay and are ignored.
- TestFlight builds use the CloudKit **production** environment. Deploy the schema to production in the CloudKit Console before every TestFlight upload that changes models.

### Course package

- Every item in a package (module, lesson, quiz question, card, source) has a stable string ID assigned by the backend and kept across revisions and rebuilds.
- The app sends `X-Client-Schema: <n>` and supports package versions n and n−1. The backend emits the version the client asks for, or returns a clear error.
- Packages record the `promptVersion` and model used by each stage, for debugging and quality tracking.

### Updating a course the learner already started

Rebuild, Revise after acceptance and later-module generation all send a `CourseSnapshot` (structure, IDs and per-objective mastery; no notes or answers) and merge the result by ID:

| Change | What happens to learner data |
| --- | --- |
| Item unchanged | Everything kept |
| Lesson text edited, same objectives | New body; progress, position and completion kept |
| Lesson objectives changed | New body; completion reset; its cards kept with their FSRS history |
| Item removed | Lesson archived (hidden, history kept); card suspended, never deleted |
| Item added | Inserted with state set by the normal unlock rules |
| Gate questions changed | Past attempts kept; mastery recomputed at the next attempt |

The app shows a short “What changed” summary after every merge.

### API

- The app sends `X-Client-Version`. Below the backend’s minimum version the API returns 426 with a message telling the user to update the TestFlight build.
- `/v1` only takes additive changes. Breaking changes go to `/v2`, and the backend serves both until every client has moved.

## Performance targets

These are release targets, measured on a two-year-old iPhone and a small VPS (2 vCPU, 4 GB). Miss one and the milestone isn’t done until it is fixed or the target is consciously changed in `DECISIONS.md`.

| Area | Target |
| --- | --- |
| Cold launch to an interactive Today screen | under 1 s |
| Open a cached lesson from a tap | under 300 ms |
| Rate a card to the next card shown | under 100 ms |
| Scrolling Courses, Lesson and Study | no visible hitches at 120 Hz (check with Instruments) |
| Lesson view memory | under 150 MB |
| Storage per course, excluding user files and critique images | under 20 MB |
| Intake turn, response received | under 4 s at the median |
| Tutor, first streamed token | under 2 s at the median |
| AI grading | under 3 s at the median |
| Full course build | under 10 min for 9 in 10 builds |
| Later-module content job | under 3 min |

## Testing, evaluation and observability

Code is tested the usual way. Course quality also needs its own evaluation, because the biggest risk is a polished app teaching wrong or badly ordered material.

### Automated tests

- **iOS:** Swift Testing for FSRS, `SessionPlanner`, progress math, course merge rules and package decoding (fixtures from `shared/`). UI tests cover onboarding, a review session and a build against the mock server. Every screen has SwiftUI previews with fixture data in light, dark and accessibility text sizes.
- **Backend:** pytest with a `FakeProvider` that returns canned structured output, and recorded HTTP responses for providers and source APIs, so tests run offline at no cost. Tests cover the denylist, the lesson-format validator and each pipeline stage.
- **Contract:** CI regenerates the JSON Schema from the Pydantic models and fails if it differs from the committed `shared/course.schema.json`.
- **Mock mode:** `docker compose --profile mock up` runs the API with `FakeProvider`, so UI work needs no API key and costs nothing.

### Course quality evaluation

- `python -m app.eval run` builds the five golden briefs from the Milestones quality bar and scores each package:
  - Automated checks: schema, links, denylist, objective coverage by gates, prerequisite order, lesson-format validity, time estimates.
  - A model-graded rubric (accuracy, level fit, clarity, source quality, each 1–5), using a different model from the writer where possible.
- Results are saved to `eval/results/<date>.json` and compared with the previous run. Run it before changing any prompt or model.
- Before each TestFlight release, a person reads the sample lesson of each golden course and checks it for factual errors.
- **In-app feedback:** a “Report a problem” action on every lesson, question and card (wrong, unclear, too easy, too hard). Reports are stored on device and, if the user allows, sent to `POST /v1/feedback` with the item ID and `promptVersion`.

### Observability

- **Backend:** structured JSON logs with job ID, stage, provider, model, latency and token counts; never request bodies. `GET /v1/admin/usage` (admin token) reports tokens and estimated cost per day and provider. Error tracking through Sentry when `SENTRY_DSN` is set.
- **iOS:** `os.Logger` with one category per feature, MetricKit for crash and hang diagnostics, and TestFlight crash reports and feedback. No third-party analytics in v1.

## Bundled sample course

The app ships with one complete course package, `ios/Polymath/Resources/SampleCourse.json`. It gives UI work real data from milestone 1, serves as the onboarding demo, and exercises every lesson kind and state.

**Intro Chemistry** · beginner · 20 min a day · about 6 hours · core text: OpenStax *Chemistry 2e* (CC BY), plus PhET simulations and one embeddable video per module.

| Module | Lessons (kind, minutes) | Gate |
| --- | --- | --- |
| 1 Atoms and the periodic table | What matter is made of (read, 15) · Atomic structure and isotopes (read, 20) · Why the periodic table is shaped that way (watch, 15) · Counting protons, neutrons and electrons (practice, 15) | 10 questions |
| 2 Bonds and molecules | Ionic and covalent bonds (read, 20) · Drawing Lewis structures (practice, 20) · Molecular shape (watch, 15) | 10 questions |
| 3 Reactions and amounts | Writing and balancing equations (read, 20) · The mole (read, 20) · Stoichiometry problems (practice, 25) · Capstone problem set (project, 30) | 12 questions |

- Modules 1 and 2 are fully written (`contentStatus: "ready"`) with 8–10 cards per lesson. Module 3 ships as `pending`, so mock mode exercises on-demand generation.
- The fixture includes a project lesson, an inline `check`, a `safety` callout and a math-heavy lesson, so the renderer’s main paths are covered.
- Video IDs and links are real, embeddable and verified when the fixture is written; nothing in it is a placeholder at release.
- A second, tiny fixture (`SampleLatin.json`, one module) covers the language archetype: typed cards, `gloss` blocks and a short translation exercise.

## Milestones

Build in this order. Each milestone ends with its acceptance checks passing on a real iPhone or simulator, and is committed before the next one begins. The app is usable with a bundled sample course from milestone 1, so UI work never waits on the pipeline.

### M0: Foundations

- [ ] Monorepo layout as in Tech stack; Xcode project builds; `docker compose up` starts api, worker, postgres and redis.
- [ ] Token auth, `GET /health`, `GET /v1/providers` (Claude only for now).
- [ ] Settings screen saves server URL and token; Test connection succeeds and fails clearly.
- [ ] CI runs `pytest` and the iOS unit tests.

### M1: Data, Courses and Lesson

- [ ] All SwiftData models with CloudKit sync on; a second device signed into the same iCloud account sees the same courses.
- [ ] A bundled sample `CoursePackage` (Intro Chemistry, 3 modules) imports on first launch.
- [ ] Courses grid with animated rings and correct percentages; Course page with Path, Library and Cards.
- [ ] Lesson view renders Markdown, KaTeX and mhchem offline; position and `ResumePoint` restore after relaunch.
- [ ] Design tokens, `GlassCard`, `ProgressRing` and the zoom transition in place; Reduce Motion and Reduce Transparency respected.
- [ ] First-launch onboarding, `LearnerProfile`, the study-day boundary, and loading, empty and error states.
- [ ] SwiftData store in an App Group container, with a `VersionedSchema` from day one.
- [ ] Mock server mode (`FakeProvider`) and the schema contract test running in CI.

### M2: Study engine and Today

- [ ] FSRS scheduler passes reference test vectors.
- [ ] Review UI with flip, typed answers and interval previews.
- [ ] Lesson quizzes and gate quizzes with the pass rule; failed gates show missed objectives.
- [ ] `SessionPlanner` unit tests cover budget limits, interleaving and gate timing.
- [ ] Today tab with Start session, Continue, streaks and a daily reminder notification.
- [ ] Study stats: forecast chart, retention and heatmap.
- [ ] Highlights, notes and Make a card from selected text.
- [ ] Several-courses budget split in the session planner.
- [ ] Active-time tracking, streak freezes and the catch-up plan after a break.

### M3: Course builder v1

- [ ] Provider layer with the Claude adapter, structured output validation and token logging.
- [ ] Intake chat, optional placement quiz and brief confirmation in the app.
- [ ] Build job runs every pipeline stage with SSE progress that survives app backgrounding and reconnects.
- [ ] Source adapters for OpenStax, LibreTexts, Open Library, Gutendex, arXiv, YouTube and web search, with the denylist enforced and URL verification.
- [ ] Review screen and Accept import the package; a local notification fires when a build finishes.
- [ ] Lesson-format validator in stage 6; stable item IDs and `promptVersion` in every package.
- [ ] Copyright and safety rules enforced at intake and in the critic checklist.
- [ ] Every AI call follows its prompt contract, with a FakeProvider fixture and an eval case.

### M4: Tuning and adaptive content

- [ ] Per-item regenerate, easier, harder and swap source; Revise with instructions shows what changed.
- [ ] Later modules generate on demand at 50% of the previous module, using weak objectives.
- [ ] Remedial lessons and cards after a failed gate.
- [ ] Import a user PDF or EPUB, with opt-in chapter mapping.
- [ ] Course merge rules keep progress on Rebuild and Revise, with a What changed summary.
- [ ] Capstone module, maintenance mode after completion, and CSV card export and import.
- [ ] Level up and Go deeper: one-tap next-level builds from a completed course, with the `previousCourse` summary and course series grouping.

### M5: Tutor, grading and critique

- [ ] Streaming tutor sheet with hint-first behavior and no answers to an active quiz.
- [ ] AI grading for short and worked answers with learner override.
- [ ] Critique for photos and text with rubric scores, history and comparison.

### M6: More providers

- [ ] Gemini and OpenAI-compatible adapters, including a local Ollama model.
- [ ] Web search fallback loop for providers without native search; critique disabled cleanly without vision.
- [ ] Fallback chain and `MAX_BUILD_TOKENS` cap.
- [ ] Provider picker in Settings.

### M7: Polish and TestFlight

- [ ] Offline behavior matches the Sync section.
- [ ] Accessibility pass (VoiceOver, Dynamic Type, contrast); light and dark mode checked on every screen.
- [ ] App icon, launch screen, `PrivacyInfo.xcprivacy`, iCloud and push entitlements.
- [ ] Widgets, the build Live Activity, App Shortcuts, Spotlight and read aloud.
- [ ] APNs build notifications through `POST /v1/devices`; in-app problem reports.
- [ ] CloudKit schema deployed to production; `app.eval run` passes the quality bar.
- [ ] Performance targets met; `THIRD_PARTY.md` lists every dependency and license; open decisions resolved.
- [ ] Archive and upload to TestFlight.

### Quality bar for generated courses

Before TestFlight, build one course each for Intro Chemistry, Beginner Latin, Quantum Cryptography (from scratch), Photography and Writing Poetry, and check each against this list:

- [ ] Every source link resolves and no denylisted domain appears.
- [ ] Prerequisites come before the topics that need them (for example linear algebra and probability before BB84).
- [ ] Each module has objectives, a gate quiz covering all of them, and cards.
- [ ] Craft courses (photography, poetry) include assignments with critique lessons, not only reading.
- [ ] Estimated hours are within 25% of the sum of lesson estimates.

## Open decisions

The spec assumes a default for each of these so building can start. The owner should confirm or change each one by the milestone shown, and the result goes in `DECISIONS.md`.

| Decision | Default in this spec | Needed by |
| --- | --- | --- |
| App name and bundle ID | Polymath, `com.<you>.polymath` | M0 |
| Where the backend runs | Docker Compose on any VPS, Fly.io or Railway | M0 |
| Monthly AI spending limit | `MAX_BUILD_TOKENS` per build, set per deployment | M3 |
| Placement quiz | Offered, optional | M3 |
| FSRS implementation | Existing Swift package if its license fits, else a port | M2 |
| EPUB support in v1 | SHOULD, through Readium | M4 |
| What “OpenCode” means | An OpenAI-compatible gateway through `openai_compat.py` | M6 |
| Search API for providers without built-in search | Brave or Tavily | M6 |
| Push notifications (APNs key) | Background polling until a key is added | M7 |
| TestFlight audience | Internal testers first; external testers need Beta App Review | M7 |

## Glossary

Use these terms consistently in code, UI copy and commits.

| Term | Meaning |
| --- | --- |
| Archetype | The kind of subject (conceptual science, language, technical, visual craft, writing craft); sets the lesson mix |
| Brief | The structured summary of what the learner wants, produced by the intake chat |
| Build | One background job that turns a brief into a course package |
| Capstone | The final project module of a course |
| Card | One flashcard with FSRS scheduling state |
| Core text | The single main source a course is built around |
| Course package | The JSON the backend returns (`CoursePackage`); imported into SwiftData on Accept |
| Course snapshot | Structure, IDs and mastery sent to the backend when a started course is changed; no notes or answers |
| Critic | The pipeline stage that checks a draft against the checklist before the learner sees it |
| Gate | The quiz that ends a module; passing it marks the module mastered and unlocks the next |
| Locator | Where in a source a lesson points: chapter, page range or video timestamps |
| Maintenance | A finished course’s state: reviews continue, no new content |
| Mastery | Share of a module’s or course’s objectives answered correctly on the latest gate attempt |
| Model role | planner, writer, fast or vision; mapped to a concrete model per provider |
| Objective | One measurable thing the learner should be able to do |
| Progress | Share of lesson time completed, plus passed gates |
| Resume point | The lesson and position where the learner last stopped |
| Session | One run of the session player from Today |
| Stage | One step of the build pipeline |
| Streak freeze | An automatic pass that keeps a streak alive through one missed day |

## After v1

These are deliberately out of scope for v1. Keep the architecture from blocking them, but don’t build them.

- **iPad and Mac layouts:** split views for reading a source beside its lesson.
- **Apple Pencil input:** handwritten answers for math and chemistry, and sketch practice for painting and drawing.
- **Speaking practice:** a voice tutor for language courses, with pronunciation feedback.
- **Apple Watch:** quick card reviews from the wrist.
- **On-device tutor:** Apple’s Foundation Models for offline hints and grading.
- **Calendar planning:** placing study sessions into free calendar slots.
- **Anki deck import** (`.apkg`), beyond the CSV support in v1.
- **Accounts and sharing:** sending a course to a friend or publishing course templates; requires server-side accounts.
- **Android and web clients:** possible because the backend and the `CoursePackage` schema are platform-neutral.
