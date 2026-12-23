# Polymath

An iPhone app that turns any subject into a structured course with spaced review, mastery checks and an AI tutor, backed by a small Python server that runs the AI course-building pipeline.

- Spec: [`docs/SPEC.md`](docs/SPEC.md), split per section in [`docs/spec/`](docs/spec/README.md) (regenerate with `scripts/split_spec.py`)
- Choices the spec leaves open: [`DECISIONS.md`](DECISIONS.md)
- Dependencies and licenses: [`THIRD_PARTY.md`](THIRD_PARTY.md)

## Status

Current state and next steps: [`docs/STATUS.md`](docs/STATUS.md).

M0, M1 and M2 are done (iCloud sync is on; the two-device check is still open). M3 is done on the backend and in the app except a first build with a real Claude key.

| M2 item | State |
| --- | --- |
| FSRS scheduler passes reference test vectors | Done: a port of py-fsrs 6.3.4 matches all 26 reference cases (262 reviews) |
| Review UI with flip, typed answers and interval previews | Done |
| Lesson quizzes and gate quizzes with the pass rule; failed gates show missed objectives | Done |
| SessionPlanner tests cover budget limits, interleaving and gate timing | Done |
| Today with Start session, Continue, streaks and a daily reminder | Done |
| Study stats: forecast chart, retention and heatmap | Done, plus minutes per course |
| Highlights, notes and Make a card from selected text | Done (cards are written by hand until the AI endpoint exists in M3) |
| Several-courses budget split | Done |
| Active-time tracking, streak freezes and the catch-up plan | Done |

Not measured yet: the performance targets, including rating a card to the next one in under 100 ms.

## Layout

```
backend/            FastAPI API, arq worker, Alembic migrations, tests, compose stack
ios/project.yml     XcodeGen spec for Polymath.xcodeproj (edit this, then `xcodegen generate`)
ios/Polymath/       SwiftUI app: App/, Features/, Resources/
ios/PolymathTests/, ios/PolymathUITests/
ios/PolymathCore/   Swift package: PolymathCore (networking, pure logic) and PolymathData (SwiftData, Store)
ios/LessonRendererTests/  Node test for the bundled lesson renderer
docs/               SPEC.md and its per-section split
scripts/            sync-dev-vm.sh, check-backend.sh, ios-test.sh, ios-run.sh, split_spec.py
shared/             course.schema.json (generated) and fixtures/intro-chemistry (sample course source)
```

## Backend

Runs on dev-vm. Edit on the Mac, then mirror:

```sh
scripts/check-backend.sh            # sync, format (copied back here), lint, mypy, contract, sample course, pytest
scripts/check-backend.sh -x tests/test_builds.py    # extra arguments go to pytest
```

First run on a new host:

```sh
cd backend
cp .env.example .env          # set TOKEN_HASH_SECRET, POSTGRES_PASSWORD, ANTHROPIC_API_KEY, PUBLIC_BASE_URL
podman compose up -d --build  # or docker compose
scripts/smoke.sh              # health, auth, version gate, revoke, worker queue
podman compose exec api python -m app.admin create-token --name iphone --qr
```

Course quality (run before changing a prompt or model; results in `backend/eval/results/<date>.json`):

```sh
ssh dev-vm 'cd ~/src/polymath/backend && uv run python -m app.eval run --no-network'   # offline smoke run
ssh dev-vm 'cd ~/src/polymath/backend && uv run python -m app.eval run --rubric'       # real builds, needs a key
```

After changing the Pydantic schemas or the sample course source, regenerate on the VM and copy the results back:

```sh
ssh dev-vm 'cd ~/src/polymath/backend && uv run python -m app.contract write && uv run python -m tools.build_sample_course'
rsync -a dev-vm:src/polymath/shared/ shared/
rsync -a dev-vm:src/polymath/ios/Polymath/Resources/SampleCourse.json ios/Polymath/Resources/
```

Mock mode: `podman compose --profile mock up -d` also starts an API on port 8001 that serves only the FakeProvider; its builds run in the same worker with fixed sources and no network. After `--build`, add `--force-recreate` (podman compose keeps the old containers otherwise), then `podman image prune -f`.

## iOS

Build products are never kept: the scripts below build in a temporary folder and delete it when they finish.

```sh
scripts/ios-run.sh                 # build, install and launch on the iPhone 17 simulator
DEVICE=<udid> scripts/ios-run.sh   # the same on a connected iPhone with Developer Mode on
scripts/ios-test.sh                # package tests, renderer test, app and UI tests
scripts/ios-test.sh core           # PolymathCore and PolymathData (swift test)
scripts/ios-test.sh app -only-testing:PolymathUITests/StudyFlowUITests
```

`ios-run.sh` passes launch arguments to the app. Demo states use the in-memory store, so they reset on every launch:

```sh
scripts/ios-run.sh --in-memory-store --skip-onboarding                       # sample course, nothing done yet
scripts/ios-run.sh --in-memory-store --skip-onboarding --seed-due-reviews    # nine cards due for review
scripts/ios-run.sh --in-memory-store --skip-onboarding --seed-gate-ready     # module 1 gate quiz open
scripts/ios-run.sh --in-memory-store --skip-onboarding --seed-backlog        # catch-up plan offered
scripts/ios-run.sh --mock-api      # offline mock server: token pm_demo connects
```

From Xcode: open `ios/Polymath.xcodeproj`, pick the Polymath scheme and an iPhone simulator in the toolbar, and press ⌘R. Xcode keeps its own build in `~/Library/Developer/Xcode/DerivedData`; delete `Polymath-*` there when you're done.

After changing `ios/project.yml` or adding files, run `cd ios && xcodegen generate`. FSRS reference vectors: see `shared/fixtures/fsrs/generate.py`.
