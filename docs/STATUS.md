# Where Polymath stands

Partway through M3 (resumed 2026-12-23 after a pause). This file is the hand-off for picking back up; `DECISIONS.md` has the reasoning behind every choice.

## Done

| Milestone | State |
| --- | --- |
| M0 Foundations | Done |
| M1 Data, Courses and Lesson | Done. iCloud sync is on (team `LXU355Z8Z9`); the two-device check is still open |
| M2 Study engine and Today | Done |
| M3 Course builder v1 | Part done (below) |

**M3 so far**
- **Source adapters** (`backend/app/sources/`): OpenStax, LibreTexts, Open Library, Gutendex, arXiv, Wikipedia and Wikibooks, YouTube, Brave/Tavily web search. Also the denylist, URL and video verification, and the cache (Postgres and memory, migration 0002).
- **Provider layer** (`backend/app/providers/`): Claude adapter, structured output with one repair call, retries, fallback chain, usage logging and the budget check, FakeProvider.
- **Prompts** (`backend/app/pipeline/prompts/`): all 12 calls, version 1.
- **Endpoints:** `POST /v1/intake/turn` and `POST /v1/placement`, with topic safety and rate limiting.
- **iOS Build tab:**
  - intake chat, placement quiz, brief form
  - build progress over SSE with reconnect
  - review with Accept and Discard
  - drafts in Courses
  - a build-finished notification and the `polymath://build/{jobId}` deep link
  - The whole flow works against the in-app mock (`--mock-api`).

## Next: M3 part B, the pipeline

This is the build pipeline behind `POST /v1/builds`, which the iOS app already calls:
- jobs storage
- the 8 stages
- the arq worker
- the builds API with SSE
- mock mode end to end
- the eval harness

The full task description is in `docs/handoff/m3-pipeline.md`. A run of it was cancelled early. Its few files are on the branch `wip/m3-pipeline`: a jobs migration, `app/db.py` models, `app/events.py` and `app/queue.py`. They're untested; reuse or discard them.

After that, M3 still needs:
- iOS against the real backend: point the app at dev-vm's mock API (port 8001) and run one build end to end.
- CI steps for the eval smoke run.
- A first real build with a Claude key.

Then M4 (tuning and adaptive content), M5 (tutor, grading, critique), M6 (more providers), M7 (polish and TestFlight).

## Waiting on Brandon

- **Two-device sync check:** needs two devices on the same iCloud account. Brandon's iPhone refuses app installs ("prohibited by ManagedConfiguration"), so it waits for TestFlight, or two simulators signed into iCloud. For now all iOS work is on the simulator.
- **`ANTHROPIC_API_KEY`** in `~/src/polymath/backend/.env` on dev-vm, for real intake and builds. Optional: `YOUTUBE_API_KEY` and a Brave or Tavily key for video and web search.
- **Model choice:** the spec's Claude 5.5 models are current, but `claude-sonnet-5-6` and `claude-opus-5-6` now exist. Stay on 5.5 or move to 5.6.

## Open questions

- **Gutendex is very slow** (65–166 s per request, with 503s), so with the 10 s timeout the Gutenberg adapter returns nothing. It needs a longer timeout just for Gutenberg, or the Gutenberg catalog files directly.
- **Brief validation differs:** the iOS brief form requires a goal, but the backend's `Brief` accepts an empty one. Make them agree.
- **No Settings toggle yet** for build-finished notifications (the profile flag exists).
- **The app treats a `needs_input` (budget) build as finished.** Confirm that matches the pipeline's `done` event.
- **`PostgresCache.purge_expired()`** exists but isn't scheduled. The pipeline's arq cron should call it.

## How to resume

- **Backend:** run `scripts/sync-dev-vm.sh`, then `ssh dev-vm 'cd ~/src/polymath/backend && uv run pytest -q'`. Stack: `podman compose up -d` (add `--profile mock` for the FakeProvider API on 8001), then `podman image prune -f` after rebuilds.
- **iOS:** use `scripts/ios-test.sh` and `scripts/ios-run.sh` (`DEVICE=<udid>` for an iPhone). They build in a temporary folder and delete it. See README.
- **Build products are never kept.** The rule is in `~/Desktop/repo/.kiro/steering/polymath-builds.md`.
