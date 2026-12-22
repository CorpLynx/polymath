# Decisions

Choices the spec leaves open, and deliberate deviations from it. Newest last within each section.

## Open decisions (spec table)

| Decision | Choice | Status |
| --- | --- | --- |
| App name and bundle ID | Polymath, `com.corplynx.polymath` (CloudKit `iCloud.com.corplynx.polymath`, App Group `group.com.corplynx.polymath`) | Decided (confirmed by the owner) |
| Where the backend runs | `dev-vm` on Proxmox (192.168.254.39) under Podman for development; the compose file is plain Compose, so a VPS, Fly.io or Railway still works | Decided for development |
| Monthly AI spending limit | Unset until M3 | Open, needed by M3 |
| Placement quiz | Offered, optional (spec default) | Default |
| FSRS implementation | Decide in M2 after checking the Swift package's license | Open, needed by M2 |
| EPUB support in v1 | SHOULD, through Readium (spec default) | Default |
| What "OpenCode" means | An OpenAI-compatible gateway through `openai_compat.py` (spec default) | Default |
| Search API | Brave or Tavily, decided in M6 | Open, needed by M6 |
| Push notifications | Background polling until an APNs key is added (spec default) | Default |
| TestFlight audience | Internal testers first (spec default) | Default |

## Development setup

- **Source of truth is the Mac** (`~/Desktop/repo/polymath`, git). `scripts/sync-dev-vm.sh` mirrors it to `dev-vm:~/src/polymath`, where the backend's tests and compose stack run. iOS work needs Xcode on the Mac anyway, and one git checkout avoids two diverging copies. Files that live only on the VM (`.env`, `.venv`) are excluded from the sync and never deleted by it.
- **GitHub repo `CorpLynx/polymath` is public during initial testing**, so macOS CI minutes are free, and goes private once the app is more stable (`gh repo edit CorpLynx/polymath --visibility private --accept-visibility-change-consequences`). Nothing secret is committed: `.env` is gitignored and gitleaks finds no leaks.
- **Podman instead of Docker** on dev-vm. `docker-compose.yml` uses only standard Compose features, so `docker compose up` works the same.
- **uv** manages the backend's Python 3.12 and dependencies (`uv.lock` is committed). The Dockerfile installs from the lock.

## Backend (M0)

- **Valkey instead of Redis** for the queue service. Redis 8 is licensed AGPLv3/SSPL/RSALv2, and the spec asks for permissively licensed dependencies; Valkey is BSD-3 and speaks the same protocol. The compose service is still called `redis`, `REDIS_URL` is unchanged, and the `redis` Python client and arq work as-is.
- **Token storage.** Tokens are `pm_` + 32 random bytes (URL-safe base64), shown once, stored as HMAC-SHA256 with `TOKEN_HASH_SECRET` (at least 32 characters). Revoking a token keeps its row for the record and renames it to `<name>#revoked-<timestamp>`, so the device name can be reused.
- **Admin tokens.** `create-token --admin` marks a token as admin, for `GET /v1/admin/usage` (M3). Device tokens get 403 there.
- **QR payload.** `create-token --qr` encodes `polymath://connect?server=<url>&token=<token>`. The server URL comes from `--server-url` or `PUBLIC_BASE_URL`. The app's onboarding scanner and the `polymath://connect` deep link both fill Settings from it.
- **Client version gate.** Only requests that send `X-Client-Version` are checked, and only under `/v1/`. Requests without the header (curl, admin tools) pass. A malformed version gets 400 `invalid_request`. The gate runs before auth, so an outdated app is told to update rather than to reconnect.
- **Extra problem types.** The spec's slug list doesn't cover generic failures, so three more exist: `invalid_request` (malformed input outside a brief), `not_found` (unknown route) and `internal_error` (unhandled exception; details go to the log only).
- **`GET /v1/providers` needs a token** and returns an empty list when no provider key is set. The app's Test connection calls `/health` and then this endpoint, so it checks both reachability and the token.
- **Not yet in M0:** per-token rate limits, Sentry, the `jobs` tables and `sse-starlette`. They arrive with the milestones that need them (M3 for jobs and streaming).

## iOS (M0)

- **XcodeGen.** `ios/project.yml` generates `Polymath.xcodeproj`, and both are committed, so the project opens without XcodeGen installed. CI regenerates it and fails on any difference. A YAML spec diffs and merges cleanly, where a hand-edited `project.pbxproj` doesn't. XcodeGen is a build-time tool (MIT), not a package in the app.
- **Bundle ID `com.corplynx.polymath`** is final. The iCloud container (`iCloud.com.corplynx.polymath`) and App Group (`group.com.corplynx.polymath`) are named after it.
- **No entitlements yet.** iCloud, App Groups, Push and Background Modes need an Apple Developer team, and nothing in M0 uses them. They're added in M1 (iCloud, App Groups) and M7 (Push), with `DEVELOPMENT_TEAM` set in `project.yml`.
- **Widget extension deferred to M7**, where widgets and the Live Activity are built. App, unit test and UI test targets exist now.
- **iPhone only** (`TARGETED_DEVICE_FAMILY = 1`), so iPad runs the iPhone layout as the spec says.
- **App target uses main-actor default isolation and approachable concurrency**, Apple's defaults for new Xcode 26+ projects. PolymathCore stays nonisolated by default, with `@MainActor` marked where needed.
- **Mock mode** is the `--mock-api` launch argument. It swaps in `AppEnvironment.mock()`: `MockAPIClient`, an in-memory token store and a throwaway UserDefaults suite, so UI tests never touch the Keychain or real settings.
- **Tests.** The `Polymath` scheme runs PolymathTests (hosted, Swift Testing: Keychain round trip and an opt-in live-server check through the app's ATS settings), PolymathUITests (XCTest: Settings against the mock API, including the `polymath://connect` link) and PolymathCoreTests on the simulator.
- **CI runner** is the `xcode-27` image, matching local Xcode 27.3. The default `macos-26` image still defaults to Xcode 26.6.
- **Strings.** The app and PolymathCore each have a String Catalog. PolymathCore looks its strings up with `bundle: .module`.

## iOS (M0, PolymathCore)

- **PolymathCore Swift package** (`ios/PolymathCore`) holds non-UI code: networking, settings state, and later the pure logic (FSRS, SessionPlanner, progress math). It builds and tests with `swift test`, and `scripts/test.sh` adds the framework paths that a Command Line Tools-only Mac needs. The app target links it as a local package.
- **HTTP is allowed only on the local network.** `ServerAddress` requires HTTPS except for localhost, `.local` names and private, link-local and CGNAT/Tailscale IPv4 ranges. The app sets `NSAllowsLocalNetworking` to match. A missing scheme means `https://`.
- **Token in the Keychain** as a device-only generic password (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`), so it isn't synced to other devices and background build checks can still read it. The server URL is in `UserDefaults`.
- **Test connection checks the fields as typed**, without saving, so the user can test before committing a change.

## M1: data, courses and lessons

### Contract and sample course

- **The package schema adds fields the spec's JSON sketch leaves out**, all additive: `Lesson.objectiveIds` (lessons must be tied to objectives, and merge rules depend on it), `Lesson.rubric` (critique lessons), `Quiz.questionCount` (a gate draws 8-15 questions from a pool twice that size), `Source.sectionUrls` (a citation's locator opens that chapter, not just the book), `CourseInfo.language`, `BuildReport.stages` (prompt version and model per stage) and two more source kinds and providers (`simulation`, `phet`, `mitocw`, `perseus`, `wikipedia`, `googlebooks`).
- **Wire names.** `isAIWritten` keeps the spec's spelling through an explicit alias (the camelCase generator would produce `isAiWritten`). Token counts are `{"in", "out"}` on the wire and `input`/`output` in Python and Swift. Quiz `answer` is a string, or a list for multiSelect and ordering.
- **JSON Schema is generated in serialization mode**, matching what the backend emits. `python -m app.contract check` and a pytest test fail when `shared/course.schema.json` is out of date.
- **The sample course is authored, not hand-written JSON.** `shared/fixtures/intro-chemistry/course.yaml` plus one Markdown file per lesson builds `ios/Polymath/Resources/SampleCourse.json` (`uv run python -m tools.build_sample_course`). The build must pass the schema, the lesson-format validator and the package checks with no errors and no warnings, and CI fails if the committed JSON differs from a fresh build.
- **Sample course facts.** Its lessons are marked `isAIWritten: false` because a person wrote them from the cited OpenStax sections. Every URL (13 OpenStax sections, 6 PhET simulations) returned HTTP 200 and every YouTube video (6 Crash Course Chemistry episodes) passed oEmbed and is embeddable, checked on 2026-12-22. Gate pools have 20 questions for a 10-question gate.
- **Estimated hours are 4.0, not "about 6".** The quality bar requires estimated hours within 25% of lesson time plus gates, which is 245 minutes (4.1 h). The spec's 6 hours likely counted reviews.
- **Watch lessons may be shorter.** The validator's 600-word minimum is 150 for watch lessons, whose content is mostly the video. Words in lesson blocks (prompts, hints, solutions) count.
- **Not in this milestone:** `SampleLatin.json` (language archetype) moves to M2 with typed cards, which it exists to exercise.

### On-device data

- **Two package targets.** `PolymathCore` is pure logic and networking (Foundation only). `PolymathData` holds the SwiftData models, persistence, the importer and `Store`. Pure logic (progress, completion, state machines, study days) works on value snapshots and never sees a `ModelContext`.
- **Model IDs.** Every model has a local `id: UUID` (deep links, resume points). Items from a package also keep the backend's stable `packageID`, used to merge updates. The sample course is found by `Course.originKey == "sample:intro-chemistry"`, so it imports once, even across synced devices.
- **Enums are stored as raw strings** (`statusRaw`, `kindRaw`) with typed accessors, because SwiftData predicates and CloudKit both handle plain strings reliably.
- **CloudKit rules are tested, not assumed.** `CloudKitRulesTests` builds the Core Data model SwiftData generates and checks every attribute is optional or defaulted, every relationship is optional with an inverse and no `.deny` rule, there are no unique constraints, and critique images use external storage.
- **Sync is off until a paid developer team exists.** `PolymathCloudKitContainer` in Info.plist is empty, so the store is local. Setting it to `iCloud.com.corplynx.polymath` (plus the iCloud capability and a team) turns on `.private` CloudKit sync with no code change. The two-device sync check can't run until then.
- **Store location.** The app has the App Group entitlement `group.com.corplynx.polymath` and stores in that container when the group is usable, falling back to Application Support when it isn't (no provisioning yet). The widget extension (M7) reads the same file.
- **Lesson fields.** `position` is the scroll fraction. Video progress is a separate `watchedFraction`, because a watch lesson has both text and a video. `progress` is the furthest point reached, so scrolling back doesn't lower it.
- **Store keeps its ModelContainer.** A `ModelContext` doesn't retain its container, and models trap if it's released, which the import tests caught.
- **`StudyDay` rows are keyed by `dayKey`** ("yyyy-MM-dd" of the day the study day began, in the current time zone), and duplicates from sync merge by summing at launch.

### Lessons

- **Renderer.** markdown-it 15.2.0, KaTeX 0.19.1 with mhchem and js-yaml 5.6.1, bundled under `Resources/LessonRenderer` as a folder reference (so KaTeX's fonts resolve). Math and citation parsing are small plugins in `lesson.js`. Raw HTML in lesson Markdown is off and every block value is escaped. Unknown or unreadable blocks render as plain code.
- **Renderer tests run in Node** (`ios/LessonRendererTests/render.test.js`, no npm install): every sample lesson renders with no KaTeX errors, every block and citation is rendered, and HTML is escaped.
- **Inline checks** answer in the page and report the result to Swift. Short answers ignore case, accents (Latin macrons) and trailing periods, and accept numbers within 0.5%. Results feed mastery once the study engine exists (M2).
- **Videos open in a native sheet,** not inline. YouTube's embedded player needs an https origin and referrer, which a `file://` page can't give, so the sheet loads the player with an https base URL and the IFrame API, limited to the lesson's start and end, and reports how far through the range the learner got. The sheet needs a connection.
- **Position saving.** The page reports scroll position every 250 ms while scrolling. Swift saves at most every 2 seconds and immediately when the lesson closes, and updates the course's resume point each time. Read lessons complete at 90% scroll, watch lessons at 90% of the video range, and other kinds with Mark complete until quizzes exist (M2).
- **Citations** show as superscript numbers with a 44-point tap target. Tapping one opens a sheet with the source, license and an "Open §x.y" link to that section.

### Screens and design

- **Accent colors.** Saturation and brightness are fixed per appearance, chosen and tested so every hue gives at least 3:1 against the background for rings (WCAG non-text contrast) and 4.5:1 for white text on the darker button fill. Light mode uses (0.80, 0.60), dark (0.55, 0.95), button fill (0.75, 0.45) and (0.70, 0.42).
- **Reduce Transparency** swaps glass for solid grouped backgrounds. **Reduce Motion** turns off ring springs, the card-to-page zoom and the module expand animation.
- **Library groups** add "Simulations" (PhET) to the spec's Core text, Readings, Videos, Papers and Your files.
- **Courses grid** drops to one column at accessibility text sizes. Paused courses stay in Active with a "Paused" label. The context menu has Pause, Make active, Archive, Unarchive and Delete. Rebuild waits for the builder (M4) rather than showing a dead item. Delete confirms and offers Archive instead.
- **Card deck view** lists the cards and counts. Review comes with the study engine (M2), so there's no Review button yet.
- **Today** shows Continue and a row per active course (next lesson, days since study). Start session, streak and the goal ring come in M2.
- **Onboarding** lets you "Set up later" on the server step, because the sample course works offline and a new user may not have a server yet. Continue still requires a successful Test connection. Notification permission is asked when you continue with a reminder time chosen, never at launch. QR scanning isn't built yet: pasting the `polymath://connect` link into the address field fills both fields.
- **The access token field isn't a SecureField.** iOS treated it as a login form and offered "Save Password?", which would copy the token into iCloud Keychain (a UI test caught it). It's a plain monospaced field while you paste and shows `pm_••••••••a1b2` with Replace once saved.
- **Test launch arguments:** `--mock-api`, `--in-memory-store`, `--reset-data`, `--skip-onboarding` and `--appearance dark|light`.
- **Package tests run with `swift test`, not in the simulator scheme**, because they read `SampleCourse.json` from the repo, which the simulator can't open from the Desktop folder.
