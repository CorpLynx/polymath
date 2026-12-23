# Where Polymath stands

Partway through M3 (resumed 2026-12-23 after a pause). This file is the hand-off for picking back up; `DECISIONS.md` has the reasoning behind every choice.

## Done

| Milestone | State |
| --- | --- |
| M0 Foundations | Done |
| M1 Data, Courses and Lesson | Done. iCloud sync is on (team `LXU355Z8Z9`); the two-device check is still open |
| M2 Study engine and Today | Done |
| M3 Course builder v1 | Done except a first build with a real Claude key (below) |

**M3**
- **Source adapters** (`backend/app/sources/`): OpenStax, LibreTexts, Open Library, Gutendex, arXiv, Wikipedia and Wikibooks, YouTube, Brave/Tavily web search, plus fixed sources for mock builds. Also the denylist, URL and video verification, and the cache.
- **Provider layer** (`backend/app/providers/`): Claude adapter, structured output with one repair call, retries, fallback chain, usage logging and the budget check, FakeProvider with generators for every pipeline prompt.
- **Prompts** (`backend/app/pipeline/prompts/`): 14 calls (the spec's 12, plus `gate_quiz` and `eval_rubric`); `outline` and `lesson_writer` are version 2.
- **Pipeline** (`backend/app/pipeline/`): the 8 stages, the runner (saved outputs, resume, retry once, budget pause, cancel), the critic loop.
- **Jobs and worker:** migration 0003, dispatch with 2 builds per token, the arq task, crons for dispatch and purge.
- **API:** intake and placement; `POST/GET/DELETE /v1/builds`, `/package`, `/retry`, `/events` (SSE); `GET /v1/admin/usage`.
- **Eval harness:** `python -m app.eval run` for the five golden briefs; CI runs the offline smoke run.
- **iOS Build tab:** intake, placement, brief, progress over SSE, review with Accept and Discard, drafts, the build-finished notification.
- **Checked end to end:** a mock build on dev-vm through api-mock (port 8001) with Postgres, Valkey and the worker; and the app's own client against it (`LiveBuildTests`).

## Next

1. **A real build.** Put `ANTHROPIC_API_KEY` in `~/src/polymath/backend/.env` on dev-vm, recreate the stack, create a token, connect the simulator app to `http://192.168.254.39:8000`, and build a course. Then run `uv run python -m app.eval run --rubric` (about an hour; it costs real tokens) and read each golden course's sample lesson.
2. **M4** (tuning and adaptive content: `POST /v1/content/module` for later modules, revise, item regeneration), **M5** (tutor, grading, critique), **M6** (more providers), **M7** (polish, APNs, TestFlight).

## Waiting on Brandon

- **Two-device sync check:** needs two devices on the same iCloud account. Brandon's iPhone refuses app installs ("prohibited by ManagedConfiguration"), so it waits for TestFlight, or two simulators signed into iCloud. For now all iOS work is on the simulator.
- **`ANTHROPIC_API_KEY`** in `~/src/polymath/backend/.env` on dev-vm, for real intake and builds. Optional: `YOUTUBE_API_KEY` and a Brave or Tavily key for video and web search.
- **APNs key (later, M7):** a .p8 key from the developer portal (Certificates, Identifiers & Profiles → Keys) for build-finished pushes. Until then the app polls in the background.
- **Model choice:** the spec's Claude 5.5 models are current, but `claude-sonnet-5-6` and `claude-opus-5-6` now exist. Stay on 5.5 or move to 5.6.

## Open questions

- **Gutendex is very slow** (65–166 s per request, with 503s), so with the 10 s timeout the Gutenberg adapter returns nothing. It needs a longer timeout just for Gutenberg, or the Gutenberg catalog files directly.
- **Brief validation differs:** the iOS brief form requires a goal, but the backend's `Brief` accepts an empty one. Make them agree.
- **No Settings toggle yet** for build-finished notifications (the profile flag exists).
- **A paused (`needs_input`) build can only be retried or discarded.** The spec's "narrow the scope" option needs an endpoint that changes the brief; retrying with the same budget pauses again.

## How to resume

- **Backend:** `scripts/check-backend.sh` (sync, every check, pytest on dev-vm). Stack: `podman compose --profile mock up -d --build --force-recreate` (the mock API is on 8001), then `podman image prune -f`.
- **iOS:** use `scripts/ios-test.sh` and `scripts/ios-run.sh` (`DEVICE=<udid>` for an iPhone). They build in a temporary folder and delete it. See README.
- **Build products are never kept.** The rule is in `~/Desktop/repo/.kiro/steering/polymath-builds.md`.
