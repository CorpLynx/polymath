# Requirements: Unenroll from a course

## Introduction

A learner who has accepted a course can pause it, archive it or delete it today (the course card's
context menu in `CourseCard.swift`). None of these says "I'm not doing this course any more":

- **Pause** keeps the course in the Active section and is meant to be temporary.
- **Archive** hides the course, but it's the same action used for a finished course, so it records
  nothing about why the learner stopped.
- **Delete** removes the learner's history, which most people who lose interest don't want.

This spec adds **Unenroll**: one clear action that stops a course, takes it out of everything
that asks for the learner's time, keeps their history so they can come back, and optionally
records why they left. When the reason points to a fixable problem (too hard, too easy, wrong
scope, too much time), the app offers one alternative, without making leaving harder.

### Scope

- In scope: active and paused courses.
- Out of scope: drafts (they already have Discard), and completed courses (they're finished;
  Archive already stops their maintenance reviews).
- Some actions touch features from other specs that may not exist yet: later-module jobs (M4),
  downloads and edit jobs (`accounts-offline-and-reading`), and free-text scanning
  (`pipeline-prompt-security`). Each requirement that depends on one applies once that feature
  exists.

### Terminology

- **Unenrolled course:** a course the learner has stopped. Stored as an archived course with an
  unenroll date (see design D1).
- **Kept reviews:** cards from an unenrolled course that the learner chose to keep reviewing.
- **Re-enroll:** return an unenrolled course to Active with its progress intact.

---

## Requirement 1: Unenroll from a course

**User story:** As a learner who has lost interest in a course, I want to unenroll in a couple of
taps, so that it stops asking for my time.

### Acceptance criteria

1. The course card's context menu and the Course page's menu SHALL offer **Unenroll…** for active
   and paused courses, and SHALL NOT offer it for drafts, completed courses or archived courses.
2. Unenroll SHALL open a sheet with: the course title, what will happen ("It leaves Today, your
   reminders and your review queue. Your progress is kept, so you can come back."), an optional
   reason (Requirement 3), the kept-reviews choice (Requirement 4), and an **Unenroll** button.
3. The **Unenroll** button SHALL be the sheet's primary action. Unenrolling SHALL take at most two
   taps from the menu (Unenroll…, then Unenroll), with no required fields.
4. WHEN the learner unenrolls THEN the course SHALL move to an **Unenrolled** section of the Courses
   grid, below Completed and above Archived, collapsed by default.
5. After unenrolling, the app SHALL show a banner "Unenrolled from \<title>" with **Undo** for 5
   seconds. Undo SHALL restore the course to exactly its previous status.
6. Unenroll SHALL NOT delete any lessons, cards, review logs, quiz attempts, highlights, notes,
   critiques or study minutes.

## Requirement 2: An unenrolled course stops asking for time

**User story:** As a learner who has unenrolled, I want the course to disappear from my daily
study, so that I'm not reminded of something I've stopped.

### Acceptance criteria

1. The session planner, Today's per-course rows, the Continue card, the daily reminder's counts,
   the streak-at-risk notification, widgets and App Shortcuts SHALL ignore an unenrolled course,
   except for kept reviews (Requirement 4).
2. The several-courses budget split SHALL redistribute the course's share of the daily goal among
   the remaining active courses at once.
3. The "more than three active courses, pause one" suggestion SHALL no longer count the course.
4. Later modules of an unenrolled course SHALL NOT be generated. Queued and running later-module
   and edit jobs for the course SHALL be stopped as Requirement 7 describes.
5. WHEN the course is downloaded for offline use THEN the sheet SHALL offer **Remove the download**
   (on by default) and show the space it frees.
6. Spotlight items for the course and its lessons SHALL be removed. Pending notifications that
   name the course SHALL be removed, and notifications SHALL be rescheduled.
7. Study minutes, streaks and stats already earned in the course SHALL stay. The stats screen
   SHALL keep showing the course's past minutes.
8. Unenrolling SHALL sync to the learner's other devices through iCloud, and each device SHALL
   apply criteria 1 to 6 when the change arrives.

## Requirement 3: Optional reason, and one alternative where it helps

**User story:** As a learner, I want to say why I'm leaving if I feel like it, and see a better fit
if there is one, without being talked out of leaving.

### Acceptance criteria

1. The sheet SHALL offer these reasons as chips, at most one selected, none by default:
   - Not interested any more
   - The subject isn't for me
   - Too hard
   - Too easy
   - Takes too much time
   - Not what I expected
   - Problems with the course content
   - Something else
2. "Something else" and "Problems with the course content" SHALL show an optional text field of at
   most 500 characters.
3. WHEN the reason is one of the four below THEN the sheet SHALL show one alternative as a
   secondary button under the Unenroll button:

   | Reason | Alternative |
   | --- | --- |
   | Too hard | **Rebuild at \<lower level>** (not offered for beginner courses) |
   | Too easy | **Rebuild at \<higher level>** (not offered for advanced courses) |
   | Takes too much time | **Lower to \<n> minutes a day** (half the current minutes, at least 5) |
   | Not what I expected | **Revise the course** (opens Revise with the instructions field focused) |

4. No other reason SHALL show an alternative. The sheet SHALL NOT show Pause as an alternative,
   ask "Are you sure?", or show more than one alternative.
5. Choosing **Rebuild at \<level>** SHALL unenroll the course and start a build with a pre-filled
   brief: same subject, scope, formats, daily minutes and language; the new level; and the
   objectives the learner mastered, sent the same way as the `previousCourse` summary in Level up.
   The brief card SHALL show before the build starts.
6. Choosing **Lower to \<n> minutes a day** SHALL change the course's daily minutes and close the
   sheet without unenrolling.
7. The reason SHALL be stored on the course on the device. It SHALL be sent to the server only when
   the learner allows problem reports to be sent (the existing feedback setting), as a feedback
   report with the reason category, the course's archetype, level and outline `promptVersion`.
   The text, if any, SHALL be sent only after passing the sensitive-data check.

## Requirement 4: Choose whether to keep reviewing

**User story:** As a learner who has learned some things in a course I'm leaving, I want to choose
whether to keep reviewing those cards, so that I don't lose what I learned unless I want to.

### Acceptance criteria

1. WHEN the course has cards that have been reviewed at least once THEN the sheet SHALL show a
   toggle "Keep reviewing the \<n> cards you've already studied", off by default.
2. WHEN the toggle is on THEN those cards SHALL stay in the review queue on their FSRS schedule, and
   cards never studied SHALL stay out of it. No new cards SHALL be introduced from the course.
3. WHEN the toggle is off THEN no card from the course SHALL appear in reviews. Card FSRS state
   SHALL be kept unchanged, so re-enrolling continues from it.
4. The Unenrolled section's course card SHALL let the learner turn kept reviews on or off later.

## Requirement 5: Re-enroll

**User story:** As a learner who changes my mind, I want to pick an unenrolled course back up where
I left off.

### Acceptance criteria

1. An unenrolled course's card and Course page SHALL offer **Re-enroll**, and the Course page SHALL
   open read-only (lessons can be read, no quizzes or progress changes) until the learner
   re-enrolls.
2. Re-enroll SHALL return the course to Active with its lessons, progress, mastery, cards and
   resume point as they were.
3. WHEN reviews have piled up while the course was unenrolled THEN the existing catch-up plan
   SHALL apply (more than three times the usual daily load).
4. Re-enrolling SHALL clear the stored unenroll reason on the device. A report already sent SHALL
   NOT be withdrawn.
5. An unenrolled course SHALL offer **Delete…** with the existing confirmation, and **Archive**,
   which moves it to the Archived section (no longer listed as unenrolled).

## Requirement 6: Learn from why people leave

**User story:** As the server owner, I want to see why learners leave courses, so that I can find
weak spots in the course builder.

### Acceptance criteria

1. `GET /v1/admin/usage` (admin only), or a sibling admin report, SHALL show unenroll reports
   counted by reason, archetype, level and outline `promptVersion`, by week.
2. Reports SHALL contain no course content, progress, answers or user-written text other than the
   optional reason text, and they SHALL be kept for 1 year.
3. With accounts, reports SHALL record the user only to stop duplicate reports for the same course,
   and the admin report SHALL show counts, not users.

## Requirement 7: No more spending on a course the learner left

**User story:** As the server owner, I want unenrolling to stop AI spending on the course without
throwing away work already paid for, so that leaving and coming back don't cost twice.

### Acceptance criteria

1. Jobs SHALL be stopped only after the 5-second Undo window closes, so an undone unenroll never
   stops and restarts a job.
2. A queued later-module or edit job for the course SHALL be cancelled (`DELETE /v1/builds/{id}`).
   Nothing has been spent on it.
3. A running job SHALL be paused at its next stage boundary (`POST /v1/builds/{id}/pause`, status
   `needs_input`, reason `course_unenrolled`) instead of being cancelled. Its finished stages and
   calls stay saved (build-cost-reduction Requirement 7). WHEN the job is in its last stage
   (`package`) THEN it SHALL finish, and the app SHALL store the result with the course.
4. WHEN a paused job's work is going through a Message Batch THEN the batch SHALL be cancelled. The
   requests it already finished SHALL be saved with the job, because they are billed either way.
5. WHEN the learner re-enrolls THEN the app SHALL resume a paused job for the course
   (`POST /v1/builds/{id}/retry`) instead of starting a new one, and SHALL NOT start a later-module
   job before the learner reaches the usual 50% trigger.
6. Paused jobs of unenrolled courses SHALL be purged with other jobs when the package retention
   period (`PACKAGE_RETENTION_DAYS`, 30) ends. Re-enrolling after that starts new jobs as usual.
7. Course unenroll reports SHALL say whether module 1 was finished (yes or no, no other progress).
   The build-cost-reduction measurement of unused drafts (its Requirement 9.1) SHALL count early
   unenrolls, because the module 1 lessons written for them went unread.
