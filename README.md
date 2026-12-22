# Polymath

An iPhone app that turns any subject into a structured course with spaced review, mastery checks and an AI tutor, backed by a small Python server that runs the AI course-building pipeline.

- Spec: [`docs/SPEC.md`](docs/SPEC.md), split per section in [`docs/spec/`](docs/spec/README.md) (regenerate with `scripts/split_spec.py`)
- Choices the spec leaves open: [`DECISIONS.md`](DECISIONS.md)
- Dependencies and licenses: [`THIRD_PARTY.md`](THIRD_PARTY.md)

## Status

M0 (Foundations) is done.

| M0 item | State |
| --- | --- |
| Monorepo layout; Xcode project builds; `docker compose up` starts api, worker, postgres, redis | Done |
| Token auth, `GET /health`, `GET /v1/providers` (Claude only) | Done |
| Settings saves server URL and token; Test connection succeeds and fails clearly | Done (UI tests against the mock API, hosted test against the real server) |
| CI runs `pytest` and the iOS unit tests | Done: [GitHub Actions](https://github.com/CorpLynx/polymath/actions) runs the backend checks and the full iOS scheme on the simulator |

## Layout

```
backend/            FastAPI API, arq worker, Alembic migrations, tests, compose stack
ios/project.yml     XcodeGen spec for Polymath.xcodeproj (edit this, then `xcodegen generate`)
ios/Polymath/       SwiftUI app: App/, Features/, Resources/
ios/PolymathTests/, ios/PolymathUITests/
ios/PolymathCore/   Swift package: networking, settings state, pure logic
docs/               SPEC.md and its per-section split
scripts/            split_spec.py, sync-dev-vm.sh
shared/             course.schema.json (generated from the Pydantic models, M1)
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

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy app tests && uv run pytest`.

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

Launch with `--mock-api` (Scheme > Run > Arguments) to run against the built-in mock server: the token `pm_demo` connects, anything else is rejected, and a host containing `unreachable` fails as if the server were down.
