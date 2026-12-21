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
