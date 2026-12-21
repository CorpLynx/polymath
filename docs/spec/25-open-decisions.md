## Open decisions

The spec assumes a default for each of these so building can start. The owner should confirm or change each one by the milestone shown, and the result goes in `DECISIONS.md`.

| Decision | Default in this spec | Needed by |
| --- | --- | --- |
| App name and bundle ID | Polymath, `com.<you>.polymath` | M0 |
| Where the backend runs | Docker Compose on any VPS, Fly.io or Railway | M0 |
| Monthly AI spending limit | `MAX_BUILD_TOKENS` per build, set per deployment | M3 |
| Placement quiz | Offered, optional | M3 |
| FSRS implementation | Existing Swift package if its license fits, else a port | M2 |
| EPUB support in v1 | SHOULD, through Readium | M4 |
| What “OpenCode” means | An OpenAI-compatible gateway through `openai_compat.py` | M6 |
| Search API for providers without built-in search | Brave or Tavily | M6 |
| Push notifications (APNs key) | Background polling until a key is added | M7 |
| TestFlight audience | Internal testers first; external testers need Beta App Review | M7 |
