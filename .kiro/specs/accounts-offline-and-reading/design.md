# Design: Accounts, offline courses and reading lists

## Overview

The six features touch three layers:

- **Backend:** user accounts and sessions, `userId` on every job, a reading-list step in the
  pipeline, offline-capable video sources, and a new `edit` job kind that works from an uploaded
  book.
- **Contract (`shared/course.schema.json`):** package schema version 2 adds the reading lists,
  offline video fields on `Source`, and a `source` form of the `video` block.
- **iOS:** a sign-in screen and session store, one SwiftData store per user, a download manager,
  one video playback path for every screen, reading list views, and the Edit course flow.

Learner data still lives only on the device and in the user's iCloud. Accounts add identity on the
backend, but no learning data: the backend still stores jobs, packages for 30 days, usage, and now
users and sessions.

## Design decisions

### D1: Email and password with admin invites

Options considered:

| Option | For | Against |
| --- | --- | --- |
| Email and password, admin invites (chosen) | Works on the LAN server with no domain; iOS AutoFill and strong passwords; the admin keeps control of who spends the AI budget | The backend stores password hashes |
| Sign in with Apple | No passwords; one tap | Needs an allowlist anyway, since anyone with the app could sign in; ties accounts to Apple IDs, which is awkward if an Android or web client comes later |
| Passkeys | Phishing resistant | Need an Associated Domain served over HTTPS (`webcredentials:`), which the dev-vm server on `http://192.168.254.39` doesn't have |

Sign in with Apple and passkeys stay open as later additions (see Open decisions). Invites keep the
current model where the admin decides who can use the server: `create-token` becomes `invite`.

The access token field had to avoid looking like a login form so iOS wouldn't save it to iCloud
Keychain (DECISIONS.md, M0). The new screen is a real login form, so AutoFill is wanted.

### D2: Opaque rotating tokens, not JWTs

Access and refresh tokens are random strings stored as HMAC-SHA256 digests, the same scheme as
`pm_` device tokens (`app/security.py`). Every request already does one indexed lookup for its
token, so JWTs would save nothing, and opaque tokens can be revoked at once. Prefixes: `pa_` for
access, `pr_` for refresh.

Refresh tokens rotate on every use. Each sign-in is a `session` with a chain of refresh tokens;
presenting a refresh token that was already used revokes the whole session (token theft
detection).

Because a reused refresh token kills the session, the app must never refresh twice in parallel.
`TokenProvider` is an actor with a single in-flight refresh task that the app, background refresh
(`BGAppRefreshTask`) and build monitoring all share.

### D3: One store per user, iCloud for one user per Apple account

SwiftData's `ModelConfiguration(cloudKitDatabase: .private(container))` mirrors a store to the
default zone of the device iCloud account's private database. Two stores using the same container
on one device would import each other's records. So:

- Each user gets `AppGroup/Users/<userId>/Polymath.store`.
- A CloudKit record `AccountOwner` (custom zone `PolymathAccount`, record name `owner`, field
  `userId`) names the Polymath user who owns this iCloud account's Polymath data. The app reads it
  with `CKDatabase` before opening a store, so it never opens another user's store with sync on.
- If there is no owner record, the signing-in user claims it. If the owner is someone else, the
  store opens with `cloudKitDatabase: .none`.
- The root view is keyed by `userId` (`.id(userId)`), so switching users drops every view's state.

The usual case, one person per iPhone with their own iCloud, syncs as it does today. The shared
iPad case works, with sync for one of the users only. A server-side sync for the others would
break the "no learner data on the backend" rule, so it is out of scope.

### D4: Download state is per device, outside SwiftData

Whether a course is downloaded, and where its files are, differs on each device, so it must not
sync. It lives in `Users/<userId>/Downloads/manifest.json` with files under
`Users/<userId>/Downloads/<courseId>/`, all marked `isExcludedFromBackup`. Synced data only gains
facts that are the same everywhere (for example `Source.offlineCapable`).

The lesson renderer loads saved media through a `WKURLSchemeHandler` for `polymath-media://`, which
looks the request up in the manifest. This avoids giving the web view file-read access to the
whole downloads folder.

### D5: Offline video only from hosts that allow it

YouTube's terms allow the embeddable player and forbid downloading (see requirements,
Constraints). Saved videos therefore come only from hosts whose terms and licenses allow it:

| Host | How the backend finds the file | Notes |
| --- | --- | --- |
| Internet Archive | `GET https://archive.org/metadata/<identifier>`: `files[]` with an MP4 (`h.264` format), and `metadata.licenseurl` | Mirrors many MIT OpenCourseWare lectures |
| Wikimedia Commons | MediaWiki API `prop=videoinfo` with `viprop=url|size|mime|derivatives`; license from `extmetadata` | Only when an MP4 or HLS rendition exists; AVPlayer can't play WebM |
| Allowlisted hosts | Added one at a time with the reason in `DECISIONS.md` | For example an open-courseware host that publishes MP4 files under CC |

Both hosts become source adapters (`archive_org.py`, `commons.py`) so stage 3 finds their videos
the same way it finds YouTube's. A task spike confirms the exact API fields before the adapters are
written.

### D6: The reading lists come from one extra call at the end of stage 5

The lists need the objectives (stage 2), the book candidates already found in stages 3 and 4, and
the module titles (stage 5). A new prompt, `reading_list`, runs after the outline inside stage 5,
so the SSE stage names and the 8-stage progress list don't change.

The model picks from the catalog candidates first, then may propose well-known titles it knows.
Every proposed title is looked up in Open Library (`search.json?title=&author=`) and then Google
Books; a title that matches neither is dropped. This is what keeps invented books out of the list.

### D7: An edit writes its whole scope in one job

Normal builds write module 1 and leave later modules `pending`, written later from quiz results.
An edit can't do that without the book, and the learner uploads the book once. So the edit job
writes every module in the chosen scope ("modules I haven't started" or the whole course). Those
modules use the learner's mastery at edit time but don't adapt afterwards. The Edit sheet says so.

The alternative, keeping the book's text on the server until the course is finished, would keep a
copyrighted book on the server for months and break the v1 rule that user files are deleted after
their job.

### D8: The uploaded book lives only in worker scratch space

The upload goes straight to a per-job folder on a volume shared by api and worker
(`/scratch/jobs/<jobId>/`). Stage outputs saved in Postgres hold only the chapter map (titles,
page ranges, which objectives each chapter covers), never book text. If the worker restarts
mid-job, the stage that needs the text re-extracts it from the scratch file. The folder is deleted
when the job succeeds, fails, is cancelled or pauses over budget; a cron deletes any folder older
than 24 hours.

## Backend

### Tables (migration 0006)

| Table | Columns |
| --- | --- |
| `users` | `id`, `email` (unique, stored lowercased), `password_hash`, `is_admin`, `created_at`, `disabled_at` |
| `invites` | `id`, `email`, `token_hash`, `expires_at`, `used_at`, `created_by` |
| `sessions` | `id`, `user_id`, `device_name`, `created_at`, `last_used_at`, `revoked_at`, `access_hash`, `access_expires_at` |
| `refresh_tokens` | `id`, `session_id`, `token_hash`, `created_at`, `used_at`, `expires_at` |
| `api_tokens` | gains `user_id` (nullable until the migration in Requirement 3.7 runs) |
| `jobs` | gains `user_id`, backfilled from the token's user; index `(user_id, status)` replaces `(token_id, status)`; `kind` gains `edit` |

`model_usage` gains `user_id`. `Principal` in `app/security.py` gains `user_id`, and
`require_token` accepts either a session access token or a device token that has a user.

### Auth endpoints

| Method and path | Body | Returns |
| --- | --- | --- |
| `POST /v1/auth/login` | `{email, password, deviceName}` | `{accessToken, refreshToken, expiresIn, user {id, email}}` |
| `POST /v1/auth/refresh` | `{refreshToken}` | same shape, new pair |
| `POST /v1/auth/invite/accept` | `{inviteToken, password, deviceName}` | same shape |
| `POST /v1/auth/logout` | none (bearer) | 204 |
| `GET /v1/auth/sessions` | none | `[{id, deviceName, createdAt, lastUsedAt, current}]` |
| `DELETE /v1/auth/sessions/{id}` | none | 204 |
| `GET /v1/me` | none | `{id, email}` |

- Passwords: Argon2id through `argon2-cffi` (MIT) with OWASP's minimum parameters (19 MiB memory,
  2 iterations, 1 lane); at least 12 characters, checked server side.
- Login throttling: Redis counters per email and per client IP, 5 failures in 15 minutes.
- Invite link: `polymath://invite?server=<url>&token=<invite>`, also as a QR code with `--qr`.
- New error types: `invalid_credentials` (401, wrong email or password), `session_expired` (401,
  refresh rejected), `invite_invalid` (410). The app treats `unauthorized` and `session_expired`
  the same way: show sign-in.

### Job ownership

`app/jobs.py` gets one helper, `get_owned_job(session, job_id, user_id)`, and every route in
`api/builds.py` (and the new edit routes) uses it. A job owned by someone else raises
`job_not_found`. Dispatch counts running jobs per `user_id` instead of `token_id`.

### Pipeline: reading lists

New prompt `backend/app/pipeline/prompts/reading_list.md` (role planner, output `ReadingLists`):

```python
class ReadingItem(BaseModel):
    id: str                          # stable, e.g. "read-<isbn13>" or a slug
    list: Literal["further", "bridge"]
    title: str
    authors: list[str]
    edition: str | None = None
    year: int | None = None
    isbn13: str | None = None
    publisher: str | None = None
    reason: str                      # one or two sentences, specific to this course
    module_ids: list[str] = []       # further: which modules it pairs with
    next_level_topic: str | None = None   # bridge only
    access: list[AccessOption]       # {kind: borrow | library | buy | free, url}
    source_id: str | None = None     # bridge items that are free texts in sources

class ReadingLists(BaseModel):
    further: list[ReadingItem] = Field(min_length=3, max_length=7)
    bridge: list[ReadingItem] = Field(min_length=2, max_length=4)
```

Inputs: brief level and goal (text), objectives, module titles, the book candidates from stages 3
and 4 that are `buy` or `borrow` (data), and the titles of sources already in the course (so they
are left out). Instructions that matter most: widely adopted, current editions, fit to the level;
prefer catalog candidates; never invent a book; one reason per item that names what it adds to
this course.

After the call, `verify_reading_list()` looks up each item (ISBN first, else title and first
author) in Open Library and Google Books, fills in missing ISBN, publisher and year, builds access
links (Open Library borrow when `ebook_access` is `borrowable`, a WorldCat search by ISBN, a
publisher or Google Books purchase link with tracking parameters stripped), and drops items with
no match. If fewer than 3 further items survive, the call runs once more with the rejected titles
listed as "not found". Critic checklist item 9: each reading item fits the level, and its reason is
specific to the course.

### Pipeline: offline-capable videos

`Source` gains `offline_capable`, `media_url`, `media_bytes`, `media_mime` and `attribution`. The
verifier fills them for Internet Archive and Commons videos and leaves YouTube videos
`offline_capable = False`. `source_rank` gets the flag in its candidate data and one instruction:
use it only to break near-ties.

The `video` block gains a second form so lessons can show non-YouTube videos:

```video
source: ia-mit-8-01-lecture-3
start: 120
end: 840
caption: Newton's second law with a cart and pulley
```

The lesson-format validator accepts exactly one of `youtubeId` and `source`, and checks that
`source` points at a video `Source` in the package.

`POST /v1/content/video-replacements` takes `{snapshot, lessonIds}` and returns one proposed
replacement per lesson: a new offline-capable video `Source` and the lesson's updated `video`
block. It is a short job on the existing job machinery (kind `module_content`, so no new state
machine).

### Edit job

`POST /v1/edits` is multipart: a `file` part and a JSON `request` part:

```json
{
  "snapshot": { "...": "CourseSnapshot, as for Rebuild" },
  "brief": { "...": "the course's Brief" },
  "book": { "readingItemId": "read-9780134093413", "title": "", "authors": [] },
  "role": "core | supporting",
  "scope": "unstarted | all",
  "instructions": null
}
```

It returns `{jobId}`; status, events, package and cancel use the existing `/v1/builds/{id}` routes.

| Stage | What it does | Saved output |
| --- | --- | --- |
| `extract_file` | Checks type by magic bytes, size, encryption and text layer (same rules as the app); extracts text per chapter from the EPUB spine and TOC, or per PDF outline entry or page range | chapter list: titles, locators, word counts (no text) |
| `map_file` | Fast model maps chapters to objectives from each chapter's title and opening paragraphs | `{chapterId: [objectiveId]}` |
| `outline` | An `OutlinePatch` on the course's current outline for modules in scope, with the book as core text or supporting reading; items the patch doesn't name keep their IDs and content | outline |
| `write_module` | Writes only the lessons in scope whose objectives map to a chapter. In batch mode, one Message Batch with each lesson's mapped chapter text (at most 12,000 tokens); otherwise, the module's mapped chapters (at most 30,000 tokens) in the cached prefix shared by its lessons | module content |
| `critic` | One module at a time, a full review then changes mode, plus the copyright checks against the uploaded book; course structure checked by `outline_problems` | verified package |
| `package` | Change summary against the snapshot; deletes the scratch folder | `CoursePackage` |

New SSE stage names: `extract_file`, `map_file`. Extraction runs in the sandboxed `extractor`
service from the pipeline-prompt-security design (no network, time and memory limits), since PDF
parsers have a history of slow and hostile inputs. PDF text uses `pypdf`
(BSD-3-Clause); EPUB is a ZIP of XHTML, read with `zipfile` plus the existing HTML-to-text code,
with limits on entry count and uncompressed size. Confirm both licenses for `THIRD_PARTY.md`.

## Contract: package schema version 2

- `CoursePackage.readingList: {further: ReadingItem[], bridge: ReadingItem[]}`.
- `Source`: `offlineCapable`, `mediaUrl`, `mediaBytes`, `mediaMime`, `attribution`.
- `video` block: `source` form.
- `Brief.previousCourse` gains `bridgeReadIds: [String]`.

Clients sending `X-Client-Schema: 1` get a version 1 package without these fields, with `source`
video blocks turned into a `callout` that names the video and says to update the app.

## iOS

### Sign-in and session

- `SessionStore` (`@Observable`, main actor): `signedOut`, `signingIn`, `signedIn(UserSnapshot)`.
  `RootView` shows `SignInView` or the tabs.
- `AuthClient` protocol with live and mock versions, so UI tests sign in against the mock API.
- `TokenProvider` actor: reads the Keychain, returns a valid access token, runs one refresh at a
  time (D2). `APIClient` asks it for a token on every request and retries once after a 401 that a
  refresh fixes.
- Keychain: service `com.corplynx.polymath.session`, account `<userId>`, value
  `{accessToken, accessExpiresAt, refreshToken}`, accessible after first unlock, this device only.
  The last signed-in `userId` is kept in the App Group `UserDefaults` for widgets.
- Onboarding's Connect step becomes: server URL (or the invite link or QR code, which fills the URL
  and the invite), then Sign in or Accept invite.

### Store per user

- `Persistence` takes a `userId` and builds the store URL under `Users/<userId>/`.
- `AccountOwnerService` reads and claims the CloudKit `AccountOwner` record (D3) and decides
  whether the store opens with CloudKit.
- Upgrade: the existing store file moves to the first user's folder after the confirmation in
  Requirement 3.7. Old `UserDefaults` keys move under the user's namespace.
- Sign-out and switching: remove Spotlight items for the domain `userId`, remove pending
  notifications, end Live Activities, `WidgetCenter.shared.reloadAllTimelines()`.

### New and changed SwiftData models (add-only, `SchemaV2`)

| Model | Change |
| --- | --- |
| `Source` | `offlineCapable: Bool = false`, `mediaURL: String?`, `mediaBytes: Int?`, `mediaMime: String?`, `attribution: String?` |
| `ReadingItem` (new) | `id`, `list` (further, bridge), `title`, `authors`, `edition?`, `year?`, `isbn13?`, `publisher?`, `reason`, `moduleIDs`, `nextLevelTopic?`, `access` (Codable), `status` (none, wantToRead, reading, read, owned), relationship `course` |

Deploy the CloudKit schema to production before the TestFlight build that ships `SchemaV2`.

### Downloads

- `DownloadManager` actor with one background `URLSession`
  (`com.corplynx.polymath.downloads`), the manifest from D4, and per-course progress published to
  the Course page.
- `DownloadPlanner` (pure, unit tested) turns a course snapshot into a download plan: items, sizes,
  what can't be saved and why. It feeds the sheet in Requirement 4.2.
- Offline source copies: arXiv PDFs and Gutenberg files are downloaded as files. Web pages
  (OpenStax, LibreTexts, Wikibooks) are saved with `WKWebView.createWebArchiveData` after loading,
  and opened offline from the archive. PhET simulations use the single-file HTML version. A task
  spike checks each provider before the list is final.
- The renderer gets saved figures through the `polymath-media://` handler. Lesson HTML keeps the
  original URL, and the renderer swaps it when the manifest has a copy.
- Pending modules: the sheet's "Also write the remaining modules now" calls
  `APIClient.moduleContent` for each, then adds their media to the plan.

### Video playback

`VideoPlayback.route(for:)` picks the player for every entry point:

1. A saved copy in the manifest: `AVPlayerViewController` on the local file.
2. A YouTube ID (from a block or any URL form in Requirement 5.3): `VideoPlayerSheet`.
3. A `mediaURL` that is MP4 or HLS: `AVPlayerViewController` streaming it.
4. Anything else: an in-app web player sheet for the host's embed URL.

`CoursePageView.open(_:)`, `CitationSheet` and `CourseReviewView` call it for video sources instead
of opening `SafariView`. Both players report watched fraction through the same callback that
`VideoPlayerSheet` uses today. `AVPlayerViewController` gets Picture in Picture and a boundary time
observer for the range end.

### Reading lists

- Library view: **Further reading** and **Next level prep** groups with a `ReadingItemRow` (title,
  authors, year, access buttons, status menu).
- Completion screen: the bridge list beside Level up.
- `LevelUpBriefBuilder` adds `bridgeReadIds` for items marked read or owned.

### Edit course

- `EditCourseSheet`: pick book (items marked I own this first), pick file, role, scope, optional
  instructions, "Keep a copy on this device", consent text, Start edit.
- `BookFileInspector` (in PolymathCore, unit tested): EPUB encryption check, PDF
  `isEncrypted`/`isLocked` and `allowsCopying` through PDFKit, text-layer sampling (first 20
  pages), page count, size, and a title and author match score from EPUB OPF metadata or PDF
  attributes and first pages.
- The edit's progress uses the build progress view; its result opens the Review screen in edit
  mode, and Accept calls `PackageImporter.merge`.
- When "Keep a copy" is on, the file is copied to `Users/<userId>/Files/` and the `userOwned`
  source's `fileBookmark` points at it. User files are not part of course downloads and are never
  removed by Remove download.

## Errors added

| `type` | HTTP | When | What the app does |
| --- | --- | --- | --- |
| `invalid_credentials` | 401 | Wrong email or password | Inline message under the password field |
| `session_expired` | 401 | Refresh token expired, revoked or reused | Sign-in screen with the email filled in |
| `invite_invalid` | 410 | Invite used or expired | Says to ask the server's admin for a new invite |
| `file_rejected` | 422 | Upload fails the server's file checks | Shows the reason; same wording as the on-device check |

## Testing

- **Backend:** auth (login, refresh rotation, reuse revokes the session, throttling, invites);
  ownership on every job route with two users; reading-list verification with recorded Open
  Library and Google Books responses, including a made-up title that must be dropped; Internet
  Archive and Commons adapters with recorded responses; edit job with small fixture PDF and EPUB
  files, including encrypted, scanned and oversized ones; scratch folder deleted in every end
  state.
- **Contract:** schema version 2 regenerated and committed; a version 1 client gets a valid version
  1 package.
- **iOS unit:** `TokenProvider` single-flight refresh under concurrent calls; `DownloadPlanner`;
  `BookFileInspector`; YouTube ID parsing for every URL form; video routing.
- **iOS UI (mock server):** sign in, relaunch lands on Today, sign out keeps or removes data; two
  users on one simulator see only their own courses; downloading the sample course and opening it
  in airplane mode; Edit course against a mock edit job.
- **Eval:** the five golden briefs gain checks that every reading item exists in a catalog, none is
  a course source, and bridge items exist for the beginner and intermediate briefs.

## Cost

How each feature keeps its token cost down (Requirement 10):

- **Reading lists:** one planner call with small structured output, at the effort the
  build-cost-reduction comparison picks. A short list doesn't justify a weaker model, since book
  choice is where the model's knowledge matters. The retry asks for replacements only. Catalog
  lookups are cached. The critic sees the lists once.
- **Video swaps:** ranking runs in one fast-role call for every requested lesson. Lesson text
  changes use the lesson patch mode (`LessonPatch {replacements: [{quote, replacement}]}`) and only
  for lessons whose text mentions the video. The `substance_changes` check from `write_module`
  applies, so citations, code and answers can't change.
- **Edits:**
  - `POST /v1/edits/estimate` returns `{lessons, estimatedTokens, fitsBudget}`, counted as the
    lessons in scope times the average tokens per `lesson_writer` call in `model_usage` (or 25,000
    when there's no history), plus one critic review per module.
  - Only lessons matched to the book are rewritten, and the outline is patched.
  - Batch mode is the default. The worker submits the module's lessons as one batch, saves the
    batch ID in the job, polls from the arq cron, and deletes the batch when its results are read.
    The scratch folder lives until the job ends, so the 24-hour sweep still applies.
  - Without a batch, the module's mapped chapters sit before the `@cache` line in
    `lesson_writer`'s input, so the second and later lessons read them at a tenth of the price.
  - The critic runs per module, which keeps every review within the context window and lets
    changes mode cover later rounds.

Things considered and left out because they could lower quality:

- Writing the reading list on the fast role.
- Summarizing book chapters with a cheaper model before the writer reads them. Lessons would
  follow the book less closely.
- Rewriting whole lessons to fit a new video, when only the passages about the video change.

## Open decisions

| Decision | Default here | Needed by |
| --- | --- | --- |
| Sign in with Apple as a second sign-in option | Not now | Before external TestFlight |
| Passkeys | Not until the server has a public HTTPS domain | When a domain exists |
| Refresh token lifetime | 90 days without use | Task 1 |
| Which extra video hosts join the offline allowlist | Internet Archive and Wikimedia Commons only | Task 5 spike |
| Edit scope default | Modules not started | Task 8 |
| Allow Edit course with a book that isn't on the reading lists | No; only listed books | Task 8 |
| Edit speed default | Within an hour, through a batch | Task 9 |
| `MAX_EDIT_TOKENS` | Same as `MAX_BUILD_TOKENS` | Task 9 |
