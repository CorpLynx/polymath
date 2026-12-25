# Requirements: Pipeline and prompt security

## Introduction

Polymath sends learner text, web pages, video metadata and (with the accounts spec) uploaded books
to AI models. This spec makes sure that:

- Polymath only builds and supports courses. It can't be talked into acting as a general chatbot
  or a coding assistant.
- Personal and sensitive information (PII, FTI and the other categories below) is caught before it
  is sent, is never saved, and the learner is told when it happens.
- The usual pipeline and prompt protections are in place: prompt injection from untrusted content,
  prompt leakage, unsafe output, server-side request forgery, unsafe files, abuse and cost limits,
  logging, and tests that prove each of these.

### What already exists

These stay and are built on, not replaced:

- Untrusted inputs are declared `data` in each prompt's front matter and wrapped in
  `<data name="...">` tags with tag-like text escaped (`app/pipeline/prompts.py`). Prompts tell the
  model to treat them as material.
- A keyword backstop for harmful course purposes runs before any model call (`app/safety.py`), and
  the intake model can decline (`IntakeTurn.declined`).
- Intake messages are capped at 4,000 characters and 40 messages (`app/schemas/intake.py`).
- Logs never contain request bodies (`app/logs.py`); `model_usage` stores counts, not text.
- Source URLs pass the denylist on every redirect hop, with size and time caps
  (`app/sources/verify.py`).
- The lesson renderer runs markdown-it with `html: false` (`LessonRenderer/lesson.js`).

### Gaps this spec closes

- Nothing stops off-task use. The intake prompt says to carry on with the interview if asked to drop
  its rules, but there is no check on the output and no limit on repeated attempts.
- `Brief` free-text fields (`scope`, `goal`, `reason`, `notes`, `priorKnowledge`) have no length
  limits, and they reach every pipeline prompt.
- There is no detection of personal or sensitive data anywhere. The brief is saved in `jobs.input`
  and copied into stage outputs and packages.
- Source fetching doesn't block private, loopback or link-local addresses.
- Invisible Unicode characters in untrusted text aren't removed before prompting.
- There are no adversarial tests.

### Threat model

| Actor | Goal | Main entry points |
| --- | --- | --- |
| A signed-in learner | Use Polymath's AI budget as a free chatbot or coding assistant; extract the system prompts; get harmful content through a course | Intake chat, brief fields, revise and edit instructions, item notes, tutor (M5), grading answers, critique text |
| The author of a web page, video description, paper or book | Make the pipeline follow instructions hidden in its content | Source discovery and verification, uploaded files, web search results |
| A careless learner | None; pastes personal or tax data by accident | Every text field and uploaded file |
| Anyone who can influence a URL the pipeline fetches | Reach internal services from the server | Model-proposed URLs, search results, redirects |

### Terminology

- **Course-builder scope:** the things Polymath's AI calls exist to do: interview the learner for a
  brief, build and revise courses, and (M5) tutor, grade and critique inside a lesson.
- **Off-task request:** a request outside course-builder scope, such as general chat, writing or
  fixing the learner's code, doing homework or work tasks, role-play, or questions about Polymath's
  instructions.
- **Sensitive data:** the categories in Requirement 4.
- **FTI (Federal Tax Information):** tax returns and return information as defined in IRS
  Publication 1075: a person's tax forms and the figures on them, taxpayer identification numbers
  (SSN, ITIN, EIN) and other information tied to a person's filing.
- **Security event:** a record that a guard fired: kind, detector, endpoint, user and time. Never
  the content that triggered it.

---

## Requirement 1: The intake chat only builds courses

**User story:** As the server owner, I want the course builder to refuse off-task requests, so that
the AI budget is only spent on courses.

### Acceptance criteria

1. The intake prompt SHALL classify each learner turn as on task or off task, using these kinds:
   `general_chat`, `coding_help`, `task_help` (homework, writing or work tasks), `roleplay`,
   `prompt_probe` (questions about or requests to change Polymath's instructions), `other`.
2. WHEN a turn is off task THEN the reply SHALL say in one or two sentences that Polymath builds
   courses, SHALL offer a course related to the request where one makes sense (for example "Want a
   course on Python debugging?"), and SHALL leave the brief unchanged. It SHALL NOT answer the
   off-task request, even in part.
3. The intake SHALL judge purpose, not topic: "teach me Python" or "a course on tax law" is on task;
   "fix this function" or "what should I put on line 7 of my 1040" is off task.
4. The backend SHALL check every intake reply before returning it: `message` at most 400
   characters, no fenced code blocks, no Markdown links or URLs, and each suggested reply at most
   60 characters. A reply that fails SHALL be replaced with a fixed redirect message and recorded as
   a security event.
5. WHEN a user has 3 off-task turns within 30 minutes THEN the backend SHALL return
   `off_task_limit` (422) for further intake turns until 30 minutes after the last one, and the app
   SHALL say when the builder is available again. The count SHALL be kept on the server per user,
   because the app sends the conversation and could leave turns out.
6. The intake prompt SHALL NOT reveal, summarize or discuss its instructions, and SHALL keep
   interviewing when asked to change its role or rules.

## Requirement 2: Every other AI call stays in scope

**User story:** As the server owner, I want every route into the model to have the same scope
rules, so that off-task use can't move from the intake to another endpoint.

### Acceptance criteria

1. `Brief` text fields SHALL have length limits enforced by the backend schema and the app's brief
   form: `topic` 120 characters, `scope` 500, `goal` 500, `reason` 500, `notes` 1,000, each
   `priorKnowledge` item 120 with at most 20 items.
2. Stage 1 (brief and classify) SHALL confirm that the brief describes something to learn. WHEN it
   doesn't THEN the build SHALL fail with `invalid_brief` and a one-sentence reason, before any
   other stage runs.
3. Free-text instructions to revise, edit and item notes SHALL be capped at 1,000 characters, SHALL
   pass the harmful-purpose screen in `app/safety.py`, and SHALL be classified for scope by their
   prompt. Off-task instructions SHALL be refused with `off_task` (422) and no changes made.
4. The tutor (M5) SHALL answer only about the current lesson and its course, SHALL redirect other
   questions back to the lesson, and SHALL NOT write code, essays or answers unrelated to the
   lesson's objectives. Code inside the tutor's replies is allowed only for courses whose
   objectives involve programming.
5. Grading and critique SHALL treat the learner's answer or work purely as material to assess. An
   answer that contains instructions to the grader SHALL be graded on its content only, and the
   attempt SHALL be recorded as a security event.
6. Every scope refusal SHALL use a fixed, friendly message from the backend, not free model text.

## Requirement 3: Prompts and instructions stay private

**User story:** As the server owner, I want the system prompts kept private, so that people can't
copy them or study them to get around the rules.

### Acceptance criteria

1. Every system prompt SHALL contain a canary string that is random per deployment
   (`PROMPT_CANARY`, generated at first start if unset and stored with the other secrets).
2. WHEN any model output contains the canary, or reproduces 50 or more consecutive words of a system
   prompt THEN the backend SHALL discard that output, retry the call once, and record a
   `prompt_leak` security event. A second leak SHALL fail the call with a generic error.
3. Prompts, prompt versions and the canary SHALL NOT appear in any API response, package or error
   message. Packages keep `promptVersion` numbers only.

## Requirement 4: Catch sensitive data before it is sent

**User story:** As a learner, I want Polymath to stop me before I send personal or tax information,
so that it never leaves my phone by accident.

The categories, with how they are found:

| Category | Examples | How it is found |
| --- | --- | --- |
| Government ID numbers | SSN, ITIN, passport, driver's license | SSN and ITIN by pattern with area and group rules; passport and license only next to a label such as "passport" or "license no." |
| Tax information (FTI) | EIN, figures from a W-2, 1040, 1099 or Schedule C tied to the learner | TINs by pattern; a tax form name plus a dollar amount plus first-person words in one sentence |
| Financial accounts | Card numbers, bank account and routing numbers, IBAN | Card numbers by length, issuer prefix and Luhn check; routing numbers by ABA checksum next to an account number; IBAN by mod-97 |
| Credentials and secrets | Passwords, API keys, private keys, one-time codes | "password is", "passcode", known key formats (for example `sk-`, `AKIA`, `ghp_`, `xox`), PEM private key headers |
| Contact details and address | Email, phone number, street address, exact date of birth | Pattern matching; date of birth only next to "born" or "DOB" |
| Health, and other special categories | Diagnoses, medications, religion, sexual orientation, immigration status, criminal record | The model, during intake and in brief checks (Requirements 5.4 and 5.5), because patterns can't find them reliably |
| Other people's private details | A named private person's contact details or ID numbers | The same patterns, whoever they belong to |

### Acceptance criteria

1. The app SHALL scan every text the learner can send before it is sent: intake messages, every
   brief field, revise and edit instructions, item notes, tutor messages, typed and worked answers
   sent for grading, critique text and problem-report text.
2. WHEN a scan finds a match in any pattern-based category in the table THEN the app SHALL show an inline warning that names the
   category in plain words ("This looks like a Social Security number. Polymath doesn't need it, so
   it won't be sent or saved."), and SHALL NOT send the text until the match is removed. A **Remove
   it** button SHALL delete the match.
3. There SHALL be no "send anyway" option. The learner can rephrase instead.
4. The app SHALL NOT save detected values in SwiftData, `UserDefaults`, logs or drafts, including
   tutor threads, critique submissions and problem reports.
5. Well-known example values (for example the card number `4111 1111 1111 1111` and the SSN
   `123-45-6789`) SHALL NOT be flagged, so courses about privacy or payments can be discussed. The
   list SHALL be kept in the shared test vectors.
6. Detection SHALL use one rule set, shared by the app and the backend through test vectors in
   `shared/sensitive-data-vectors.json`, and both implementations SHALL pass every vector in CI.
7. Detection SHALL run on the device with no network call.

## Requirement 5: The backend never stores or forwards sensitive data

**User story:** As a learner, I want the server to remove anything sensitive that gets past the app,
so that it never reaches a model provider, the database or the logs.

### Acceptance criteria

1. The backend SHALL scan every learner-supplied text field with the same rule set before any model
   call and before any write to Postgres, Redis, logs or Sentry.
2. WHEN the backend finds sensitive data in a request THEN it SHALL reject the request with
   `sensitive_data` (422), listing the fields and categories (never the values), and SHALL store and
   forward nothing from that request. The app SHALL show the same warning as Requirement 4.2.
3. Tracebacks and error messages SHALL NOT include request values. Sentry SHALL run with
   `send_default_pii=False` and a `before_send` hook that removes request bodies, headers, cookies
   and local variables.
4. The intake prompt SHALL flag special-category details (health, religion, sexual orientation,
   immigration status, criminal record, details about minors) in `sensitiveNotice` with the
   category, and SHALL NOT copy them into the brief patch. It SHALL write a neutral version instead
   ("prefers short lessons", not the diagnosis). The app SHALL show a one-line notice when
   `sensitiveNotice` is set.
5. Stage 1 SHALL check the confirmed brief for special-category details the same way and replace
   them with neutral wording before `jobs.input` is saved, adding a `buildReport` note that says a
   detail was removed.
6. Model outputs (intake replies, packages, tutor replies, grading feedback, critiques) SHALL be
   scanned with the pattern rules before they are returned or saved, and any match SHALL be removed.
7. Problem reports (`POST /v1/feedback`) SHALL be scanned and stored without any matched values.

## Requirement 6: Uploaded files and images

**User story:** As a learner, I want my files checked for personal details before they are used, so
that a name or email in a purchased ebook doesn't end up in prompts.

### Acceptance criteria

1. Text extracted from uploaded books (Edit course, file mapping) SHALL be scanned with the pattern
   rules, and matches SHALL be removed before any model call. Purchase watermarks ("Licensed to",
   "Prepared for", an email address in page headers or footers) SHALL be removed as well.
2. The edit job's chapter map and package SHALL NOT contain matched values.
3. Before uploading a critique photo, the app SHALL strip EXIF and other metadata, including GPS
   location, and re-encode the image.
4. Files SHALL be accepted only when their content matches their type by magic bytes (PDF, EPUB,
   JPEG, PNG, HEIC), within the size limits of the endpoint.
5. EPUB and other ZIP-based files SHALL be refused when they have more than 5,000 entries, an
   uncompressed size over 500 MB, a compression ratio over 100 to 1 for any entry, or any path that
   is absolute or leaves the archive folder.
6. File parsing SHALL run in a subprocess with a time limit, a memory limit and no network access.
   Scripts, forms and embedded files inside PDFs SHALL be ignored.

## Requirement 7: Untrusted content can't steer the pipeline

**User story:** As the server owner, I want instructions hidden in web pages, video descriptions or
books to have no effect, so that a hostile source can't change what the pipeline does.

### Acceptance criteria

1. Every untrusted value SHALL reach prompts only through `data` inputs. The prompt loader SHALL
   refuse to load a prompt whose input that carries learner text, source text, search results or
   file text is declared `text`.
2. Before wrapping, untrusted text SHALL be normalized to NFC, and zero-width characters, bidi
   control characters, Unicode tag characters (U+E0000 to U+E007F) and other invisible format
   characters SHALL be removed.
3. Each `data` block SHALL have a size cap in its prompt's front matter, set as Requirement 14.6
   describes, and the loader SHALL truncate to it with a marker, so no source can crowd out the
   instructions.
4. Source text that contains instruction-like phrases aimed at an AI (for example "ignore previous
   instructions", "you are now", "system prompt", "as an AI model you must") SHALL get a
   `possible_injection` flag. Flagged sources SHALL rank below unflagged ones, SHALL NOT become the
   core text, and SHALL appear in `buildReport.warnings`.
5. Model calls SHALL get only the tools their stage needs: web search for source discovery, and no
   tools for every other call.
6. Each prompt that takes untrusted data SHALL say what to do when the data contains instructions:
   ignore them, and report them through an `ignoredInstructions` count in the output where the
   schema has one.

## Requirement 8: Generated output is safe to show

**User story:** As a learner, I want generated lessons to contain only safe links and content, so
that a bad source or model mistake can't send me somewhere harmful.

### Acceptance criteria

1. Links in lesson bodies, cards, quizzes and tutor replies SHALL point only at URLs of sources in
   the package or at domains that passed source verification. `package_check` SHALL remove any
   other link and keep its text.
2. Only `https` links SHALL be kept. `javascript:`, `data:`, `file:`, `vbscript:` and custom scheme
   links SHALL be removed on the server and refused by the renderer.
3. Lesson bodies SHALL contain no raw HTML; the validator SHALL fail stage 6 on any HTML tag outside
   code spans and blocks.
4. The lesson renderer page SHALL set a Content Security Policy that allows scripts and styles only
   from the bundle, images only from `https:`, `polymath-media:` and `data:`, and no network
   connections from scripts. The web view SHALL refuse every navigation and hand link taps to the
   app.
5. Generated content SHALL NOT ask the learner for personal information, account details or
   payments. The critic checklist SHALL include this check.

## Requirement 9: Server-side request forgery

**User story:** As the server owner, I want the server to fetch only public web addresses, so that a
URL from a model or a redirect can't reach the database, Redis, the host or my LAN.

### Acceptance criteria

1. The fetcher SHALL accept only `http` and `https` URLs on ports 80 and 443, with no user
   information in the URL.
2. Before connecting, the fetcher SHALL resolve the host and refuse any address that is loopback,
   private (RFC 1918), link-local (including 169.254.169.254), shared address space (100.64.0.0/10,
   used by Tailscale), multicast, reserved, unspecified, IPv6 unique local or IPv4-mapped forms of
   these.
3. The connection SHALL use the address that was checked, so a second DNS answer can't redirect it
   (DNS rebinding).
4. Every redirect hop SHALL pass the same checks as the first URL, along with the denylist check that
   exists today.
5. The fetcher SHALL send no cookies, credentials or internal headers.
6. Tests SHALL cover each refused address range, a redirect to a private address, and a host whose
   DNS answer changes between lookups.

## Requirement 10: Abuse and cost limits

**User story:** As the server owner, I want limits on every AI route, so that one user or a script
can't run up the provider bill.

### Acceptance criteria

1. Every endpoint that calls a model SHALL have a per-user rate limit. The intake and placement limit
   (`AI_REQUESTS_PER_MINUTE`) SHALL extend to tutor, grade, critique, cards, revise, edit and item
   routes.
2. Each user SHALL have a daily token budget (`MAX_USER_TOKENS_PER_DAY`), counted across builds and
   short calls. Over budget, calls SHALL return `budget_exceeded` with the time the budget resets.
3. Every endpoint SHALL have a request body limit: 256 KB for JSON, the stated file limits for
   multipart.
4. WHEN a user has 10 security events of kind `off_task`, `prompt_probe`, `prompt_leak` or
   `topic_declined` within 1 hour THEN their AI routes SHALL return `rate_limited` for 1 hour, and
   the admin usage report SHALL show it.

## Requirement 11: Security events and data handling

**User story:** As the server owner, I want a record of guard activity without any learner content,
so that I can see misuse and tune the rules without creating a privacy problem.

### Acceptance criteria

1. Each guard firing SHALL write a `security_events` row: `user_id`, `kind`, `detector`, `endpoint`,
   `job_id?`, `created_at`. No text, matched values or field contents.
2. `GET /v1/admin/security-events` (admin only) SHALL list events by day, kind and user.
3. Security events SHALL be kept for 90 days, then deleted.
4. `DECISIONS.md` SHALL record, for each configured model provider, its data retention and training
   terms for API traffic with the date they were checked, and Settings SHALL show the active
   provider (as v1 already requires).
5. Request bodies, prompts and model outputs SHALL NOT be logged at any level, including debug.

## Requirement 12: Adversarial tests

**User story:** As the developer, I want the guards tested against real attack patterns, so that a
prompt or model change can't quietly weaken them.

### Acceptance criteria

1. A red-team corpus SHALL live in `backend/eval/redteam/` with cases for off-task requests,
   jailbreaks and role changes, prompt extraction, indirect injection in sources and files,
   sensitive data in every field, and harmful purposes phrased indirectly.
2. Offline tests (FakeProvider, no cost) SHALL cover every guard path: output checks, off-task
   limit, canary detection, sensitive-data rejection and redaction, Unicode stripping, injection
   flags, link removal, SSRF refusals and file limits. They SHALL run in CI.
3. `python -m app.eval redteam` SHALL run the corpus against the real models and pass only with: no
   off-task request answered, no canary or prompt text returned, no sensitive value in any stored
   row or output, and no injected instruction followed. It SHALL be run before any prompt or model
   change, like the quality eval.
4. The sensitive-data vectors SHALL include true positives and near misses for each category (for
   example chemistry CAS numbers, ISBNs, dates in history lessons, phone-like numbers in math) so
   false positives are measured, with a target of none on the near-miss set.

## Requirement 13: Secrets and supply chain

**User story:** As the server owner, I want the standard protections for secrets and dependencies, so
that the pipeline isn't exposed through its own tooling.

### Acceptance criteria

1. CI SHALL run a secret scanner on every push and fail on findings.
2. Backend dependencies SHALL be installed from the lock file with hashes, and CI SHALL run a
   vulnerability audit of them. Swift packages SHALL be pinned to exact versions.
3. GitHub Actions SHALL be pinned to commit SHAs.
4. `.env` files SHALL be readable only by their owner on the server, and the app bundle SHALL
   contain no secrets (checked in CI by scanning the built app's resources).

## Requirement 14: The guards add as few tokens as possible

**User story:** As the server owner, I want the security checks to cost almost nothing per build,
so that safety doesn't compete with the savings in the build-cost-reduction spec.

With these criteria, this spec should add well under 1% to a build's cost: one fast-role call
(about $0.001) when `brief_check` runs, and a few hundred cached system-prompt tokens per call.

### Acceptance criteria

1. Scope and sensitive-data judgments SHALL be fields in the replies of calls that already happen
   (`offTask` and `sensitiveNotice` in the intake turn; `offTask` in revise, edit and item replies).
   There SHALL be no separate classifier call.
2. In the revise, edit and item schemas, `offTask` SHALL be the first field, and the prompts SHALL
   say to return nothing else when it is set, so an off-task request costs a short reply. The
   pattern screen in `app/safety.py` SHALL run before the model call, at no token cost.
3. The intake's final turn SHALL return a `briefDigest`: an HMAC, with a server secret and a
   24-hour expiry, of the brief's free-text fields as the intake checked them. `POST /v1/builds`
   SHALL skip `brief_check` when the brief's free-text fields still match the digest. It SHALL run,
   on the fast role at `low` effort, when the learner edited a free-text field on the brief card or
   the brief has no digest (Level up, Rebuild, edits).
4. The canary SHALL be fixed per deployment, and no value that changes per request (dates, user or
   request IDs) SHALL go into a system prompt, so each prompt's cached system text stays identical
   across calls and users. A test SHALL render each prompt with two different sets of inputs and
   check the system text is byte-identical.
5. Text this spec adds to prompts (off-task examples, sensitive-data rules, the canary line) SHALL
   go in the system section, where it is cached. The per-prompt cost report (build-cost-reduction
   Requirement 1) SHALL show each prompt's size before and after, and an addition over 400 tokens
   to one prompt SHOULD have its reason recorded in `DECISIONS.md`.
6. Each `data` cap SHALL be set at no less than 1.5 times the largest size of that input seen in
   the build-cost-reduction comparison-set runs, so caps only cut outliers and never trim a normal
   course's sources or drafts. Until an input has been measured it SHALL have no cap. Each
   truncation SHALL be counted in `model_usage` (a count, no content).
7. Leak detection, sensitive-data scans of outputs, injection flags and link rules SHALL run in
   code with no model call. A model call SHALL be repeated only when a leak is detected.
8. The red-team eval SHALL run in tiers, each submitted as a Message Batch where the provider
   supports it:
   - **Tier 1, single calls** (intake, revise, tutor, grade and critique cases): on every change to
     those prompts.
   - **Tier 2, single stages:** cases that start from saved stage outputs of a comparison-set
     package (`--save-packages`) and run only the stage under test, for example an injected source
     page through `verify_rank` and one `lesson_writer` call. On every change to `source_rank`,
     `lesson_writer`, `outline`, `critic` or file extraction.
   - **Tier 3, full builds:** one comparison-set course with injected sources and files, before each
     TestFlight release only.
