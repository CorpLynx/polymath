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
