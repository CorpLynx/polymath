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
