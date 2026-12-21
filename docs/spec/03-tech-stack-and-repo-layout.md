## Tech stack and repo layout

The working name is **Polymath**; rename freely. One monorepo holds the iOS app, the backend and the shared course schema.

| Layer | Choice | Notes |
| --- | --- | --- |
| iOS language and UI | Swift 6, SwiftUI, iOS 26 deployment target | Strict concurrency on. Observation (`@Observable`), no Combine. |
| Local data and sync | SwiftData with CloudKit private database | See Data model for CloudKit rules. |
| Media | AVKit (video), PDFKit (PDF), WKWebView (YouTube embeds, EPUB via Readium SHOULD), SFSafariViewController (articles) |  |
| Charts | Swift Charts | Study stats and retention curves. |
| Images for critique | PhotosUI `PhotosPicker`, camera via `UIImagePickerController` wrapper |  |
| On-device AI (optional) | Apple Foundation Models framework | MAY grade short typed answers offline. Never required. |
| Backend | Python 3.12, FastAPI, Pydantic v2, httpx | Async throughout. |
| Jobs | arq worker on Redis | Course builds run as background jobs. |
| Backend storage | Postgres 16 | Jobs, source cache, build artifacts. No user learning data. |
| Streaming | Server-Sent Events | Build progress and tutor chat. |
| Deploy | Docker Compose (api, worker, postgres, redis) | Any VPS, Fly.io or Railway. |
| Contract | JSON Schema generated from Pydantic models | iOS `Codable` structs mirror it. |

```
polymath/
  ios/
    Polymath.xcodeproj
    Polymath/
      App/                  PolymathApp.swift, RootTabView.swift
      DesignSystem/         Tokens, GlassCard, ProgressRing, animations
      Models/               SwiftData @Model types
      Services/             APIClient, BuildJobClient, FSRSScheduler,
                            SessionPlanner, ImportService, NotificationService
      Features/
        Courses/  Today/  Builder/  Course/  Lesson/  Study/  Settings/
    PolymathTests/          FSRS, SessionPlanner, decoding tests
  backend/
    app/
      main.py               FastAPI app and routers
      api/                  builds.py, tutor.py, critique.py, sources.py, health.py
      pipeline/             one module per pipeline stage
      providers/            base.py, anthropic.py, gemini.py, openai_compat.py, registry.py
      sources/              openstax.py, libretexts.py, openlibrary.py, gutenberg.py,
                            arxiv.py, wikipedia.py, youtube.py, websearch.py
      schemas/              Pydantic models (the shared contract)
      worker.py             arq worker entry
    tests/
    docker-compose.yml
    .env.example
  shared/
    course.schema.json      generated, committed
  DECISIONS.md
```
