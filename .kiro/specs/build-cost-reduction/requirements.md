# Requirements: Lower course build costs without lowering quality

## Introduction

This spec cuts what a course build costs in model tokens. It targets work that is repeated or thrown
away, inputs a prompt doesn't use, and thinking the model does at a higher effort than a call
needs. Every change that could affect content is gated by the eval harness.

### Baseline

There has been one real Claude build so far (Intro Chemistry, beginner, 2026-12-24, before the
prompt caching commit `1e3734b`). Its `model_usage` rows, priced with `providers.yaml`:

| Part of the build | Calls | Cost |
| --- | --- | --- |
| First draft: curriculum map, source ranking, outline, 8 lessons, gate | 14 | $1.17 |
| Critic stage: 4 reviews, 2 outline calls, 13 lesson rewrites, 1 gate rewrite | 20 | $2.98 |
| **Total** | 34 | **$4.15** |

| Prompt | Calls | Input (uncached) | Output | Cost |
| --- | --- | --- | --- | --- |
| `lesson_writer` | 21 | 46k | 159k | $1.71 |
| `critic` | 4 | 407k | 61k | $1.43 |
| `outline` | 4 | 70k | 64k | $0.79 |
| `gate_quiz`, `curriculum_map`, `source_rank` | 5 | 50k | 31k | $0.22 |

What the code and the saved stage outputs show:

1. **An outline fix rewrites all of module 1.** Any critic issue outside module 1's lessons calls
   `write_outline` again from scratch. The new outline rewords lesson summaries, and `to_rewrite`
   rewrites every lesson whose fields changed beyond the title. In this build that meant 10 lesson
   rewrites (about $0.80) and a new outline ($0.42) for one round of notes.
2. **Every critic call reads the whole draft again,** about 96,000 to 108,000 tokens, with only the
   1,574-token system prompt cached.
3. **The critic gets section URLs it can't use.** It receives full `Source` objects. In this build
   53,000 of the 68,000 characters of source data were `sectionUrls`.
4. **Most output tokens are probably thinking.** Sonnet 5.5 always thinks adaptively and defaults
   to `high` effort ([effort docs](https://platform.claude.com/docs/en/build-with-claude/effort)).
   The adapter never sets `output_config.effort`. Saved lessons average about 11,000 characters of
   JSON (roughly 3,000 tokens), but `lesson_writer` returned about 7,600 output tokens per call.
   The critic returned 12,000 to 19,000 output tokens for a short list of issues.
5. **Cut-off replies are paid for twice.** The first critic call stopped at its 12,000-token limit
   and was discarded ($0.31). The outline and source ranking also hit their limits. The limits
   were raised in `e9f3265`, but high-effort thinking still pushes calls toward them.
6. **A failed stage starts over.** The runner retries a stage from its beginning, so a failure in
   the last lesson of `write_module` pays for every earlier lesson again.
7. **The remaining critic issues were format problems** (`format`, major, on `m1-gate` and
   `m1-l9`). The server's validator is the cheaper place to catch those.
8. **Nothing records why a round happened.** The critic stage saves only the issues left at the end,
   and repair calls record no reason.
9. **A wrong error message:** `outline_problems` tells the model "estMinutes must be 10 to 25"
   while the check allows 10 to 30 (`MIN_MINUTES, MAX_MINUTES = 10, 30`).

### Comparison set

Comparison runs build four of the five golden briefs in `app/eval/golden.py`, one per subject
archetype except visual craft:

| Golden brief (`--only` name) | Archetype | Brief | Why it's in the set |
| --- | --- | --- | --- |
| Intro Chemistry (`intro-chemistry`) | Conceptual science | Beginner, 20 min a day; read, watch, practice | The baseline build; math and chemistry notation; safety callouts |
| Beginner Latin (`beginner-latin`) | Language | Beginner, 20 min a day; read, practice | Typed cards, `gloss` blocks and translation exercises, which other courses don't produce |
| Quantum Cryptography (`quantum-cryptography`) | Technical and mathematical | Beginner, 30 min a day; read, practice, project | Prerequisite modules and 30 minutes a day, so likely the largest outline and critic inputs |
| Writing Poetry (`writing-poetry`) | Writing craft | Beginner, 20 min a day; read, project | Critique lessons with rubrics, and the prose the plain-style checks care most about |

Photography (`photography`) is left out. Its project and critique lessons follow the same paths as
Writing Poetry's. Its watch-heavy mix depends on YouTube checks, which change with whether
`YOUTUBE_API_KEY` is set and which videos are available that day. That adds noise to a cost
comparison without testing a different pipeline path.

The command for every comparison run:

```sh
uv run python -m app.eval run --rubric all \
  --only intro-chemistry beginner-latin quantum-cryptography writing-poetry
```

The v1 quality bar before a TestFlight release still builds all five golden briefs, Photography
included.

### Goal

Average cost per comparison-set build at least **40% lower** than the baseline measured in Task 1,
with no quality loss as defined below.

### Quality bar (applies to every requirement that can change content)

A change passes when a run of the comparison set, against a baseline run of the same
code without the change, shows all of these:

- Every automated check in `app.eval` passes as often as in the baseline.
- The mean of each rubric score (accuracy, levelFit, clarity, sourceQuality, plainStyle) over all
  module 1 lessons is no more than 0.2 below the baseline, and no course's mean for any score
  drops by 1 or more.
- Blocking issues left after the critic (`leftover`) are no more frequent than in the baseline.
- No more graded lessons have a factual error (rubric accuracy 2 or lower) than in the baseline, and
  `python -m app.eval accuracy` still passes.
- `python -m app.eval style --runs 5` passes at least as often as the recorded result (bad lesson
  9 of 10, good lesson 10 of 10, from 2026-12-24).
- Build time stays under the 10-minute target for 9 of 10 builds.

### Terminology

- **Round:** one critic review plus the rewrites its blocking issues cause.
- **Patch:** a change to a structured output that names only the items it changes.
- **Effort:** the `output_config.effort` level of a Claude call, which scales thinking and output.
- **Comparison set:** the four golden briefs that every comparison run builds (see above).
- **Arm:** one configuration in a comparison run, such as "lesson_writer at medium effort".

---

## Requirement 1: Measure cost per build

**User story:** As the server owner, I want to see what each build and each stage cost in dollars,
so that I can tell which changes save money.

### Acceptance criteria

1. `GET /v1/admin/usage` SHALL accept `jobId` and SHALL return that job's cost per stage, per
   prompt and per round, in dollars, using the prices in `providers.yaml`. Cache reads, cache
   writes and web searches SHALL be priced at their own rates.
2. Each `model_usage` row SHALL record the stage, the critic round (0 for calls outside the critic
   stage), whether the call was a repair or a cut-off retry, and the character count of the
   visible reply. Thinking SHALL be estimated as output tokens minus the reply's estimated token
   count (from its characters), for comparing configurations, not for billing.
3. The critic stage output SHALL record, for each round, the number of issues by kind, severity and
   target (lesson, gate or outline), and the number of lessons rewritten. It SHALL NOT store the
   issue text of rounds that were fixed.
4. Repair calls SHALL record the categories of the problems that caused them (the problem message
   with IDs and numbers removed), not the model's output.
5. `python -m app.eval run` SHALL report each golden build's cost, its cost per stage, and the
   difference from the previous results file.
6. The eval rubric SHALL be able to grade every module 1 lesson, not only the sample lesson
   (`--rubric all`), so the quality bar covers lessons that cost changes touch.

## Requirement 2: Patch the outline instead of rewriting it

**User story:** As the server owner, I want a critic note about the outline to change only what it
names, so that one note doesn't pay for a new outline and a rewrite of module 1.

### Acceptance criteria

1. WHEN the critic sends notes to the outline THEN the outline call SHALL return a patch that lists
   only the modules, lessons and objectives it changes, adds or removes.
2. The server SHALL apply the patch to the previous outline. Every item the patch doesn't name SHALL
   stay exactly as it was.
3. The patched outline SHALL pass `outline_problems`. When it doesn't, the repair call SHALL ask for
   a corrected patch, not a whole outline.
4. After a patch, a module 1 lesson SHALL be rewritten only when a critic note is about it, or the
   patch changed its summary, kind, length, objectives or sources, or the wording of one of its
   objectives.
5. The first outline (stage 5) SHALL still be written whole.
6. The Revise flow (M4) SHALL use the same patch format when it arrives.
7. On the comparison set, a critic round with outline notes SHALL rewrite no more module 1 lessons
   than the notes and patch name, and SHALL meet the quality bar.

## Requirement 3: Re-review only what changed

**User story:** As the server owner, I want the critic's later rounds to check the fixes, so that
each round doesn't pay to read and judge the whole draft again.

### Acceptance criteria

1. The first critic review of a build SHALL review the whole draft, as it does today.
2. Later reviews SHALL receive: the full outline, the full text of every lesson and gate rewritten
   since the last review, the blocking issues from the last review with their item IDs, and the IDs
   and titles of the lessons that didn't change.
3. Later reviews SHALL report whether each earlier issue is fixed, plus any new issue in the
   rewritten items or in the outline. They SHALL NOT report issues in unchanged items that the
   previous review didn't raise.
4. The critic's inputs that don't change between rounds (brief, level, goal, objectives, sources)
   SHALL come first in the prompt and end with a cache breakpoint. WHEN the time between two reviews
   of a build can exceed 5 minutes THEN that breakpoint SHALL use the 1-hour cache.
5. WHEN a later review finds no blocking issue THEN the stage SHALL end without another full
   review.
6. Leftover warnings SHALL be built from the last review's open issues, as today.

## Requirement 4: Send each prompt only what it uses

**User story:** As the server owner, I want prompts to carry only the fields their instructions
use, so that input tokens aren't spent on data the model ignores.

### Acceptance criteria

1. The critic SHALL receive each source as its ID, title, kind, access, license, whether it is the
   core text, and its section names. It SHALL NOT receive URLs, section URLs, authors or AI
   summaries.
2. Every prompt that takes sources SHALL get them through one function per prompt that lists the
   fields it sends, with a test that fails when a `Source` field is added to a prompt without
   being listed.
3. The validator report sent to the critic SHALL list each problem once, grouped by item.
4. These changes SHALL meet the quality bar (the critic's source checks use titles and section
   names only).

## Requirement 5: Catch format problems in code

**User story:** As the server owner, I want format problems found by the validator, so that they're
fixed by a cheap repair call inside the writing stage instead of a whole critic round.

### Acceptance criteria

1. Every critic issue of kind `format` from the eval runs SHALL be reviewed. Each one a program can
   detect SHALL get a rule in `lessonformat.py` or `package_check.py`, so `lesson_check` and
   `gate_check` catch it during writing.
2. The critic prompt SHALL say which format rules the validator already enforces and that its
   report lists their results, so the critic doesn't spend output on them.
3. On the comparison set, critic issues of kind `format` SHALL fall to at most one per build.
4. `outline_problems` SHALL state the limits it enforces: "estMinutes must be 10 to 30".

## Requirement 6: Effort set per prompt, chosen by evaluation

**User story:** As the server owner, I want each call to think as much as it needs and no more, so
that I don't pay for high-effort thinking on calls that don't benefit from it.

### Acceptance criteria

1. Each prompt's front matter SHALL accept `effort` (`low`, `medium`, `high`, `xhigh`, `max`). The
   Claude adapter SHALL send it as `output_config.effort`. Providers without an effort setting
   SHALL ignore it.
2. `app.eval run` SHALL accept `--effort <prompt>=<level>` overrides and `--model <role>=<model>`
   overrides, so arms can be compared without editing prompts.
3. A comparison SHALL be run with at least these arms: the baseline (no effort set), `medium` for
   `lesson_writer`, `outline`, `gate_quiz` and `curriculum_map`, and the same prompts on
   `claude-sonnet-5-6` at its default effort.
4. The critic SHALL keep `high` effort unless an arm with lower critic effort meets the quality bar
   and also finds at least 90% of the blocking issues the baseline critic finds on the same drafts.
5. The chosen effort per prompt SHALL be set in front matter, with the comparison's cost and scores
   recorded in `DECISIONS.md`.
6. Each prompt's `max_tokens` SHALL be at least twice the largest output seen for it in the
   comparison, so cut-offs stay rare. Cut-off retries SHALL be under 2% of calls on the
   comparison set.

## Requirement 7: A retried stage keeps finished calls

**User story:** As the server owner, I want a stage that fails partway to keep the calls that
already succeeded, so that a retry or a worker restart doesn't pay for them again.

### Acceptance criteria

1. Every validated result of `ctx.structured` within a stage SHALL be saved with the job under a key
   made of the prompt name, prompt version, provider, model, stage, critic round and a hash of the
   rendered request.
2. WHEN a stage runs again (a retry, or a worker restart) THEN a call whose key has a saved result
   SHALL return that result without a model call.
3. Saved call results SHALL be deleted when their stage finishes, and with the job.
4. Saved results SHALL hold only the validated output, never the prompt.
5. A test SHALL fail the last lesson of `write_module` once and show that the retry makes one
   `lesson_writer` call, not one per lesson.

## Requirement 8: Batch pricing for work nobody is waiting on

**User story:** As the server owner, I want background work billed at batch prices, so that work
that can wait costs half as much.

### Acceptance criteria

1. The provider layer SHALL support submitting a set of requests as one Message Batch and
   collecting the results, with the same validation and repair as normal calls. A repair call
   SHALL be made as a normal call.
2. `python -m app.eval run --batch` SHALL run the eval builds' calls through batches where the
   pipeline allows it (all the lessons of a module together; the rubric calls together).
3. WHEN later-module generation (`POST /v1/content/module`, M4) is triggered at 50% of the previous
   module THEN its lesson calls SHALL go through a batch. WHEN the batch hasn't finished within 60
   minutes, or the learner opens the module's first lesson THEN the remaining calls SHALL be made
   as normal calls.
4. First builds SHALL NOT use batches, because the learner is waiting for the draft.
5. Batch calls SHALL be recorded in `model_usage` with a `batch` flag and priced at the batch rate.

## Requirement 9 (optional, needs the owner's decision): Write the rest of module 1 after Accept

**User story:** As the server owner, I want to pay for all of module 1 only when the learner keeps
the course, so that discarded and heavily revised drafts cost less.

This changes v1 behavior: the spec says module 1 is fully generated at build time. It's worth it
only if many drafts are discarded or revised. Criterion 1 decides.

### Acceptance criteria

1. Before this is built, the backend SHALL count, over at least 20 real builds, how many drafts
   were discarded, revised or accepted unchanged, and how many accepted courses were unenrolled
   before module 1 was finished (from course unenroll reports, course-unenroll Requirement 7.7).
   This requirement SHALL go ahead only when discarded, revised and early-unenrolled courses
   together are at least 30%.
2. WHEN it goes ahead THEN a build SHALL write the outline, the sample lesson and the module 1 gate,
   review them with the critic, and show them in Review. The other module 1 lessons SHALL be written
   and reviewed in a module content job that starts on Accept.
3. The Review screen SHALL say that the rest of module 1 is written after Accept, and the first
   non-sample lesson SHALL be ready within 3 minutes of Accept.

## Requirement 10 (optional, needs the owner's decision): A lighter outline for later modules

**User story:** As the server owner, I want later modules outlined in less detail until they're
written, so that every outline call and every critic review reads and writes less.

### Acceptance criteria

1. The first outline SHALL write module 1 in full and later modules as titles, summaries, objective
   IDs and lesson titles with kinds and minutes. Source references and locators for later modules
   SHALL be filled in by the module content job that writes them.
2. The critic SHALL check later modules for structure only (objective coverage, order, time).
3. This SHALL meet the quality bar, and the Review screen SHALL still show every module's lessons.

## Requirement 11: Patch lessons for wording fixes

**User story:** As the server owner, I want a lesson with only wording notes to be fixed in place,
so that a few reworded sentences don't pay for a whole new lesson.

Today a lesson whose notes are all style notes is rewritten whole, then compared with the earlier
draft, and the rewrite is thrown away if its citations, code or answers changed. A whole lesson is
about 7,600 output tokens (about $0.08). A patch that changes a few passages should be a few hundred.

### Acceptance criteria

1. WHEN every blocking note for a lesson is of kind `style` THEN its rewrite SHALL use
   `lesson_writer`'s patch mode, which returns `replacements: [{quote, replacement}]` for the
   passages the notes name, instead of a whole lesson.
2. Each `quote` SHALL match exactly one passage in the earlier draft. The server SHALL apply the
   replacements. A quote that matches no passage or more than one SHALL be a patch error returned in
   the repair call.
3. The patched lesson SHALL pass `lesson_check` and the existing `substance_changes` check. When it
   doesn't, the earlier draft SHALL stay, as it does today.
4. Notes of any other kind SHALL still get a whole rewrite, because they can need a lesson to be
   restructured.
5. Other specs that change a few passages of a lesson SHALL use the same mode (for example the video
   swaps in accounts-offline-and-reading Requirement 10.5).
6. In the comparison runs, the critic's next review (Requirement 3) SHALL mark style issues fixed by
   a patch as resolved at least as often as style issues fixed by a whole rewrite in the baseline,
   and the style eval and quality bar SHALL hold.

## Requirement 12: Savings shared with the other specs

**User story:** As the server owner, I want the other specs' AI work to use the same savings, so
that new features don't bring back the costs this spec removes.

### Acceptance criteria

1. The outline patch (Requirement 2), changes-mode critic (Requirement 3), lesson patch mode
   (Requirement 11), kept calls on retry (Requirement 7), batches (Requirement 8) and per-prompt
   effort (Requirement 6) SHALL be built as shared pipeline features, not as code inside the build
   stages. They SHALL be used by:

   | Work | Savings used |
   | --- | --- |
   | Revise (M4) | Outline patch, changes-mode critic, lesson patch mode for wording-only notes |
   | Edit course (accounts-offline-and-reading Requirement 10) | Outline patch, per-module changes-mode critic, batch, kept calls |
   | Later-module jobs (M4) | Batch, kept calls |
   | Video swaps | Lesson patch mode |
   | Jobs paused at unenroll (course-unenroll Requirement 7) | Kept calls, so resuming doesn't repeat them |
   | Red-team eval (pipeline-prompt-security Requirement 14.8) | Batch, saved stage outputs |

2. Every prompt the other specs add SHALL declare its role and effort in front matter and SHALL be
   in the per-prompt cost report:

   | Prompt | Role and effort | How it's chosen |
   | --- | --- | --- |
   | `reading_list` | planner | In the effort comparison, because learners see its choices |
   | `brief_check` | fast, `low` | A check, not content; red-team tier 1 covers it |
   | `map_file` | fast, `medium` | Kept only while it agrees with the hand-made mapping on 90% of chapters |
   | `lesson_writer` patch mode | writer, the effort chosen for `lesson_writer` | Requirement 11.6 |

3. The per-prompt cost report SHALL show each prompt's system text size, so the text the security
   spec adds is visible next to its cost.

## Requirement 13: Replay runs

**User story:** As the server owner, I want comparison runs to start from saved stages, so that two
arms are compared on the same curriculum, sources and outline and only the stages under test are paid
for again.

### Acceptance criteria

1. `app.eval run --save-stages` SHALL save, for each course, the golden brief and every stage's saved
   output in `<stem>-stages/<course>.json`.
2. `app.eval run --resume-from <folder> --rerun-from <stage>` SHALL start each course from the saved
   outputs of the stages before `<stage>` and run the rest.
3. A replay SHALL be refused, with a plain reason, when the saved file is missing, was saved for a
   different golden brief, or lacks an earlier stage. The two options SHALL only be accepted together.
4. A replay's results SHALL record where it started, and its costs SHALL cover only the stages it ran.
   The comparison SHALL say so when two runs' costs cover different stages.
5. A replay run with `--save-stages` SHALL save the replayed stages too, so its folder can be replayed
   again.

## Requirement 14: The critic's issue text in eval runs

**User story:** As the developer, I want eval runs to keep what the critic said, so that I can see
which problems cause rounds and move the ones a program can catch into the validator.

### Acceptance criteria

1. Eval runs SHALL keep every critic review's issues with their text, round and prompt in the results.
   Real builds SHALL keep counts only, as Requirement 1.3 says.
2. `python -m app.eval issues <results> [--kind <kind>]` SHALL list them.
3. The eval summary SHALL show, per course, how many issues the critic raised and of which kinds.
