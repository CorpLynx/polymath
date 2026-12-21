## Dependencies and configuration

Keep third-party code small and permissively licensed. Confirm each license in its repository before adding it, and list every dependency with its license in `THIRD_PARTY.md`.

### Dependencies

| Area | Package | Purpose |
| --- | --- | --- |
| iOS, bundled web assets | markdown-it, KaTeX with the mhchem extension | Offline lesson rendering in `WKWebView` |
| iOS, Swift Package Manager | Readium Swift Toolkit | EPUB reading (SHOULD; PDF uses PDFKit) |
| iOS, Swift Package Manager | An FSRS Swift implementation from open-spaced-repetition, or an in-house port | Card scheduling |
| Backend | fastapi, uvicorn, pydantic, httpx, sse-starlette | API and streaming |
| Backend | arq, redis, sqlalchemy (async), asyncpg, alembic | Jobs and storage |
| Backend | anthropic, google-genai, openai | Provider SDKs |
| Backend | trafilatura (or similar) | Extracting article text and titles during source verification |
| Backend | pytest, respx, ruff, mypy | Tests, lint, types |

No other iOS packages without a recorded reason in `DECISIONS.md`. Apple frameworks are preferred over third-party ones.

### Backend environment (`.env.example`)

| Variable | Purpose | Default |
| --- | --- | --- |
| `DATABASE_URL`, `REDIS_URL` | Storage and queue | compose services |
| `DEFAULT_PROVIDER` | Provider when the app sends none | `anthropic` |
| `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY` | Provider keys; a provider is enabled only when its key is set | none |
| `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY` | Local models or gateways | none |
| `YOUTUBE_API_KEY` | Video search and details | none |
| `SEARCH_API_PROVIDER`, `SEARCH_API_KEY` | Web search for providers without built-in search (`brave` or `tavily`) | none |
| `TOKEN_HASH_SECRET` | Hashing app access tokens | required |
| `MAX_BUILD_TOKENS`, `MAX_CONCURRENT_BUILDS_PER_TOKEN` | Cost and load limits | set per deployment, `2` |
| `MIN_CLIENT_VERSION` | Oldest app version allowed | current |
| `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_KEY_PATH`, `APNS_TOPIC` | Push notifications | none (push off) |
| `PACKAGE_RETENTION_DAYS` | Draft package lifetime | `30` |
| `SENTRY_DSN`, `LOG_LEVEL` | Error tracking and logging | none, `info` |

Admin commands: `python -m app.admin create-token --name <device> [--qr]`, `list-tokens`, `revoke-token --name <device>`.

### iOS project settings

- Capabilities: iCloud (CloudKit, container `iCloud.<bundle id>`), App Groups (`group.<bundle id>`), Push Notifications, Background Modes (remote notifications, background fetch).
- `BGTaskSchedulerPermittedIdentifiers` lists the build-status refresh task; the URL scheme is `polymath`.
- Targets: app, widget extension (widgets and Live Activity), unit tests, UI tests.
