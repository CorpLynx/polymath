# Polymath

An iPhone app that turns any subject into a structured course with spaced review, mastery checks and an AI tutor, backed by a small Python server that runs the AI course-building pipeline.

- Spec: [`docs/SPEC.md`](docs/SPEC.md), split per section in [`docs/spec/`](docs/spec/README.md) (regenerate with `scripts/split_spec.py`)
- Choices the spec leaves open: [`DECISIONS.md`](DECISIONS.md)
- Dependencies and licenses: [`THIRD_PARTY.md`](THIRD_PARTY.md)

## Status

M0 (Foundations), backend and iOS core done; the Xcode project waits for Xcode.

| M0 item | State |
| --- | --- |
| Monorepo layout; `docker compose up` starts api, worker, postgres, redis | Done |
| Token auth, `GET /health`, `GET /v1/providers` (Claude only) | Done |
| Settings saves server URL and token; Test connection succeeds and fails clearly | Logic and tests done in PolymathCore; SwiftUI screen waits for Xcode |
| Xcode project builds | Waiting for Xcode |
| CI runs pytest and the iOS unit tests | Workflow written (`.github/workflows/ci.yml`); runs once the repo is pushed to GitHub |

## Layout

```
backend/            FastAPI API, arq worker, Alembic migrations, tests, compose stack
ios/PolymathCore/   Swift package: networking, settings state, pure logic (tests run without Xcode)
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

## iOS core

```sh
cd ios/PolymathCore && scripts/test.sh
# against a running server:
POLYMATH_IT_URL=http://192.168.254.39:8000 POLYMATH_IT_TOKEN=pm_... scripts/test.sh
```
