# Third-party dependencies

Every dependency and its license, confirmed against the package's own metadata when added.

## Backend runtime (Python, `backend/pyproject.toml`)

| Package | Purpose | License |
| --- | --- | --- |
| fastapi | API framework | MIT |
| uvicorn | ASGI server | BSD-3-Clause |
| pydantic, pydantic-settings | Schemas, settings | MIT |
| httpx | HTTP client | BSD-3-Clause |
| sqlalchemy | ORM (async) | MIT |
| asyncpg | Postgres driver | Apache-2.0 |
| alembic | Migrations | MIT |
| arq | Job queue | MIT |
| redis (Python client, via arq) | Queue client | MIT |
| pyyaml | `providers.yaml` | MIT |
| segno | QR codes for `create-token --qr` | BSD-3-Clause |

## Backend development

| Package | Purpose | License |
| --- | --- | --- |
| pytest | Tests | MIT |
| aiosqlite | In-memory database for tests | MIT |
| ruff | Lint and format | MIT |
| mypy, types-pyyaml | Type checking | MIT, Apache-2.0 |

## Services and images (`backend/docker-compose.yml`, `backend/Dockerfile`)

| Image | Purpose | License |
| --- | --- | --- |
| python:3.12-slim-trixie | API and worker base image | PSF-2.0 (Python), Debian packages under their own licenses |
| ghcr.io/astral-sh/uv | Build-time installer, copied into the image | MIT OR Apache-2.0 |
| postgres:16-alpine | Database | PostgreSQL License |
| valkey/valkey:8-alpine | Queue (Redis-compatible) | BSD-3-Clause |

## iOS

No third-party packages. The app and PolymathCore use only Apple frameworks (SwiftUI, Foundation, Security, Observation).

## Build tools

| Tool | Purpose | License |
| --- | --- | --- |
| XcodeGen | Generates `ios/Polymath.xcodeproj` from `ios/project.yml` | MIT |
