## System architecture

The iPhone app talks only to the backend, which holds all model keys and runs every AI call. Learner data lives on the device and in the user’s iCloud, never in the backend database.

*Diagram: AI work runs on the backend; learning data stays on device (system architecture · app, backend, providers, sources)*

iPhone app (iOS 26)\
SwiftUI screens · 4 tabs + Settings\
On-device engine · FSRS, session planner\
SwiftData store · courses, cards, progress\
iCloud (CloudKit) · private database sync\
Backend (Docker Compose)\
FastAPI /v1 · intake, tutor, grading\
arq worker · course build pipeline\
Postgres + Redis · jobs, events, cache\
AI providers · Claude (default) · Gemini · OpenAI-compatible\
Source APIs · OpenStax, LibreTexts · Open Library, Gutendex · arXiv, YouTube, web\
HTTPS\
SSE\
enqueue\
sync

The worker runs course builds and later-module generation; the API calls providers directly for intake, tutor, grading and critique, streaming over SSE.
