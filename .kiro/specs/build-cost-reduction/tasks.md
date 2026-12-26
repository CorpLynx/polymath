# Implementation plan: Lower course build costs without lowering quality

Measure first, then remove waste, then tune. Every task that changes a prompt raises its version.
Every task marked **(quality bar)** needs a comparison run against the baseline before it is kept.
Backend checks run on dev-vm with `scripts/check-backend.sh`; eval runs use real tokens, so note
their cost in `DECISIONS.md` with the result.

---

## Phase 1: Measure

- [ ] 1. Cost reporting
- [x] 1.1 Migration 0004: `model_usage` gains `stage`, `round`, `attempt` (first, repair,
  cutoff_retry), `reply_chars`, `batch`, `problem_categories`
  - _Requirements: 1.2, 1.4, 8.5_
- [x] 1.2 `cost()` from `providers.yaml` prices, including cache reads and writes, web search and
  batch rates; `GET /v1/admin/usage?jobId=` per stage, prompt and round
  - _Requirements: 1.1_
- [x] 1.3 Repair and cut-off flags and problem categories (IDs and numbers removed) from
  `complete_structured`
  - _Requirements: 1.2, 1.4_
- [x] 1.4 Critic stage output: issue counts per round by kind, severity and target; lessons rewritten
  per round
  - _Requirements: 1.3_
- [x] 1.5 `app.eval run`: cost per build and stage, difference from the previous results; `--rubric
  all`
  - _Requirements: 1.5, 1.6_
- [ ] 1.6 Baseline run: the comparison set (Chemistry, Latin, Quantum Cryptography, Poetry) with
  `--rubric all --save-packages`, and the style eval; record cost and scores in `DECISIONS.md`.
  Run it on the same day as task 5, just before it, from the commit before Phase 2, so both runs
  see the same sources. (The 2026-12-24 "after" run used the current build code but saved only
  token totals and one graded lesson per course, so it can't serve as this baseline.)
  - _Requirements: 1.5, 1.6_

## Phase 2: Remove waste

- [x] 2. Outline patches
- [x] 2.1 `OutlinePatch` schema and pure `apply_patch` with unit tests
  - _Requirements: 2.1, 2.2_
- [x] 2.2 Revise mode in `outline.md` (version up); repair asks for a corrected patch; patch errors and
  `outline_problems` results go back together
  - _Requirements: 2.1, 2.3, 2.5_
- [x] 2.3 Critic loop uses the patch; `to_rewrite` on the patched outline; FakeProvider test that an
  outline note rewrites only the named lessons
  - _Requirements: 2.4, 2.7_
- [x] 2.4 Note in the M4 Revise task that it uses `OutlinePatch`
  - _Requirements: 2.6_

- [ ] 3. Critic reviews
- [x] 3.1 Lean critic sources and a per-prompt source field list with a test
  - _Requirements: 4.1, 4.2_
- [x] 3.2 Validator report grouped by item, each problem once
  - _Requirements: 4.3_
- [x] 3.3 Follow-up reviews in their own prompt, `critic_followup` (first reviews keep `critic` v4 as
  it was): `previous_issues`, `unchanged`, `resolved` in `CriticFollowUpReport`; stable inputs before
  `@cache`
  - _Requirements: 3.1, 3.2, 3.3, 3.4_
- [ ] 3.4 1-hour cache TTL flag in the provider layer, used for the critic prefix (deferred: see
  `DECISIONS.md`, "Build cost: Phase 2"; decide with round timings from the comparison runs)
  - _Requirements: 3.4_
- [x] 3.5 Loop ends without another full review when a later review finds nothing blocking;
  leftovers from the last review's open issues
  - _Requirements: 3.5, 3.6_

- [ ] 4. Format checks
- [ ] 4.1 Collect critic `format` issues from the next comparison run (eval runs keep issue text since
  task 15; list them with `app.eval issues <results> --kind format`); add a validator rule for each one a
  program can detect
  - _Requirements: 5.1_
- [ ] 4.2 Critic prompt lists the rules the validator enforces (version up)
  - _Requirements: 5.2_
- [x] 4.3 Fix the `estMinutes` message to "10 to 30"
  - _Requirements: 5.4_

- [x] 5. Comparison run for Phase 2 **(quality bar)**; confirm format issues are at most one per
  build and record the saving. First run 2026-12-25: cost −49%, style eval failed with both review
  modes in one prompt. Split re-check the same day: passes, cost −47% ($14.03 → $7.40); format
  issues 5 in four builds, all minor
  - _Requirements: 2.7, 4.4, 5.3_

- [x] 6. Kept calls on retry
- [x] 6.1 Migration 0005: `job_calls` table; request-hash key in `ctx.structured`; cleared when the
  stage is saved and with the job
  - _Requirements: 7.1, 7.2, 7.3, 7.4_
- [x] 6.2 Test: the last lesson fails once and the retry makes one `lesson_writer` call
  - _Requirements: 7.5_

## Phase 3: Tune

- [ ] 7. Effort
- [ ] 7.1 `effort` in front matter and `CompletionRequest`; adapter sends `output_config.effort`;
  test for set and unset
  - _Requirements: 6.1_
- [ ] 7.2 Eval `--effort <prompt>=<level>` and `--model <role>=<model>` overrides
  - _Requirements: 6.2_
- [ ] 7.3 Sweep arms A to D **(quality bar)**; then arm E for the critic on saved drafts, with the
  90% issue-recall check
  - _Requirements: 6.3, 6.4_
- [ ] 7.4 Set the chosen effort in front matter; set `max_tokens` to at least twice the largest
  output seen; record results in `DECISIONS.md`; confirm cut-off retries under 2%
  - _Requirements: 6.5, 6.6_

- [ ] 8. Batch
- [ ] 8.1 `complete_batch` in the provider protocol; Claude adapter with the Message Batches API;
  gather fallback; repairs as normal calls
  - _Requirements: 8.1_
- [ ] 8.2 `app.eval run --batch` for module lessons and rubric calls
  - _Requirements: 8.2_
- [ ] 8.3 Later-module jobs (with M4): batch submit, cron polling, 60-minute and first-lesson
  fallbacks; first builds never batch
  - _Requirements: 8.3, 8.4_
- [ ] 8.4 Batch flag and batch prices in usage and cost reports
  - _Requirements: 8.5_

- [ ] 9. Final comparison: average cost per comparison-set build at least 40% below the Task 1.6
  baseline
  **(quality bar)**
  - _Requirements: 1.5, 6.5_

## Phase 4: Optional, after the owner decides

- [ ] 10. Rest of module 1 after Accept
- [ ] 10.1 Count discarded, revised and unchanged accepted drafts over 20 real builds; decide
  - _Requirements: 9.1_
- [ ] 10.2 If it goes ahead: build writes outline, sample lesson and gate; module content job on
  Accept; Review screen note; 3-minute target **(quality bar)**
  - _Requirements: 9.2, 9.3_

- [ ] 11. Lighter outline for later modules **(quality bar)**
- [ ] 11.1 Outline prompt writes later modules without source references or locators; module content
  job fills them; critic checks later modules for structure only
  - _Requirements: 10.1, 10.2_
- [ ] 11.2 Review screen still lists every module's lessons; comparison run
  - _Requirements: 10.3_

## Phase 5: Shared with the other specs

Task 12 can be done any time after task 1. Task 13 goes with the other specs' tasks.

- [x] 12. Lesson patch mode (also used for fact-check findings)
- [x] 12.1 `LessonPatch` schema, patch mode in `lesson_writer.md` (version up), server-side
  application with exact-match quotes and the fenced-block rule
  - _Requirements: 11.1, 11.2_
- [x] 12.2 Critic loop uses it when every blocking note is `style`; `lesson_check` and
  `substance_changes` on the patched lesson; other notes still rewrite whole
  - _Requirements: 11.3, 11.4_
- [ ] 12.3 Comparison run: patched style issues resolved at least as often as whole rewrites;
  style eval **(quality bar)**
  - _Requirements: 11.6_
- [x] 12.4 Expose patch mode for video swaps (accounts-offline-and-reading task 6.7)
  - _Requirements: 11.5_

- [ ] 13. Other specs' work
- [ ] 13.1 Outline patch, review scope, patch mode, call cache and batch as shared functions; check
  each user in the table of Requirement 12.1 calls them
  - _Requirements: 12.1_
- [ ] 13.2 Front matter role and effort for `reading_list`, `brief_check`, `map_file` and patch mode;
  `reading_list` in the effort comparison
  - _Requirements: 12.2_
- [ ] 13.3 System text size per prompt in the cost report
  - _Requirements: 12.3_
- [ ] 13.4 Count early unenrolls in the Task 10.1 measurement
  - _Requirements: 9.1_

## Phase 6: Comparison tools

- [x] 14. Replay runs: `--save-stages`, `--resume-from`, `--rerun-from`; refused for a missing file, a
  changed brief or a missing stage; replay recorded in results and noted in comparisons
  - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5_
- [x] 15. Critic issue text in eval runs only (`ctx.review_log`), `app.eval issues`, issue kinds in the
  summary; a test that real builds keep no issue text
  - _Requirements: 14.1, 14.2, 14.3_
