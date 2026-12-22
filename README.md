# Polymath

An iPhone app that turns any subject into a structured course with spaced review, mastery checks and an AI tutor, backed by a small Python server that runs the AI course-building pipeline.

- Spec: [`docs/SPEC.md`](docs/SPEC.md), split per section in [`docs/spec/`](docs/spec/README.md) (regenerate with `scripts/split_spec.py`)
- Choices the spec leaves open: [`DECISIONS.md`](DECISIONS.md)
- Dependencies and licenses: [`THIRD_PARTY.md`](THIRD_PARTY.md)

## Status

M0 and M2 are done. M1 is done except iCloud sync, which waits for the Apple Developer team to become active.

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
scripts/            split_spec.py, sync-dev-vm.sh
shared/             course.schema.json (generated) and fixtures/intro-chemistry (sample course source)
```

## Backend

Runs on dev-vm. Edit on the Mac, then mirror:

```sh
scripts/sync-dev-vm.sh
ssh dev-vm 'cd ~/src/polymath/backend && uv run pytest'
```

First run on a new host:

```sh
cd backend
cp .env.example .env          # set TOKEN_HASH_SECRET, POSTGRES_PASSWORD, ANTHROPIC_API_KEY, PUBLIC_BASE_URL
podman compose up -d --build  # or docker compose
scripts/smoke.sh              # health, auth, version gate, revoke, worker queue
podman compose exec api python -m app.admin create-token --name iphone --qr
```

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy app tests tools && uv run pytest`.

After changing the Pydantic schemas or the sample course source, regenerate on the VM and copy the results back:

```sh
ssh dev-vm 'cd ~/src/polymath/backend && uv run python -m app.contract write && uv run python -m tools.build_sample_course'
rsync -a dev-vm:src/polymath/shared/ shared/
rsync -a dev-vm:src/polymath/ios/Polymath/Resources/SampleCourse.json ios/Polymath/Resources/
```

Mock mode: `podman compose --profile mock up -d` also starts an API on port 8001 that serves only the FakeProvider.

## iOS

Open `ios/Polymath.xcodeproj`. After changing `ios/project.yml` or adding targets, run `cd ios && xcodegen generate`. New source files inside existing folders are picked up by regenerating too.

```sh
cd ios
xcodebuild test -project Polymath.xcodeproj -scheme Polymath -destination 'platform=iOS Simulator,name=iPhone 17'
# also check against a running server, from inside the app (App Transport Security applies):
TEST_RUNNER_POLYMATH_IT_URL=http://192.168.254.39:8000 TEST_RUNNER_POLYMATH_IT_TOKEN=pm_... xcodebuild test ...
# PolymathCore alone, fast, on macOS:
cd PolymathCore && scripts/test.sh
```

Package tests: `cd ios/PolymathCore && swift test` (FSRS vectors: `/tmp/fsrsref/bin/python shared/fixtures/fsrs/generate.py`, see the file for setup). Renderer test: `node ios/LessonRendererTests/render.test.js`.

Launch with `--mock-api` (Scheme > Run > Arguments) to run against the built-in mock server: the token `pm_demo` connects, anything else is rejected, and a host containing `unreachable` fails as if the server were down.
