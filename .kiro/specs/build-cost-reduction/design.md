# Design: Lower course build costs without lowering quality

## Overview

The work falls into three groups, done in this order:

1. **Measure** (Requirement 1): dollars per job, stage, prompt and round; a thinking estimate;
   why each round and repair happened; the rubric over all module 1 lessons. Every later change
   is judged with these numbers.
2. **Remove waste** (Requirements 2 to 5 and 7): work that is repeated or discarded, and inputs no
   instruction uses. These don't change what the model is asked to do, so they carry little
   quality risk, but they still go through the quality bar.
3. **Tune** (Requirements 6 and 8, optional 9 and 10): effort levels, batch pricing and structural
   changes, each chosen by a comparison run.

Expected effect on the baseline build, estimated from its `model_usage` rows:

| Change | Estimated saving on the $4.15 build | Why |
| --- | --- | --- |
| Outline patch (R2) | $0.90 to $1.10 | No new 69-lesson outline and no rewrite of the 10 lessons the notes didn't name |
| Re-review changes only (R3) | $0.40 to $0.60 | Two later reviews read about a third of the draft, with the stable prefix cached |
| Lean critic sources (R4) | about $0.10 | About 15,000 fewer tokens per critic call |
| Format checks in code (R5) | $0 to $0.40 | Fewer rounds; depends on how often format issues start one |
| Effort per prompt (R6) | $0.50 to $1.00 | Depends on the comparison; thinking looks like 40 to 60% of Sonnet output |
| Kept calls on retry (R7) | $0 normally; up to a stage's cost on a failure | Only when a stage fails |
| Batch (R8) | Half of later-module and eval cost | Not first builds |
| Lesson patch mode (R11) | About $0.07 per wording-only rewrite | Depends on how many rewrites are style-only; the round counts from R1 tell |

The first four together should take a build like the baseline from $4.15 to about $2.50 before any
effort change.

## Design decisions

### D1: Outline patches are operations, applied and checked by the server

```python
class OutlinePatch(APIModel):
    update_modules: list[ModulePatch] = []     # id plus only the fields that change
    update_lessons: list[LessonPatch] = []     # id plus only the fields that change
    add_lessons: list[NewLesson] = []          # module id, position, full lesson
    remove_lessons: list[str] = []
    move_lessons: list[LessonMove] = []        # lesson id, new module id, new position
    reworded_objectives: list[RewordedObjective] = []
    change_summary: str
```

`apply_patch(outline, patch) -> Outline` is pure and unit tested. Unknown IDs, duplicate IDs and
removing the capstone are patch errors returned to the model in its repair call, together with any
`outline_problems` result for the patched outline. The revision prompt is a mode of `outline.md`
(input `mode: revise`, `previous_outline` as data, `revision_notes`) rather than a new prompt, so
the shared instructions stay in one file. Its version goes up by one.

`to_rewrite` then compares the old and patched lesson: because unchanged lessons are copied, a
summary only differs when the patch changed it.

Alternative considered: keep whole-outline revisions and loosen `to_rewrite` to ignore summary
changes. Rejected, because the lesson writer reads the summary, so ignoring a real change would
leave a lesson that no longer matches its outline entry. The patch also saves the outline's own
output, which is about $0.40 per revision.

### D2: Later reviews have their own prompt

Follow-up reviews use `critic_followup.md`, with output `CriticFollowUpReport` (the critic's report plus
`resolved`, the ids of earlier issues now fixed). First reviews keep `critic.md` v4 unchanged; both include
the checklist and reporting rules from shared parts. A first version put both modes in one prompt, and the
style eval caught fewer style problems in first reviews (2026-12-25 comparison, see `DECISIONS.md`), so the
modes were split to keep the first review's text exactly as measured. The follow-up's draft input holds the
full outline, the lessons and gate rewritten since the last review or named by an earlier issue, and
`unchanged: [{id, title}]`.

Prompt order, with the breakpoint marked by the existing `@cache` line:

```
level, goal, brief, objectives, sources        <- same every round
@cache
previous_issues, draft, validator_report
```

The loop in `critic.py` keeps its shape: review, route blocking issues, rewrite, repeat up to
`MAX_ROUNDS`. Only `review()` changes what it sends and which prompt it uses.

1-hour cache: the Anthropic adapter's `cache` part flag becomes `cache: "5m" | "1h"`. The critic
prefix uses `1h` because a round's rewrites can take longer than 5 minutes. Writing a 1-hour cache
costs twice the input price instead of 1.25 times. With a 20,000 to 25,000-token prefix read in at
least two later reviews, it still costs less than sending the prefix uncached.

### D3: Effort is per prompt, set in front matter, chosen by data

`CompletionRequest` gains `effort: Literal["low", "medium", "high", "xhigh", "max"] | None`. The
loader reads it from front matter, and eval overrides replace it. The Claude adapter sends
`output_config.effort` alongside `format`. Gemini and OpenAI-compatible adapters ignore it until
they have their own equivalent.

Sweep plan (the four-course comparison set per arm, `--rubric all`, `--batch` once Requirement 8
lands):

| Arm | Change |
| --- | --- |
| A | Baseline: no effort set (Sonnet 5.5 default, `high`) |
| B | `lesson_writer`, `gate_quiz`: `medium` |
| C | B plus `outline`, `curriculum_map`: `medium` |
| D | All roles on `claude-sonnet-5-6` (default `medium`, same price) |
| E | The best of B to D, plus `critic`: `medium`, judged by Requirement 6.4 |

Estimated cost per run of the comparison set: four builds at about $4 each before Phase 2 and
about $2.50 after, plus about $1 of rubric calls, so $18 for the baseline and about $11 for each
later run. All the runs in this spec (baseline, Phase 2 check, arms B to D, the critic check on
saved drafts and the final comparison) come to about $75, or about $40 with batch pricing.

For Requirement 6.4 the comparison runs both critic settings on the same saved drafts
(`--save-packages`), so the difference comes from the critic and not the draft.

### D4: Saved call results live in a `job_calls` table, keyed by request hash

`job_calls (job_id, key, stage, result, created_at)` (migration 0005), with the job id and key as the
primary key and rows deleted with the job. A table rather than a JSON column on `jobs`, because a module's
lessons are written in parallel and each would otherwise rewrite the same row. `ctx.structured` computes
`sha256(prompt name, version, provider, model, stage, round, schema, rendered system and messages)` and
checks the store before calling. After validation it saves the parsed output and its stage record. The runner
clears the stage's rows when the stage's output is saved. The key covers the rendered request, so a retry
with different notes or inputs makes a new call.

### D5: Batches through the provider layer

`LLMProvider` gains an optional `complete_batch(requests) -> list[CompletionResult]`. The Claude
adapter implements it with the Message Batches API (`client.messages.batches.create`, then polling
`retrieve` and reading `results`). `complete_structured_many()` validates each result and makes
repair calls as normal calls. Providers without batches fall back to `asyncio.gather` over
`complete`.

Uses:

- Eval: `write_module` and the rubric submit their calls together when `ctx.batch` is set.
- Later-module jobs (M4): submit, save the batch ID in the job, poll from the arq cron every
  minute; at 60 minutes or when the app reports the module's first lesson opened, cancel and finish
  with normal calls.

Cache breakpoints still apply inside a batch. Batches finish in any order, so the lesson writer's
warm-up wait (`cache_warmup_seconds`) doesn't apply, and cache hits within a batch aren't
guaranteed. The 50% batch discount is larger than the lost cache savings on a 3,400-token prefix.

### D6: Lesson patches are quoted replacements

```python
class LessonPatch(APIModel):
    replacements: list[Replacement]   # {quote: exact text in the earlier draft, replacement}
    off_task: OffTask | None = None   # first field, per the security spec
```

Patch mode is `lesson_writer.md` with input `mode: patch` and `previous_draft` as data, so the
lesson rules and the plain-writing standard stay in one place. Quoted replacements were chosen over
line numbers or block indexes because the critic's notes already quote the text they mean, and a
quote that no longer matches is caught as an error instead of changing the wrong line. Replacements
apply to the body, captions, card text and quiz wording. A replacement that would cross a fenced
block boundary is a patch error.

### D7: Other specs build on these features instead of their own

The edit job, Revise, later-module jobs, video swaps and resumed jobs all go through the same
`write_outline(patch=...)`, `review(scope=...)`, `write_lesson(mode="patch")`, call cache and
batch functions. Requirement 12.1 lists who uses which. Each new prompt is in the per-prompt cost
report from the start, so its cost is measured the same way as the build's.

### D9: Replay runs and issue text are eval features

Replays reuse the runner's existing resume path (`run_stages` with saved entries), so they add no new
code to the pipeline. The critic writes issue text to `BuildContext.review_log` only when the eval
harness sets it; real builds leave it None and keep counts only.

### D8: The optional requirements wait for data

Requirement 9 changes what the learner sees in Review, and Requirement 10 changes what the critic
can check. Both wait for measurements: the discard and revise rate for 9, and a comparison run for
10. Their tasks are last and marked optional.

## Components

| File | Change |
| --- | --- |
| `app/providers/base.py` | `CompletionRequest.effort`; cache flag with TTL; `complete_batch` in the protocol |
| `app/providers/anthropic.py` | `output_config.effort`; `cache_control.ttl`; batch submit and collect |
| `app/providers/usage.py` | `cost(usage, model, prices)`; batch rates |
| `app/providers/structured.py` | Repair and cut-off flags on usage rows; problem categories |
| `app/pipeline/prompts.py` | `effort` front matter; eval overrides |
| `app/pipeline/context.py`, `app/pipeline/calls.py` | Saved calls (`job_calls`); round number; `batch` flag |
| `app/pipeline/stages/outline.py` | Revise mode with `OutlinePatch` and `apply_patch` |
| `app/pipeline/stages/critic.py` | Review scope, previous issues, per-round counts, lean sources |
| `app/lessonformat.py`, `app/package_check.py` | New format rules from Requirement 5 |
| `app/pipeline/prompts/outline.md`, `critic.md` | Revise mode, changes mode, validator rules listed; versions up |
| `app/db.py` + migration | `model_usage`: `stage`, `round`, `attempt` (first, repair, cutoff_retry), `reply_chars`, `batch`, `problem_categories` (migration 0004); `job_calls` table (migration 0005) |
| `app/api/admin.py` | `jobId` breakdown |
| `app/eval/` | Cost report, `--rubric all`, `--effort`, `--model`, `--batch` |

Thinking estimate: `max(output_tokens - reply_chars / 3.5, 0)`. JSON with Markdown inside averages
about 3.5 characters per token. This is an estimate for comparing arms, not billing.

## Testing

- `apply_patch` unit tests: each operation, unknown and duplicate IDs, capstone removal, items not
  named stay byte-identical.
- Critic loop with FakeProvider: an outline note rewrites only the named lessons; a second review
  receives only changed lessons and previous issues; no third review when the second finds no
  blocking issues.
- Prompt input tests: the critic's sources contain no URLs; adding a `Source` field without listing
  it fails.
- Call cache: failing the last lesson once makes one extra `lesson_writer` call; changed notes
  produce a new key.
- Effort: the adapter sends `output_config.effort` when set and omits it when not.
- Batch: FakeProvider batch path; repair after a batch result; timeout falls back to normal calls.
- Cost report: known usage rows produce the expected dollars, including cache and batch rates.

## Open decisions

| Decision | Default here |
| --- | --- |
| Cost goal | At least 40% lower per comparison-set build |
| Move to Sonnet 5.6 | Decided by sweep arm D (STATUS.md already lists the model choice as open) |
| Requirement 9 (rest of module 1 after Accept) | Only if discards plus revisions reach 30% of 20 builds |
| Requirement 10 (lighter later modules) | Only if it meets the quality bar |
| Comparison set | Chemistry, Latin, Quantum Cryptography, Poetry; Photography left out |
| Budget for all comparison runs | About $75, or about $40 with batches |
