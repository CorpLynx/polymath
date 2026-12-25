# Design: Unenroll from a course

## Overview

Unenroll is mostly an iOS change. A course gets an unenroll date and the learner's choices; the
planner, Today, notifications, widgets and Spotlight leave it out; the Courses grid shows it in its
own section. The backend only receives an optional feedback report and, when a job for the course
is running, a cancel request.

## Design decisions

### D1: Store unenrolled as `archived` with an unenroll date, not as a new status

Options considered:

| Option | For | Against |
| --- | --- | --- |
| A new `CourseStatus.unenrolled` | Clear in code | Older builds on the learner's other devices break: `ModelAccessors.swift` decodes an unknown `statusRaw` as `.active`, so an old device shows the course as Active, and any status change made there writes `active` back over `unenrolled` through sync |
| `archived` plus `unenrolledAt` (chosen) | Older builds already treat archived courses correctly: hidden, out of the planner, and Unarchive returns them to their previous status, which is what Re-enroll does | Code must check `unenrolledAt` to tell unenrolled from archived |

The existing state machine (`CourseLifecycle`) needs no new transitions: unenroll is
`active → archived` or `paused → archived`, and re-enroll is `unarchived()` followed by
`paused → active` when the course was paused. Every allowed and forbidden pair stays tested as it
is.

Unknown `statusRaw` decoding as `.active` is worth fixing on its own: change the fallback to
`.archived` so any status added later fails safe on older builds. That fix ships in the same
release.

### D2: Kept reviews are a flag on the course, applied in the snapshot

The planner works on a `StudySnapshot` built by `Store.studySnapshot()`, which only reads
`activeCourses()`. Kept reviews add one more input: cards from unenrolled courses with
`keepsReviews == true` and `reps > 0`, with no lessons, quizzes or new cards. `SessionPlanner`
stays pure and unchanged apart from receiving those cards in its review list. Older builds won't
show kept reviews; they simply leave the course out, which is the safe direction.

### D3: The alternative is one secondary button, chosen by the reason

The sheet exists to let people leave. Showing one alternative only for reasons that a different
course would actually fix (level, time, scope) helps those learners without slowing the others.
There is no confirmation dialog, because Undo covers mistakes and nothing is deleted.

### D4: Reasons travel as feedback reports

`FeedbackReport` already has `itemID`, `itemKind`, `reasonRaw`, `text` and `promptVersion`, and the
v1 spec already sends reports to `POST /v1/feedback` when the learner allows it. Unenroll reports
use `itemKind = "course"` and new reason values, so no new upload path or setting is needed. The
backend endpoint doesn't exist yet (M7). Until it does, reports wait on the device with
`sentAt == nil`, as other reports will.

## iOS

### Model (`SchemaV2`, add-only)

| Model | New fields |
| --- | --- |
| `Course` | `unenrolledAt: Date?`, `unenrollReasonRaw: String?`, `unenrollNote: String?`, `keepsReviews: Bool = false` |

`FeedbackReason` gains `notInterested`, `notForMe`, `tooMuchTime`, `notExpected`,
`contentProblems`, `other`. The existing `tooEasy` and `tooHard` are reused.

Accessors in `ModelAccessors.swift`:

```swift
extension Course {
    var isUnenrolled: Bool { status == .archived && unenrolledAt != nil }
}
```

### Store operations (`Store.swift`)

```swift
func unenroll(_ course: Course, reason: UnenrollReason?, note: String?, keepReviews: Bool) throws -> UnenrollUndo
func undoUnenroll(_ undo: UnenrollUndo) throws          // restores status, clears the fields
func reenroll(_ course: Course) throws                   // unarchive, then active
func setKeepsReviews(_ course: Course, _ on: Bool)
func archiveUnenrolled(_ course: Course)                 // clears unenrolledAt, stays archived
```

`unenroll` writes the fields and the status in one save, then posts a `CourseEnrollmentChanged`
notification. One observer, `EnrollmentEffects`, handles the side effects so they also run when the
change arrives by sync (`NSPersistentStoreRemoteChange`):

- once the Undo window closes, stop jobs for the course (job IDs started on this device, from the
  list in `UserDefaults`): cancel queued ones, pause running ones (see Cost below),
- remove Spotlight items for the course and its lessons,
- remove pending notifications that name it and call `NotificationScheduling.reschedule`,
- `WidgetCenter.shared.reloadAllTimelines()`,
- remove the download on the device where the learner unenrolled, when they left that toggle on.
  Other devices keep their downloads, because the learner wasn't asked there; Settings' downloads
  list marks them "Unenrolled" so they're easy to remove.

### Planner and Today

- `Store.studySnapshot()` adds kept-review cards (D2). Courses in the Today rows, Continue card and
  budget split still come from `activeCourses()`, so they drop out without changes.
- `allQuizzes()` currently includes active and completed courses; it already leaves archived
  courses out, so unenrolled courses' quizzes disappear from the Study tab's quiz list.
- Card browser and stats keep showing the course's history (stats read `StudyDay` and
  `ReviewLog`, which unenroll doesn't touch).

### Screens

- `UnenrollSheet`: title, explanation, reason chips (`ChipPicker`), optional note with
  `.sensitiveDataGuard` when the security spec lands, kept-reviews toggle with the card count,
  download removal toggle, primary **Unenroll**, and the one alternative from the reason table.
- `CoursesView`: new section `Unenrolled` (`isUnenrolled`), collapsed by default. The Archived
  section filters `isUnenrolled` out.
- `CourseCard` menu: **Unenroll…** for active and paused. For unenrolled courses: **Re-enroll**,
  **Keep reviewing** toggle, **Archive**, **Delete…**.
- Course page for an unenrolled course: a banner with **Re-enroll**; quizzes, Mark complete and
  card review are disabled; reading works.
- Undo banner: a 5-second overlay in `RootTabView` holding the `UnenrollUndo` value.

### Alternatives

- **Rebuild at a level:** `RebuildBriefBuilder.brief(from:level:)` reuses the Level up brief code
  (`PreviousCourseSummary`) with the target level set either way, then opens the brief card.
  The course is unenrolled first, so the new build doesn't compete with it.
- **Lower minutes:** sets `dailyMinutes` and dismisses.
- **Revise:** opens the Revise flow for the course. Revise after acceptance arrives in M4; until
  then this alternative is hidden.

## Backend

- `POST /v1/feedback` (when built in M7) accepts `itemKind: "course"` with the new reasons and
  `archetype`, `level` and `promptVersion` fields. Text passes the sensitive-data guard.
- Table `feedback_reports` gains those fields; a cron deletes course reports older than 1 year.
- With accounts, a unique index on `(user_id, item_id, item_kind)` for course reports stops
  duplicates; the admin report groups by reason, archetype, level, prompt version and week, and
  shows only counts.

## Cost

Unenroll adds no model calls. What it changes is what happens to jobs already spending tokens:

| Job state at unenroll | Action | Why |
| --- | --- | --- |
| Queued | Cancel | Nothing spent yet |
| Running, before `package` | Pause at the next stage boundary (`needs_input`, `course_unenrolled`) | Finished stages and calls stay saved for a re-enroll |
| Running, in `package` | Let it finish and store the result | All the tokens are already spent |
| Waiting on a Message Batch | Cancel the batch, keep its finished results | Finished requests are billed anyway |

- `POST /v1/builds/{id}/pause` is new. It sets a flag the runner checks between stages (the same
  place it checks for cancellation), then moves the job to `needs_input` with reason
  `course_unenrolled`. Running → `needs_input` is already an allowed transition (over budget), so
  the state machine doesn't change.
- Re-enroll calls `POST /v1/builds/{id}/retry` for each paused job of the course. The retry resumes
  from saved stage outputs and saved calls, so the learner gets the module without paying for it
  twice.
- The feedback report gains `module1Finished: Bool`. The build-cost-reduction spec uses it to count
  module 1 content written for courses that were left early.

## Testing

- **Unit (PolymathCore):** unenroll, undo and re-enroll from active and from paused restore the
  exact previous state; `isUnenrolled` vs plain archived; unknown status decodes as archived;
  snapshot with kept reviews includes only cards with `reps > 0` and no lessons or new cards;
  rebuild brief at lower and higher levels; minutes alternative halves with a floor of 5.
- **UI (mock):** unenroll from the context menu in two taps; Undo; course gone from Today and the
  review queue; Unenrolled section; re-enroll returns it to Active with its progress ring
  unchanged; each reason shows the right alternative or none.
- **Backend:** feedback validation for course reports, retention purge, admin counts.

## Open decisions

| Decision | Default here |
| --- | --- |
| Kept reviews toggle default | Off |
| Undo window | 5 seconds |
| Send the reason text, or only the category | Both, when the learner allows reports |
| Offer Unenroll on completed courses | No; Archive covers it |
| Running jobs at unenroll | Paused, resumed on re-enroll; purged after 30 days |
