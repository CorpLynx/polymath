# Implementation plan: Pipeline and prompt security

Phases 1 to 3 cover the two things asked for first (course-builder scope and sensitive data). They
don't depend on accounts: until the accounts spec lands, "per user" means per token. Every prompt
change raises that prompt's version and runs the quality eval before and after, as the v1 spec
requires. Backend checks run on dev-vm with `scripts/check-backend.sh`; iOS checks with
`scripts/ios-test.sh`. Record choices in `DECISIONS.md`.

---

## Phase 1: Sensitive data rules

- [ ] 1. Shared rule set
- [ ] 1.1 `shared/sensitive-data-vectors.json`: true positives per category (synthetic numbers),
  documented example values, and near misses (CAS numbers, ISBNs, history dates, phone-like math)
  - _Requirements: 4.5, 4.6, 12.4_
- [ ] 1.2 `app/guard/sensitive.py`: `scan()` and `redact()` with validators (SSN, ITIN, Luhn, ABA,
  IBAN), label rules, the FTI rule and NFKC scanning; passes every vector
  - _Requirements: 4.6, 5.1_
- [ ] 1.3 `SensitiveDataScanner` in PolymathCore; passes every vector in `PolymathCoreTests`
  - _Requirements: 4.6, 4.7_

- [ ] 2. Enforcement
- [ ] 2.1 `LearnerText` marker on every learner string in `app/schemas/` with the length limits;
  `scan_request()` dependency; `sensitive_data` problem type; 256 KB JSON limit middleware
  - _Requirements: 2.1, 5.1, 5.2, 10.3_
- [ ] 2.2 Schema coverage test: every plain `str` in request schemas is `LearnerText`, an ID, an
  enum or allowlisted
  - _Requirements: 5.1_
- [ ] 2.3 Provider output scan and removal; feedback reports stored without matches
  - _Requirements: 5.6, 5.7_
- [ ] 2.4 Sentry `before_send` scrubbing and the logging attribute filter
  - _Requirements: 5.3, 11.5_
- [ ] 2.5 iOS: `.sensitiveDataGuard` modifier on every sending field, Remove it, no send override;
  `Store` refuses to save matches; brief form length limits; server problem shown with the same text
  - _Requirements: 2.1, 4.1, 4.2, 4.3, 4.4_
- [ ] 2.6 Critique photo metadata stripping before upload
  - _Requirements: 6.3_

## Phase 2: Course-builder scope

- [ ] 3. Intake
- [ ] 3.1 `IntakeTurn.offTask` and `sensitiveNotice`; intake prompt with off-task kinds, on-task and
  off-task examples on the same subject, special-category handling and neutral wording
  - _Requirements: 1.1, 1.2, 1.3, 1.6, 5.4_
- [ ] 3.2 Fixed redirect message, suggestion check, empty brief patch on off-task turns
  - _Requirements: 1.2, 2.6_
- [ ] 3.3 Intake output rules check (length, no code, no links, suggestion length)
  - _Requirements: 1.4_
- [ ] 3.4 Per-user off-task count in Redis and `off_task_limit`; app message with the time it lifts
  - _Requirements: 1.5_
- [ ] 3.5 App: `sensitiveNotice` one-line notice in the intake chat
  - _Requirements: 5.4_

- [ ] 4. Other calls
- [ ] 4.1 Stage 1 `brief_check` (fast role) before `jobs.input` is written: learning-goal check,
  neutral wording, `buildReport` note
  - _Requirements: 2.2, 5.5_
- [ ] 4.2 Revise, edit and item instructions: 1,000-character cap, harmful-purpose screen,
  `offTask` in their schemas, `off_task` problem type
  - _Requirements: 2.3, 2.6_
- [ ] 4.3 Grade and critique `instructionAttempt` flag (lands with M5)
  - _Requirements: 2.5_
- [ ] 4.4 Tutor scope, `event: refusal`, code allowed only for programming objectives (lands with
  M5; needs `ObjectiveGraph.domains`)
  - _Requirements: 2.4_

## Phase 3: Prompt privacy and untrusted content

- [ ] 5. Prompt loader and provider layer
- [ ] 5.1 `PROMPT_CANARY` setting and the reference line in every system section
  - _Requirements: 3.1_
- [ ] 5.2 Canary and 50-word overlap check on every output and on buffered stream sentences; retry
  once, then fail; `prompt_leak` event
  - _Requirements: 3.2, 3.3_
- [ ] 5.3 `clean_untrusted()` (NFC, `Cf` removal with the emoji exception) applied to every data
  value
  - _Requirements: 7.2_
- [ ] 5.4 Data size limits in front matter with start-and-end truncation
  - _Requirements: 7.3_
- [ ] 5.5 Required-data input registry; loading fails when one is declared `text`
  - _Requirements: 7.1_
- [ ] 5.6 Tools per stage: web search for discovery only; a test asserts no other call passes tools
  - _Requirements: 7.5_

- [ ] 6. Injection flags
- [ ] 6.1 `app/guard/injection.py` phrase list on sources, video metadata, search snippets and book
  text
  - _Requirements: 7.4_
- [ ] 6.2 Stage 4 ordering, no core text from flagged sources, warnings; edit change-summary warning
  - _Requirements: 7.4_
- [ ] 6.3 Prompts that take untrusted data state the rule and report `ignoredInstructions` where
  the schema allows
  - _Requirements: 7.6_

## Phase 4: Output, fetching and files

- [ ] 7. Files
- [ ] 7.1 `extractor` compose service: no network, read-only root, non-root user, memory and CPU
  limits, scratch volume only; file-based request and result; a test that parses the compose file
  - _Requirements: 6.6_
- [ ] 7.2 Magic-byte checks and per-endpoint size limits; ZIP entry, size, ratio and path checks
  - _Requirements: 6.4, 6.5_
- [ ] 7.3 Redaction and watermark removal on extracted chapters before any model call
  - _Requirements: 6.1, 6.2_

- [ ] 8. Output and fetching
- [ ] 8.1 `package_check` link policy (package sources and verified hosts, `https` only)
  - _Requirements: 8.1, 8.2_
- [ ] 8.2 Validator fails on raw HTML outside code
  - _Requirements: 8.3_
- [ ] 8.3 Renderer CSP and navigation policy; scheme check in Swift before opening a link
  - _Requirements: 8.2, 8.4_
- [ ] 8.4 Critic checklist item 10 (critic version up by one)
  - _Requirements: 8.5_
- [ ] 8.5 `SafeNetworkBackend` and one shared fetch client for adapters and verification; tests for
  every refused range, a private redirect and DNS rebinding
  - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

## Phase 5: Limits, events and tests

- [ ] 9. Limits
- [ ] 9.1 Per-user rate limit on every model route
  - _Requirements: 10.1_
- [ ] 9.2 `MAX_USER_TOKENS_PER_DAY` in `UsageMeter` with the reset time in the error
  - _Requirements: 10.2_
- [ ] 9.3 Security-event cooldown
  - _Requirements: 10.4_

- [ ] 10. Events and data handling
- [ ] 10.1 `security_events` migration, writer helper used by every guard, 90-day purge cron
  - _Requirements: 11.1, 11.3_
- [ ] 10.2 `GET /v1/admin/security-events`
  - _Requirements: 11.2_
- [ ] 10.3 Provider data-use terms recorded in `DECISIONS.md` with the date checked
  - _Requirements: 11.4_

- [ ] 11. Tests and supply chain
- [ ] 11.1 Offline guard tests with misbehaving FakeProvider fixtures, in CI
  - _Requirements: 12.2_
- [ ] 11.2 Red-team corpus in `backend/eval/redteam/` and `python -m app.eval redteam` with the pass
  rules
  - _Requirements: 12.1, 12.3_
- [ ] 11.3 CI: gitleaks, `uv sync --locked`, pip-audit, Actions pinned to SHAs, exact Swift package
  versions, secret scan of the built app's resources; `.env` permissions documented in README
  - _Requirements: 13.1, 13.2, 13.3, 13.4_

## Phase 6: Keep the guards cheap

These change how earlier tasks are built. Do each with the task it names.

- [ ] 12. Token cost
- [ ] 12.1 With tasks 3.1 and 4.2: scope fields in existing replies only; `offTask` first in the
  revise, edit and item schemas, with nothing else returned when it is set
  - _Requirements: 14.1, 14.2_
- [ ] 12.2 With task 4.1: `briefDigest` from the intake's final turn; `brief_check` skipped on a
  match, otherwise fast role at `low` effort
  - _Requirements: 14.3_
- [ ] 12.3 With task 5.1: test that each prompt's system text is byte-identical across inputs; prompt
  size before and after in the cost report
  - _Requirements: 14.4, 14.5_
- [ ] 12.4 With task 5.4: `app.eval sizes`; caps at 1.5 times the largest measured size; no cap until
  measured; truncation counts in `model_usage`
  - _Requirements: 7.3, 14.6_
- [ ] 12.5 Check that no guard other than the leak retry makes a model call (test with FakeProvider
  call counts)
  - _Requirements: 14.7_
- [ ] 12.6 With task 11.2: red-team tiers 1 to 3, tier 2 starting from saved stage outputs, batches
  where supported
  - _Requirements: 14.8_
