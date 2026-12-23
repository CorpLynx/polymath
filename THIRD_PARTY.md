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

No Swift packages. The app, PolymathCore and PolymathData use only Apple frameworks (SwiftUI, SwiftData, WebKit, SafariServices, Foundation, Security, Observation, UserNotifications).

Bundled web assets for the offline lesson renderer, in `ios/Polymath/Resources/LessonRenderer/vendor/` with each project's LICENSE file next to it:

| Asset | Version | Purpose | License |
| --- | --- | --- | --- |
| markdown-it | 15.2.0 | Markdown (CommonMark + tables) | MIT |
| KaTeX, including its fonts and the mhchem extension | 0.19.1 | Math and chemistry notation | MIT |
| js-yaml | 5.6.1 | YAML inside lesson blocks | MIT |

## Ported code

| Source | Used for | License |
| --- | --- | --- |
| py-fsrs 6.3.4 (Open Spaced Repetition) | `ios/PolymathCore/Sources/PolymathCore/Engine/FSRS.swift` is a Swift port of its scheduler | MIT |

py-fsrs license:

```
MIT License

Copyright (c) 2022 Open Spaced Repetition

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The FSRS test vectors were generated with py-fsrs 6.3.4 (`shared/fixtures/fsrs/generate.py`), used only to produce the fixture.

## Course content

The bundled sample course links to and cites these sources without copying them. Lesson text is original.

| Source | Use | License |
| --- | --- | --- |
| OpenStax *Chemistry 2e* (Flowers, Theopold, Langley, Robinson) | Core text, linked by section, not copied | CC BY-NC-SA 4.0 |
| PhET Interactive Simulations, University of Colorado Boulder | Linked simulations | CC BY 4.0 |
| Crash Course Chemistry (YouTube) | Embedded videos, not stored | Standard YouTube License |

## Build tools

| Tool | Purpose | License |
| --- | --- | --- |
| XcodeGen | Generates `ios/Polymath.xcodeproj` from `ios/project.yml` | MIT |
| *Latin for Beginners*, Benjamin L. D'Ooge (Project Gutenberg) | Latin test fixture's core text, linked | Public domain in the USA |
| Caesar, *De Bello Gallico* I (The Latin Library, Latin Wikisource) | Latin test fixture: first sentence quoted, text linked | Public domain |
