# Implementation plan: Accounts, offline courses and reading lists

Phases are ordered by dependency. Phase 4 (video playback) doesn't depend on accounts and can be
done first. Backend checks run on dev-vm with `scripts/check-backend.sh`; iOS checks run with
`scripts/ios-test.sh`, which builds in a temporary folder. Record every choice the spec leaves open
in `DECISIONS.md`, and update `docs/SPEC.md` (then re-run `scripts/split_spec.py`) when a phase
lands.

---

## Phase 1: Accounts on the backend

- [ ] 1. Users, sessions and invites
- [ ] 1.1 Migration 0006: `users`, `invites`, `sessions`, `refresh_tokens`; `user_id` on
  `api_tokens`, `jobs` and `model_usage`; the `(user_id, status)` index
  - _Requirements: 1.7, 2.1_
- [ ] 1.2 Password hashing with `argon2-cffi` (add to `THIRD_PARTY.md`), the 12-character minimum,
  and token generation with the `pa_` and `pr_` prefixes
  - _Requirements: 1.7, 1.8_
- [ ] 1.3 `POST /v1/auth/login`, `/refresh`, `/invite/accept`, `/logout`, `GET /v1/auth/sessions`,
  `DELETE /v1/auth/sessions/{id}`, `GET /v1/me`, with refresh rotation and reuse detection
  - _Requirements: 1.5, 1.6, 1.8, 1.11, 1.12_
- [ ] 1.4 Login throttling per email and per IP in Redis; identical errors for wrong email and
  wrong password
  - _Requirements: 1.9_
- [ ] 1.5 Admin CLI: `invite --email [--qr]`, `create-token --user`, `assign-tokens --user`,
  `list-users`, `disable-user`
  - _Requirements: 1.10, 2.5, 3.7_
- [ ] 1.6 New problem types `invalid_credentials`, `session_expired`, `invite_invalid`
  - _Requirements: 1.6, 1.9_

- [ ] 2. Ownership
- [ ] 2.1 `Principal.user_id`; `require_token` accepts session access tokens and user-owned device
  tokens, and refuses device tokens without a user once migrated
  - _Requirements: 2.5_
- [ ] 2.2 `get_owned_job()` used by every `/v1/builds/{id}` route and the event stream
  - _Requirements: 2.2_
- [ ] 2.3 Dispatch, rate limits and budgets per user; rename the setting to
  `MAX_CONCURRENT_BUILDS_PER_USER` (keep the old name as an alias for one release)
  - _Requirements: 2.3_
- [ ] 2.4 Per-user figures in `GET /v1/admin/usage`
  - _Requirements: 2.4_
- [ ] 2.5 Two-user tests for every job route, the event stream and the build list
  - _Requirements: 2.6_

## Phase 2: Sign-in in the app

- [ ] 3. Session
- [ ] 3.1 `AuthClient` (live and mock), `TokenProvider` actor with single-flight refresh, Keychain
  session item; unit test concurrent refreshes
  - _Requirements: 1.3, 1.5_
- [ ] 3.2 `SessionStore` and `SignInView` with AutoFill content types, the invite path and the
  `polymath://invite` link and QR code
  - _Requirements: 1.1, 1.2, 1.10_
- [ ] 3.3 Relaunch straight to Today, online and offline; sign-in screen with the email filled in
  after `session_expired`
  - _Requirements: 1.4, 1.6_
- [ ] 3.4 Settings: signed-in email, Sign out (keep or remove data), Signed-in devices
  - _Requirements: 1.11, 1.12_
- [ ] 3.5 Onboarding's Connect step uses sign-in; UI test: sign in, relaunch, sign out
  - _Requirements: 1.1, 1.4_

## Phase 3: One store per user

- [ ] 4. Stores
- [ ] 4.1 `Persistence` per `userId`; root view keyed by `userId`; `UserDefaults` keys namespaced
  - _Requirements: 3.1, 3.2, 3.4_
- [ ] 4.2 `AccountOwnerService`: read and claim the CloudKit `AccountOwner` record; open other
  users' stores without CloudKit; the Settings sentence
  - _Requirements: 3.5, 3.6_
- [ ] 4.3 Upgrade path: move the existing store to the first user after confirmation
  - _Requirements: 3.7_
- [ ] 4.4 Widgets, Live Activity, Spotlight (domain `userId`), notifications and shortcuts follow
  the signed-in user and are cleared on sign-out
  - _Requirements: 3.3_
- [ ] 4.5 Sample course import per store; UI test with two users on one simulator
  - _Requirements: 3.2, 3.8_
- [ ] 4.6 `SchemaV2` (with Phase 5 and 7 model fields) and the CloudKit production schema
  deployment before the next TestFlight upload
  - _Requirements: 3.1_

## Phase 4: In-app video playback

- [ ] 5. Players
- [ ] 5.1 YouTube ID parsing for every URL form, with unit tests
  - _Requirements: 5.3_
- [ ] 5.2 `VideoPlayback.route(for:)`; `AVPlayerViewController` wrapper with Picture in Picture,
  range limits and watched-fraction reporting
  - _Requirements: 5.4, 5.5, 5.6_
- [ ] 5.3 Library, citation sheet and Review screen play videos in the app instead of Safari
  - _Requirements: 5.1, 5.2_
- [ ] 5.4 Unplayable-video message and Mark complete; optional "Open on YouTube" menu item
  - _Requirements: 5.7, 5.8_

## Phase 5: Offline-capable video sources

- [ ] 6. Sources
- [ ] 6.1 Spike: confirm Internet Archive metadata fields and Commons MP4 or HLS availability on 10
  real lecture videos; record the result and the allowlist in `DECISIONS.md`
  - _Requirements: 6.1_
- [ ] 6.2 `archive_org.py` and `commons.py` adapters with recorded fixtures; verification fills
  `offline_capable`, `media_url`, `media_bytes`, `media_mime`, `attribution`
  - _Requirements: 6.1, 6.2_
- [ ] 6.3 `source_rank` tie-break instruction (prompt version up by one, eval run before and after)
  - _Requirements: 6.3_
- [ ] 6.4 `video` block `source` form in the validator, the renderer and the package; schema
  version 2 with the version 1 down-conversion
  - _Requirements: 5.4, 6.4_
- [ ] 6.5 `POST /v1/content/video-replacements` and the keep-or-reject flow in the download sheet
  - _Requirements: 6.5_
- [ ] 6.6 License and attribution under the player
  - _Requirements: 6.6_
- [ ] 6.7 Video swaps: one fast-role ranking call for all requested videos; lesson patch mode only for
  lessons whose text mentions the video (needs build-cost-reduction task 12)
  - _Requirements: 10.5_

## Phase 6: Course downloads

- [ ] 7. Downloads
- [ ] 7.1 Spike: offline copies for OpenStax, LibreTexts, Wikibooks (web archive), PhET (single-file
  HTML), Gutenberg and arXiv (files); record what works per provider
  - _Requirements: 4.6_
- [ ] 7.2 `DownloadPlanner` (pure) with unit tests for sizes, saveable and unsaveable items
  - _Requirements: 4.2, 4.3_
- [ ] 7.3 `DownloadManager` with background `URLSession`, the manifest, backup exclusion, resume
  and progress; Wi-Fi-only video setting; low-space pause
  - _Requirements: 4.7, 4.8, 4.9, 4.12_
- [ ] 7.4 `polymath-media://` scheme handler for figures and saved media in the renderer
  - _Requirements: 4.3, 4.11_
- [ ] 7.5 Download sheet, Course page and context-menu actions, Remove download, Settings list
  - _Requirements: 4.1, 4.2, 4.10_
- [ ] 7.6 Write modules now ("The next module" by default, or all remaining) and automatic media
  download for newly written modules on Wi-Fi
  - _Requirements: 4.4, 4.5_
- [ ] 7.7 UI test: download the sample course, then open lessons, videos and sources in airplane
  mode
  - _Requirements: 4.11_

## Phase 7: Reading lists

- [ ] 8. Further reading and bridge
- [ ] 8.1 `ReadingItem` and `ReadingLists` schemas; `reading_list` prompt with a FakeProvider
  generator and an eval case
  - _Requirements: 7.1, 7.2, 8.1, 8.2, 8.4_
- [ ] 8.2 `verify_reading_list()` against Open Library and Google Books, access links without
  tracking parameters, one retry when too few survive; recorded fixtures including an invented
  title
  - _Requirements: 7.3, 7.4, 7.5, 7.6, 8.3_
- [ ] 8.3 Run it at the end of stage 5; critic checklist item 9 (critic version up by one)
  - _Requirements: 7.8_
- [ ] 8.4 `ReadingItem` model, package import, Library groups, status menu, completion screen
  - _Requirements: 7.7, 8.5_
- [ ] 8.5 `bridgeReadIds` in the Level up brief and the ranking preference
  - _Requirements: 8.6_
- [ ] 8.6 Golden brief checks for reading lists in `app.eval`
  - _Requirements: 7.3, 8.1_
- [ ] 8.7 Reading list cost: 300-character reasons, replacement-only retry, catalog lookups through
  the source cache, reading lists only in the critic's first full review; effort set by the
  build-cost-reduction comparison
  - _Requirements: 10.1, 10.2, 10.3, 10.4_

## Phase 8: Edit course

- [ ] 9. Edit job on the backend
- [ ] 9.1 Shared scratch volume in compose; per-job folder; deletion in every end state; 24-hour
  sweep cron
  - _Requirements: 9.7_
- [ ] 9.2 `POST /v1/edits` (multipart), job kind `edit`, one edit per course, budget pause that
  deletes scratch files
  - _Requirements: 9.6, 9.12, 9.13_
- [ ] 9.3 `extract_file` stage using the sandboxed extractor (pipeline-prompt-security task 7),
  with `pypdf` and EPUB via `zipfile`, the server-side file checks and `file_rejected`
  - _Requirements: 9.3_
- [ ] 9.4 `map_file`, outline and writer runs for every module in scope, chapter text as data capped
  per lesson, stable IDs, change summary
  - _Requirements: 9.6, 9.8, 9.10_
- [ ] 9.5 Fixture tests: good PDF and EPUB, encrypted, scanned, oversized, ZIP with too many
  entries; scratch deleted after success, failure, cancel and budget pause
  - _Requirements: 9.3, 9.7_
- [ ] 9.6 `MAX_EDIT_TOKENS` and `POST /v1/edits/estimate`
  - _Requirements: 9.12, 10.6, 10.12_
- [ ] 9.7 Rewrite only lessons matched to the book; outline as an `OutlinePatch` (needs
  build-cost-reduction task 2); `map_file` agreement check on two fixture books
  - _Requirements: 10.7, 10.8, 10.13_
- [ ] 9.8 Batch mode (needs build-cost-reduction task 8) with the batch deleted after its results are
  read; shared cached chapter text per module without a batch
  - _Requirements: 10.9, 10.10_
- [ ] 9.9 Critic per module, full then changes mode (needs build-cost-reduction task 3); structure
  by `outline_problems`; edit prompts in the per-prompt cost report
  - _Requirements: 10.11, 10.13_

- [ ] 10. Edit course in the app
- [ ] 10.1 `BookFileInspector` with unit tests (DRM, permissions, text layer, size, match score)
  - _Requirements: 9.3, 9.5_
- [ ] 10.2 `EditCourseSheet`: book, file, role, scope, instructions, keep-a-copy, consent, speed
  (within an hour by default, or as soon as possible), and the estimate check that asks to narrow
  the scope before upload
  - _Requirements: 9.1, 9.2, 9.4, 10.6, 10.10_
- [ ] 10.3 Progress and Review in edit mode; Accept merges, Discard leaves the course unchanged
  - _Requirements: 9.9_
- [ ] 10.4 `userOwned` source with `fileBookmark`; citations open the kept file at the locator
  - _Requirements: 9.11_
- [ ] 10.5 UI test against a mock edit job
  - _Requirements: 9.1, 9.9_
