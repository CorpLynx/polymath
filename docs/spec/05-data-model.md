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
