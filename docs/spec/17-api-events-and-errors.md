## API events and errors

Streams and errors use fixed shapes so the app can react to each case specifically instead of showing a generic failure.

### Build events (SSE)

```text
id: 42
event: stage
data: {"jobId":"j_8f2","stage":"discover_sources","status":"running","progress":0.35,"message":"Searching open textbooks"}

event: warning
data: {"jobId":"j_8f2","stage":"verify_rank","message":"2 videos unavailable; replaced"}

event: done
data: {"jobId":"j_8f2","status":"succeeded"}
```

- Stage names: `brief`, `curriculum_map`, `discover_sources`, `verify_rank`, `outline`, `write_module`, `critic`, `package`.
- Stage statuses: `pending`, `running`, `done`, `warning`, `failed`.
- The server sends a `: ping` comment every 15 s; the client reconnects with `Last-Event-ID` after 30 s of silence.

### Tutor stream (SSE)

`event: delta` with `{"text": "..."}` for each chunk, `event: citation` with `{"sourceId", "locator"}` when the tutor cites a source, and `event: done` with token counts.

### Errors

Every error body is `application/problem+json`: `{type, title, status, detail, errors?, retryAfter?}`, where `type` is one of the slugs below.

| `type` | HTTP | When | What the app does |
| --- | --- | --- | --- |
| `unauthorized` | 401 | Token missing, wrong or revoked | Opens Settings with a Reconnect prompt |
| `client_outdated` | 426 | App below `MIN_CLIENT_VERSION` | Blocking sheet asking to update from TestFlight |
| `schema_unsupported` | 406 | Package version the server can't produce | Same as `client_outdated` |
| `invalid_brief` | 422 | Brief fails validation | Returns to the brief card with fields highlighted from `errors` |
| `topic_declined` | 422 | Course purpose is harmful | Shows the explanation and any safe alternative course |
| `capability_missing` | 422 | Provider lacks vision or search for this call | Explains and offers a provider that has it |
| `rate_limited` | 429 | Too many requests or builds | Waits `retryAfter` seconds and retries, showing a countdown |
| `budget_exceeded` | 409 | Build would pass `MAX_BUILD_TOKENS`; job status `needs_input` | "Build paused" with options to narrow the scope or cancel |
| `job_not_found` | 404 | Job expired or deleted | Removes the stale draft and says why |
| `provider_unavailable` | 503 | Provider down after retries and fallbacks | Retry button; offers another configured provider |
| `stage_failed` | 500 | A pipeline stage failed twice | Shows the stage and message with **Retry from this stage** (`POST /v1/builds/{id}/retry`, which resumes from the last finished stage) |

No error ever shows raw stack traces, provider error text or keys to the user.
