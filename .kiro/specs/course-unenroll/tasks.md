# Implementation plan: Unenroll from a course

Phases 1 and 2 are the feature; phase 3 needs `POST /v1/feedback` (M7). Tasks that touch
downloads, edit jobs, later-module jobs or the sensitive-data guard apply once those features
exist. iOS checks run with `scripts/ios-test.sh`; backend checks on dev-vm with
`scripts/check-backend.sh`. Record choices in `DECISIONS.md`.

---

## Phase 1: Model and store

- [ ] 1. Data
- [ ] 1.1 `SchemaV2` fields on `Course` (`unenrolledAt`, `unenrollReasonRaw`, `unenrollNote`,
  `keepsReviews`) and the new `FeedbackReason` values; CloudKit production schema deployed before
  the TestFlight upload
  - _Requirements: 1.6, 3.7, 4.1_
- [ ] 1.2 Unknown `statusRaw` decodes as `.archived` instead of `.active`, with a test
  - _Requirements: 2.8_
- [ ] 1.3 `isUnenrolled`; `Store.unenroll`, `undoUnenroll`, `reenroll`, `setKeepsReviews`,
  `archiveUnenrolled`; unit tests from active and paused
  - _Requirements: 1.5, 1.6, 4.4, 5.2, 5.4, 5.5_

- [ ] 2. Effects
- [ ] 2.1 Kept-review cards in `studySnapshot()` (only `reps > 0`, no lessons or new cards); unit
  tests
  - _Requirements: 2.1, 4.2, 4.3_
- [ ] 2.2 `EnrollmentEffects` observer for local and synced changes: stop jobs after the Undo
  window (task 5), Spotlight, notifications, widgets
  - _Requirements: 2.1, 2.4, 2.6, 2.8_
- [ ] 2.3 Check the budget split and the "more than three courses" suggestion leave the course out
  (tests)
  - _Requirements: 2.2, 2.3_
- [ ] 2.4 Download removal on the unenrolling device; "Unenrolled" label in Settings' downloads
  list
  - _Requirements: 2.5_

## Phase 2: Screens

- [ ] 3. Unenroll flow
- [ ] 3.1 `UnenrollSheet` with explanation, reason chips, note field (500 characters, sensitive-data
  guard), kept-reviews toggle with card count, download toggle, primary Unenroll
  - _Requirements: 1.2, 1.3, 3.1, 3.2, 4.1_
- [ ] 3.2 Alternatives by reason; Rebuild at a level through a shared brief builder with Level up;
  lower minutes; Revise (hidden until M4)
  - _Requirements: 3.3, 3.4, 3.5, 3.6_
- [ ] 3.3 Menu entries on the course card and Course page for each status
  - _Requirements: 1.1, 4.4, 5.1, 5.5_
- [ ] 3.4 Unenrolled section in Courses, collapsed by default; Archived section excludes it
  - _Requirements: 1.4_
- [ ] 3.5 Undo banner (5 seconds)
  - _Requirements: 1.5_
- [ ] 3.6 Read-only Course page with a Re-enroll banner; catch-up plan after re-enroll
  - _Requirements: 5.1, 5.3_
- [ ] 3.7 Stats keep the course's past minutes (test)
  - _Requirements: 2.7_
- [ ] 3.8 UI tests: two-tap unenroll, Undo, gone from Today and reviews, re-enroll restores
  progress, alternative per reason
  - _Requirements: 1.3, 1.5, 2.1, 3.3, 5.2_

## Phase 3: Reports (with M7 feedback)

- [ ] 4. Feedback
- [ ] 4.1 Course reports created on unenroll, sent only when reports are allowed, with archetype,
  level and outline `promptVersion`
  - _Requirements: 3.7_
- [ ] 4.2 `POST /v1/feedback` accepts course reports; `feedback_reports` fields; 1-year purge
  - _Requirements: 6.2_
- [ ] 4.3 Admin report by reason, archetype, level, prompt version and week, counts only;
  duplicate guard per user and course
  - _Requirements: 6.1, 6.3_

## Phase 4: Cost

- [ ] 5. Jobs of unenrolled courses
- [ ] 5.1 `POST /v1/builds/{id}/pause` with reason `course_unenrolled`, checked between stages; a
  running job in `package` finishes
  - _Requirements: 7.3_
- [ ] 5.2 App: wait for the Undo window, then cancel queued jobs and pause running ones; store a
  finished result with the course
  - _Requirements: 7.1, 7.2, 7.3_
- [ ] 5.3 With build-cost-reduction task 8: cancel the course's batch and keep its finished results
  - _Requirements: 7.4_
- [ ] 5.4 Re-enroll resumes paused jobs with `retry`; no new later-module job before the 50% trigger;
  paused jobs purged after `PACKAGE_RETENTION_DAYS`
  - _Requirements: 7.5, 7.6_
- [ ] 5.5 `module1Finished` in course reports
  - _Requirements: 7.7_
