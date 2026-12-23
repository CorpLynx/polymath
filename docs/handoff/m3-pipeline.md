# M3 part B: the course-build pipeline (task description)

Done on 2026-12-23 (see DECISIONS.md, "M3 part B", for what was built and where it differs). Kept for reference.

The next piece of work. A run of it was cancelled early. Its partial files are on the branch `wip/m3-pipeline` (untested).

Read first: `docs/spec/12-course-builder-pipeline.md`, `13-prompt-contracts.md`, `14-content-sourcing.md`, `16-backend-api.md`, `17-api-events-and-errors.md`, `06-state-machines.md`, `09-lesson-content-format.md`, `20-versioning-and-migrations.md` (course package part), `22-testing-evaluation-and-observability.md`, `24-milestones.md` (M3 and the quality bar), and `DECISIONS.md`.

Build on, don't rewrite:
- `app/providers/*`: `complete_structured(check=…)`, `UsageMeter`, `MeteredProvider`, `BudgetExceeded`, `ProviderRouter`, FakeProvider and its fixtures
- `app/pipeline/prompts.py` and `prompts/*.md`
- `app/schemas/pipeline.py`: `ObjectiveGraph`, `RankedSources`, `Outline` (with `to_modules`/`to_course_info`), `LessonContent` (with `apply_to`), `CriticReport`, `RevisionPatch`
- `app/schemas/jobs.py`: the iOS app already implements this contract. Additive changes only.
- `app/sources/*`, `lessonformat.py`, `package_check.py`, `statemachines.py`

## Build

1. **Storage.** Migration 0003_jobs, with `alembic/env.py` importing `app.sources.cache`.
   - `jobs`: id `j_<random>`, token_id, kind, status, stage, progress, input, result (the package), stage_outputs (each stage's saved output, for resume), error, tokens_in, tokens_out, parent_id, created_at, updated_at, expires_at.
   - `job_events`: job_id, seq, event, data, created_at, unique on (job_id, seq).
   - Every status change goes through `JobStatus.transition`.
   - A periodic arq cron purges packages after `PACKAGE_RETENTION_DAYS` (30) and calls `PostgresCache.purge_expired()`.
2. **Pipeline** (`app/pipeline/`).
   - `BuildContext` holds the job, brief, provider (ProviderRouter wrapped in MeteredProvider), http client, cache, settings and `emit(stage|warning)`.
   - Each stage module is `async def run(ctx) -> StageResult`, idempotent, and saves its output. The runner resumes from the first stage without saved output.
   - The stages:
     - brief: archetype and total hours
     - curriculum_map: Bloom levels and prerequisites; objectives known from placement or the previous course are dropped
     - discover_sources: adapters in parallel, 10–30 candidates per objective cluster
     - verify_rank: verify, denylist, rank, one core text, rejected sources recorded
     - outline: 4–12 modules, lessons of 10–25 minutes, the archetype mix, every lesson tied to at least one objective and source ref, a capstone last, a warning when the hours exceed the target date
     - write_module: module 1 in full, with the lesson-format validator as `check=`; lesson quizzes, cards, a gate pool twice the gate's question count covering every objective, rubrics
     - critic: at most 2 rounds back to write_module or outline; leftovers become warnings
     - package: stable ids, `buildReport.stages` (StageRecord), tokens, `package_check` with no errors
   - Server-side copyright and safety checks: a safety callout where materials carry risk, copyrighted quotes over about 50 words flagged, and no denylisted URL can ever reach the package.
3. **Worker.** arq task `run_build(job_id)`.
   - At most 2 builds run at once per token; the rest wait and report `queue_position`.
   - `BudgetExceeded` → `needs_input` with `budget_exceeded`.
   - A stage that fails twice → `failed` with `stage_failed`.
   - Cancellation is checked between stages.
4. **API** (`app/api/builds.py`), matching `app/schemas/jobs.py`:
   - `POST /v1/builds` (202; `invalid_brief` with field errors; safety backstop)
   - `GET /v1/builds/{id}` (all 8 stages; `job_not_found` for other tokens' jobs)
   - `GET /v1/builds/{id}/events`: SSE through sse-starlette, with `id: <seq>`, events `stage|warning|done`, replay after `Last-Event-ID` (header or query), live events, a `: ping` every 15 s, and the stream closes after `done`.
   - `GET /v1/builds/{id}/package` (409 until it succeeds; `X-Client-Schema` ≠ 1 → 406)
   - `DELETE /v1/builds/{id}` (204)
   - `POST /v1/builds/{id}/retry` (same id, from the last finished stage)
   - `GET /v1/admin/usage` (admin token only; tokens and estimated cost per day and provider, with prices in providers.yaml)
5. **Mock mode end to end.** `podman compose --profile mock up` builds with the FakeProvider and no key.
   - Add a mock worker or route mock jobs to their own queue.
   - Add FakeProvider generators for curriculum_map, source_rank, outline, lesson_writer and critic that produce a `package_check`-clean package for any brief.
   - Use a fake source adapter with fixed open sources (from `shared/fixtures/intro-chemistry/course.yaml`) and skip live verification.
6. **Eval harness.** `python -m app.eval run [--provider NAME] [--no-network]` builds the five golden briefs: Intro Chemistry, Beginner Latin, Quantum Cryptography from scratch, Photography, Writing Poetry.
   - Automated checks:
     - schema and `package_check` errors and warnings
     - denylist, and every link verified
     - gates cover every objective
     - prerequisites come first (linear algebra and probability before BB84)
     - lesson format
     - hours within 25%
     - critique lessons in the craft courses
   - An optional model-graded rubric (accuracy, level fit, clarity, source quality, 1–5) run on a different role from the writer.
   - Results go to `backend/eval/results/<date>.json` and are compared with the last run. With the FakeProvider it runs offline (the CI smoke test).
7. **Tests**, offline: every stage, resume, critic limit, budget, cancel, retry, queueing, SSE format and replay and ping, package statuses, isolation between tokens, purge, admin auth, a mock build that passes `package_check`, and the eval smoke run.

## Verify on dev-vm

1. `podman compose --profile mock up -d --build`, then create a token.
2. Against api-mock on port 8001: POST a build, stream its events, GET the job and the package, run `check_package` on it, and test reconnecting with `Last-Event-ID`.
3. Revoke the token and run `podman image prune -f`.

Then point the iOS app at it (`http://192.168.254.39:8001`) and run one build from the Build tab.

## Rules

- Only edit `backend/`.
- All of these must pass: ruff check, `ruff format --check`, strict mypy, `app.contract check`, `tools.build_sample_course --check`, the eval smoke run and pytest (478 tests before this work).
- No keys anywhere; never copy `backend/.env`. Don't leave files in /tmp. Add the CI step for the eval smoke run to `.github/workflows/ci.yml`.
