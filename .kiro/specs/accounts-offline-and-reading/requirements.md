# Requirements: Accounts, offline courses and reading lists

## Introduction

This spec adds six features to Polymath on top of the v1 spec in `docs/SPEC.md`:

1. A login screen whose session is cached, so the learner signs in once per device.
2. Courses and builds that belong to one user, so user A never sees user B's courses or drafts.
3. An optional per-course download, so a course keeps working when the server can't be reached.
4. In-app playback for every video, and video download as part of a course download where the
   video's host and license allow it.
5. A further reading list of the best copyrighted books for the course level, plus a short
   bridge list that prepares the learner for the next level.
6. Edit course: the learner uploads a PDF or EPUB of a book from the reading list, once, and the
   course is regenerated around it.

### Changes to the v1 spec

- v1 lists "user accounts" as a non-goal and "Accounts and sharing" under After v1. This spec
  brings in accounts only. Sharing courses between users stays out of scope.
- The pasted `pm_` device token in Settings and onboarding is replaced by sign-in. Device tokens
  remain for scripts and tests (the eval harness, `LiveBuildTests`) but now belong to a user.
- The performance target "storage per course under 20 MB" stays for courses that aren't
  downloaded. Downloaded media is counted and shown separately.
- The source policy is unchanged. Downloading and the further reading list must stay inside it.

### Constraints found while writing this spec

- **YouTube videos can't be downloaded.** YouTube's Terms of Service forbid downloading content
  except where the service itself allows it, and allow showing videos through the embeddable
  player ([YouTube Terms of Service](https://www.youtube.com/static?template=terms), "Permissions
  and Restrictions", dated 2023-12-15). Most course videos come from YouTube today. A downloaded
  course therefore keeps YouTube videos as streamed embeds, and offers to swap them for videos
  from hosts that allow saving (Requirement 6).
- **iCloud sync is per Apple account, not per Polymath user.** SwiftData's CloudKit mirroring
  syncs a store to the private database of the device's iCloud account. Two Polymath users on
  one device with one iCloud account can't both sync without seeing each other's records.
  Requirement 3 handles this.
- **The backend keeps no course after Accept** (packages purge after 30 days). Edit course has to
  send the course snapshot from the device, as Rebuild and Revise already do.

### Terminology

- **User:** a Polymath account on the backend, identified by a UUID `userId`.
- **Session:** a signed-in state on one device, made of an access token and a refresh token.
- **Downloaded course:** a course whose lessons, media and allowed source copies are stored on the
  device so it works with no network.
- **Offline-capable video:** a video whose host and license allow the app to save a copy.
- **Further reading:** copyrighted books recommended for the course level that the pipeline
  doesn't use as lesson sources.
- **Bridge reading:** a short list of readings that prepare the learner for the next level.
- **Edit job:** a backend job (`kind = edit`) that regenerates part of a course around one
  uploaded book.

---

## Requirement 1: Sign in once per device

**User story:** As a learner, I want to sign in once and stay signed in, so that reopening the app
takes me straight to Today.

### Acceptance criteria

1. WHEN the app launches with no stored session THEN it SHALL show a sign-in screen with email,
   password, a Sign in button and a "Have an invite?" path, before any tab is shown.
2. The sign-in fields SHALL use `textContentType` `.username` and `.password` (and
   `.newPassword` when setting a password from an invite) so iOS Password AutoFill and strong
   password suggestions work.
3. WHEN sign-in succeeds THEN the app SHALL store the refresh token and access token in the
   Keychain with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`, and SHALL NOT store the
   password anywhere.
4. WHEN the app is reopened with a stored session THEN it SHALL open to Today without asking for
   credentials, including when the device is offline.
5. WHEN the access token has expired THEN the app SHALL get a new one with the refresh token
   before the next request, without showing UI.
6. WHEN the refresh token is rejected (expired, revoked or reused) THEN the app SHALL show the
   sign-in screen with the email pre-filled and a one-line reason, and SHALL keep the user's
   on-device data.
7. The backend SHALL hash passwords with Argon2id, and SHALL store access and refresh tokens only
   as HMAC-SHA256 digests, as it does for device tokens today.
8. Access tokens SHALL expire after 1 hour. Refresh tokens SHALL expire after 90 days without use,
   SHALL rotate on every use, and reuse of an old refresh token SHALL revoke every token issued
   from that sign-in.
9. WHEN 5 sign-in attempts for one email fail within 15 minutes THEN the backend SHALL refuse
   further attempts for that email for 15 minutes and return `rate_limited` with `retryAfter`.
   Wrong email and wrong password SHALL return the same error.
10. New accounts SHALL be created only from an admin invite (`python -m app.admin invite --email
    <email> [--qr]`), which produces a single-use link valid for 7 days. There is no open sign-up.
11. Settings SHALL show the signed-in email, a Sign out button and a "Signed-in devices" list
    where the user can sign out any other device.
12. WHEN the user signs out THEN the app SHALL revoke the session on the server (when reachable),
    delete its Keychain items, and ask whether to keep this user's data on the device or remove
    it.

## Requirement 2: Builds and drafts belong to one user

**User story:** As a learner who shares a server with other people, I want my courses and drafts
to be mine alone, so that no one else can see what I'm learning.

### Acceptance criteria

1. Every job, job event, stage output, package, uploaded file and usage row on the backend SHALL
   record the `userId` that created it.
2. Every endpoint that reads, changes, streams or deletes a job SHALL look it up by job ID and
   `userId` together. A job belonging to another user SHALL return `job_not_found` (404), the same
   as a missing job.
3. Build concurrency (`MAX_CONCURRENT_BUILDS_PER_TOKEN`, renamed `MAX_CONCURRENT_BUILDS_PER_USER`),
   AI request rate limits and token budgets SHALL apply per user, across all of that user's
   devices.
4. `GET /v1/admin/usage` SHALL report per user as well as per day and provider. It SHALL remain
   admin only.
5. A device token created with `create-token --user <email>` SHALL act as that user. A device
   token with no user SHALL be refused on every endpoint except `/health`, once the migration in
   Requirement 3.7 has run.
6. Automated tests SHALL show that user B gets 404 for user A's job on every `/v1/builds/{id}`
   route, the event stream and the edit routes, and that user B's build list is empty.

## Requirement 3: Each user's courses stay separate on a shared device

**User story:** As one of two people who use Polymath on the same iPad, I want to see only my own
courses after I sign in, so that our progress never mixes.

### Acceptance criteria

1. The app SHALL keep a separate SwiftData store per user, in the App Group container under
   `Users/<userId>/`.
2. WHEN a user signs in THEN the app SHALL open that user's store and show only its courses,
   drafts, cards, stats, highlights and notes.
3. Widgets, the Live Activity, Spotlight items, scheduled notifications and App Shortcuts SHALL
   only show data of the signed-in user. Signing out or switching user SHALL remove the previous
   user's Spotlight items (by domain identifier `userId`) and pending notifications, and reload
   widget timelines.
4. Per-user settings kept in `UserDefaults` (for example the list of job IDs started on this
   device) SHALL be namespaced by `userId`.
5. iCloud sync SHALL be on for at most one Polymath user per iCloud account. The first user to
   sign in on a device with iCloud becomes that iCloud account's Polymath user, recorded in a
   CloudKit record in that iCloud account's private database.
6. WHEN a different Polymath user signs in on a device whose iCloud account is already linked to
   someone else THEN that user's store SHALL stay on this device only, and Settings SHALL say so
   in one sentence ("iCloud on this iPad belongs to another Polymath user, so your courses stay
   on this device.").
7. WHEN an existing install upgrades to this version THEN its current store SHALL become the store
   of the first user who signs in, after a one-time confirmation ("Use the courses already on this
   device?"). The admin CLI SHALL offer `assign-tokens --user <email>` so jobs created with old
   device tokens move to that user.
8. The bundled sample course SHALL be importable into each user's store.

## Requirement 4: Download a course for offline use

**User story:** As a learner who studies on the train, I want to download a course, so that it
keeps working when I lose the connection to the server.

### Acceptance criteria

1. The Course page and the course card's context menu SHALL offer **Download for offline** and,
   once downloaded, **Remove download**.
2. Before downloading, the app SHALL show the estimated size and what will and won't be saved
   (for example "182 MB · 14 lessons, 9 videos, 6 readings. 3 YouTube videos need a connection.").
3. A download SHALL save: every lesson body already generated, every figure image, every
   offline-capable video in the course, and offline copies of sources whose license allows it
   (Requirement 4.6).
4. WHEN the course has modules with `contentStatus: "pending"` THEN the download sheet SHALL offer
   to write modules now, off by default, with two choices: "The next module" (selected when the
   option is turned on) and "All N remaining modules", explaining that modules written now
   can't adapt to later quiz results. When the learner turns it on, the app SHALL request those
   modules through `POST /v1/content/module` before downloading.
5. WHEN the learner reaches 50% of a module in a downloaded course and the next module is written
   THEN the app SHALL download the new module's media automatically when on Wi-Fi.
6. Offline copies of sources SHALL be limited to public domain and openly licensed works
   (OpenStax, LibreTexts, Wikibooks, Gutenberg texts, PhET HTML5 simulations, arXiv PDFs) and
   the user's own files. Other sources SHALL stay links and show "Needs a connection".
7. Downloads SHALL use background `URLSession` transfers, survive the app being suspended, resume
   after a dropped connection, and show per-course progress on the Course page.
8. Video downloads SHALL be Wi-Fi only by default, with a Settings toggle to allow cellular.
9. Downloaded files SHALL live in the user's App Group folder, be excluded from iCloud and device
   backup (they can be downloaded again), and not sync through CloudKit. Each device downloads on
   its own.
10. Settings SHALL list downloaded courses with their sizes and a Remove button for each.
11. WHEN the device is offline THEN a downloaded course SHALL open lessons, play saved videos, show
    saved figures and open saved sources with no network error. Items that need the network SHALL
    show "Needs a connection" in place, not an error.
12. WHEN free space on the device falls below 1 GB THEN new downloads SHALL pause with a message,
    and existing downloads SHALL stay.

## Requirement 5: Play every video inside the app

**User story:** As a learner, I want videos to play inside the lesson, so that I'm not sent off to
a website in the middle of a course.

### Acceptance criteria

1. Every video the app shows SHALL play in an in-app player: `video` blocks in lessons, video
   sources in the Library, video citations in the citation sheet, and videos in the build Review
   screen. None SHALL open Safari or the YouTube app.
2. YouTube videos SHALL play in the existing `VideoPlayerSheet` (YouTube IFrame player with the
   `youtube-nocookie.com` host), limited to the lesson's start and end when given.
3. The app SHALL recognize YouTube video IDs from `youtube.com/watch?v=`, `youtu.be/`,
   `youtube.com/embed/`, `youtube.com/shorts/` and `youtube-nocookie.com/embed/` URLs.
4. Saved videos and videos from hosts that serve plain files (MP4 or HLS) SHALL play in
   `AVPlayerViewController`, with Picture in Picture and the lesson's start and end range.
5. WHEN a saved copy of a video exists THEN the app SHALL play the saved copy, online or offline.
6. Both players SHALL report watched fraction the same way, so watch lessons complete at 90% of
   the video range whichever player is used.
7. WHEN a YouTube video can't be played (offline, removed or embedding turned off) THEN the player
   SHALL show the reason in one sentence and the lesson SHALL offer Mark complete.
8. The player MAY offer an "Open on YouTube" action in its menu, but SHALL NOT open it
   automatically.

## Requirement 6: Save videos with a downloaded course where allowed

**User story:** As a learner who downloads a course, I want its videos saved too, so that the
offline course is complete.

### Acceptance criteria

1. Stage 4 (verify and rank) SHALL mark each video source `offlineCapable: true` only when its host
   and license allow saving a copy: Internet Archive items with a public domain or Creative Commons
   license and an MP4 file, Wikimedia Commons files with a playable MP4 or HLS rendition, and other
   hosts added to an allowlist in `backend/app/sources/` with the reason recorded in
   `DECISIONS.md`. YouTube videos SHALL always be `offlineCapable: false`.
2. Each offline-capable video SHALL carry a direct file URL, its size in bytes, its license and its
   attribution, checked during verification.
3. Source ranking SHALL count offline capability as a small plus when two videos are otherwise of
   similar quality, and SHALL NOT pick a worse video only because it can be saved.
4. A course download SHALL save every offline-capable video in the course.
5. WHEN a course being downloaded has videos that can't be saved THEN the download sheet SHALL list
   them and offer **Find videos I can save**, which asks the backend for an offline-capable
   replacement for each of those videos (`POST /v1/content/video-replacements`). The learner SHALL see each replacement and
   keep or reject it before it changes the course.
6. The app SHALL show the license and attribution of a saved video under the player.

## Requirement 7: Further reading list

**User story:** As a learner, I want a short list of the books experts consider best for my level,
so that I know what to read beyond the course even though Polymath can't use those books itself.

### Acceptance criteria

1. Every build SHALL produce a further reading list of 3 to 7 books that suit the course's subject,
   level and goal and that the pipeline didn't use as full-text sources because of copyright.
2. Each item SHALL have: title, authors, edition and year, ISBN-13 when one exists, publisher, a
   reason of one or two sentences, the module IDs it pairs with, and access options (Borrow from
   Open Library when `ebook_access` allows it, a library search link by ISBN, and a purchase link).
3. Every item SHALL be verified against Open Library or Google Books by title and author (and ISBN
   when given) before it enters the package. Items that can't be verified SHALL be dropped and
   listed in `buildReport.rejectedSources` with the reason "not found in a book catalog".
4. Purchase links SHALL be plain links with no affiliate or tracking parameters.
5. Books already used as course sources SHALL NOT appear in the list.
6. The list SHALL NOT be cut for `bookBudget: free_only` briefs. For those briefs, Borrow options
   SHALL be listed first.
7. The Course page Library view SHALL show a **Further reading** group, and each item SHALL let the
   learner mark it Want to read, Reading, Read or **I own this**.
8. The critic SHALL check that every list item fits the course level and that each reason is
   specific to this course.

## Requirement 8: Bridge reading for the next level

**User story:** As a learner nearing the end of a beginner or intermediate course, I want to know
what to read to prepare for the next level, so that the step up isn't a shock.

The bridge list is worth adding because it plugs straight into Level up, which already builds the
next course from what the learner finished. It is kept short so it doesn't compete with the
course itself.

### Acceptance criteria

1. Beginner and intermediate builds SHALL produce a bridge list of 2 to 4 readings that cover the
   prerequisites of the next level. Readings MAY be free open texts or copyrighted books.
2. Advanced builds SHALL produce a "Going further" list of 2 to 4 readings instead, one per
   specialization the Go deeper chips would offer.
3. Bridge items SHALL be verified the same way as further reading items (Requirement 7.3), and free
   texts SHALL pass the normal source verification.
4. Each bridge item SHALL name the next-level topic it prepares for, in one sentence.
5. The Library view SHALL show the bridge list as **Next level prep**, and the completion screen
   SHALL show it beside the Level up button.
6. WHEN the learner taps Level up THEN the `previousCourse` summary SHALL include the bridge items
   the learner marked Read or I own this, and source ranking for the new course SHALL prefer them
   when they fit.

## Requirement 9: Edit course with a book the learner owns

**User story:** As a learner who owns one of the recommended books as a PDF or EPUB, I want to
upload it once and have the course rebuilt around it, so that my lessons follow the book I'm
reading.

### Acceptance criteria

1. The Course page menu SHALL offer **Edit course**. The sheet SHALL let the learner pick a book
   from the further reading or bridge list, pick its file with `fileImporter` (PDF or EPUB), and
   choose how to use it: **Make it the core text** or **Add it as a supporting reading**.
2. The sheet SHALL let the learner choose what to rewrite: **Modules I haven't started** (default)
   or **The whole course**, and MAY take short free-text instructions.
3. Before upload, the app SHALL check the file on the device and refuse it with a plain reason
   when: it is DRM-protected (an EPUB whose `META-INF/encryption.xml` encrypts content documents,
   or a PDF that needs a password to open or forbids text extraction); it has no text layer (a
   scanned PDF); it is over 100 MB or 2,000 pages. The app SHALL NOT try to remove DRM or bypass
   PDF permissions.
4. Before upload, the app SHALL ask for consent for this one file, saying that the file is sent
   once, used only for this edit, and deleted from the server when the edit finishes, fails or is
   cancelled.
5. WHEN the file's metadata or first pages don't match the chosen book's title or authors THEN the
   app SHALL warn and let the learner continue with it as a different book or cancel.
6. The file SHALL be uploaded exactly once per edit. The edit job SHALL write every module in the
   chosen scope in the same job, so later modules never need the file again.
7. The backend SHALL keep the file and its extracted text only in a per-job scratch folder on the
   worker, never in Postgres or Redis, and SHALL delete them when the job ends in any state. A
   sweep SHALL delete scratch folders older than 24 hours.
8. The edit job SHALL take the device's `CourseSnapshot` and current brief, keep the IDs of
   unchanged items, and return a draft package plus a change summary.
9. The learner SHALL review the edit in the existing Review screen with a "What changed" summary,
   then Accept (merge by the v1 merge rules) or Discard (the course stays as it was).
10. Lessons written from the uploaded book SHALL follow the copyright rules for copyrighted
    sources: brief quotes with citations, no reproduced or closely paraphrased chapters, and
    `[[cite:...]]` locators that point at the book's chapters and pages.
11. After Accept, the book SHALL appear in the Library as a `userOwned` source. WHEN the learner
    chose "Keep a copy on this device" in the sheet (default on) THEN the app SHALL keep the file
    on the device and open it from citations at the right locator.
12. The edit job SHALL count against `MAX_EDIT_TOKENS` and the user's build concurrency. The
    server SHALL check its estimate before the upload (Requirement 10.6). As a fallback, an edit that
    would still exceed the budget SHALL pause as `needs_input` with the scratch files deleted.
13. At most one edit job SHALL run per course at a time.

## Requirement 10: The new AI work costs as little as it can without lowering quality

**User story:** As the server owner, I want reading lists, video swaps and edits to use the savings
from the build-cost-reduction spec, so that these features don't undo them.

Estimated cost of each feature, from the per-call figures of the baseline build in the
build-cost-reduction spec:

| Feature | As first designed | With this requirement |
| --- | --- | --- |
| Reading lists | $0.03 to $0.05 per build | Same; only the retry and the critic's input get smaller |
| Video swaps | One writer rewrite per lesson, about $0.08 each | About $0.01 per swap, plus about $0.02 per lesson whose text mentions the video |
| Edit, whole course of 60 lessons | $8 to $9, and likely to hit the 1.5M-token build limit | $4 to $5 before the effort comparison |

### Acceptance criteria

1. The reading list SHALL stay one planner-role call per build. It SHALL NOT move to the fast role,
   because choosing the best books for a level depends on what the model knows about them. Its
   effort SHALL be set by the build-cost-reduction comparison (Requirement 6 there), and each
   `reason` SHALL be at most 300 characters.
2. WHEN fewer than 3 further reading items survive verification THEN the retry SHALL ask only for
   replacements, listing the kept items as already chosen and the dropped ones as not found.
3. Book catalog lookups SHALL go through the existing source cache (30 days for metadata), so a
   book checked for one build isn't looked up again for the next.
4. The critic SHALL check the reading lists only in its first full review of a build. Later reviews
   SHALL NOT receive them, since the critic's rounds don't change them.
5. Video replacements SHALL use one fast-role ranking call for all the videos the learner asked to
   replace. Each lesson's text SHALL then be adjusted with the lesson patch mode (build-cost-reduction
   Requirement 11), which returns only the passages that mention the video. WHEN a lesson's text
   outside the `video` block doesn't mention the video (the words "video" or "clip", or the old
   video's title or caption) THEN the lesson SHALL get no writer call.
6. Before the upload, the app SHALL ask the server for an estimate (`POST /v1/edits/estimate`, with
   the snapshot, role and scope but no file). WHEN the estimate exceeds the user's remaining budget
   or `MAX_EDIT_TOKENS` THEN the sheet SHALL ask the learner to narrow the scope before uploading.
   This keeps an edit from pausing partway, which deletes the file and wastes the work done.
7. An edit SHALL rewrite only the lessons whose objectives `map_file` matched to a chapter of the
   book. Other lessons SHALL keep their content, IDs and sources, and the change summary SHALL list
   them as unchanged. These lessons were already reviewed and accepted, so keeping them loses
   nothing.
8. The edit's outline change SHALL be an `OutlinePatch` on the course's current outline
   (build-cost-reduction Requirement 2), not a new outline.
9. WHEN an edit doesn't use a batch THEN the lessons of one module SHALL share one copy of the
   module's mapped chapter text in the cached part of the prompt (at most 30,000 tokens), with each
   lesson told which chapters are its own, instead of each lesson carrying its own copy.
10. The Edit sheet SHALL offer **Ready within an hour (half the AI cost)**, selected by default, and
    **As soon as possible**. The first SHALL write lessons through a Message Batch
    (build-cost-reduction Requirement 8). Critic reviews and repairs SHALL be normal calls. After the
    results are collected, the batch SHALL be deleted from the provider, so the book's text isn't
    kept there longer than the job.
11. The critic SHALL review an edit one module at a time, first in full and then in changes mode
    (build-cost-reduction Requirement 3). Whole-course structure (objective coverage, prerequisite
    order, time) SHALL be checked in code by `outline_problems`. A long course's whole draft
    wouldn't fit the model's 200,000-token context, so this is also needed for edits to work.
12. Edits SHALL have their own token limit, `MAX_EDIT_TOKENS`, set per deployment, with a default
    equal to `MAX_BUILD_TOKENS`.
13. `reading_list`, `map_file` and the lesson patch mode SHALL appear in the per-prompt cost report,
    and `map_file` SHALL agree with a hand-made chapter-to-objective mapping on at least 90% of
    chapters on two fixture books, because its errors decide which lessons get rewritten.
