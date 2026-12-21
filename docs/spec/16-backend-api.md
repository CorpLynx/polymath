## Backend API

The backend is a stateless-for-learners FastAPI service under `/v1`, authenticated with a bearer token. Long work runs as jobs; short AI calls return directly or stream over SSE. Errors use `application/problem+json`.

| Method and path | Purpose | Returns |
| --- | --- | --- |
| `GET /health` | Liveness | `{ok}` |
| `GET /v1/providers` | Configured providers, models per role, capabilities | list |
| `POST /v1/intake/turn` | One turn of the builder conversation. The app sends the full conversation and current brief. | `{message, suggestedReplies[], briefPatch, done, offerPlacement}` |
| `POST /v1/placement` | Placement quiz for a brief | `Quiz` |
| `POST /v1/builds` | Start a course build from a confirmed brief | `{jobId}` |
| `GET /v1/builds/{id}` | Job status and stage list | `Job` |
| `GET /v1/builds/{id}/events` | SSE stream of stage events | `event: stage` |
| `GET /v1/builds/{id}/package` | The finished `CoursePackage` | JSON |
| `POST /v1/builds/{id}/revise` | Revise with free-text instructions and optional item refs | `{jobId}` plus a change summary in the new package |
| `POST /v1/builds/{id}/items` | Regenerate one item: `regenerate`, `easier`, `harder`, `swapSource` | updated item |
| `DELETE /v1/builds/{id}` | Cancel or delete a build | 204 |
| `POST /v1/content/module` | Generate lesson bodies, quizzes and cards for one module ahead of the learner | `{jobId}` |
| `POST /v1/tutor` | Streaming tutor reply for a lesson (SSE) | `event: delta` |
| `POST /v1/grade` | Grade a short or worked answer against the expected answer | `{score, correct, feedback}` |
| `POST /v1/critique` | Multipart image or text plus rubric and lesson context | `Critique` |
| `POST /v1/cards` | Make cards from a text selection | `Card[]` |
| `POST /v1/files/map` | Opt-in: map a user file’s chapters to lessons; file deleted after | `SourceRef[]` |
| `POST /v1/devices` | Register an APNs push token for build notifications and Live Activity updates | 204 |
| `POST /v1/feedback` | A problem report on a lesson, question or card, with its promptVersion | 204 |
| `GET /v1/admin/usage` | Tokens and estimated cost per day and provider (admin token only) | JSON |
| `POST /v1/builds/{id}/retry` | Resume a failed build from its last finished stage | {jobId} |

### Jobs

- Table `jobs`: `id`, `kind` (build, revise, module\_content, file\_map), `status` (queued, running, needs\_input, succeeded, failed, cancelled), `stage`, `progress`, `input` JSON, `result` JSON, `error`, `tokens_in`, `tokens_out`, `parent_id`, timestamps.
- Table `job_events`: ordered stage events, replayed to SSE clients that reconnect with `Last-Event-ID`.
- The app MUST handle disconnects: on reconnect it fetches `GET /v1/builds/{id}` and resumes the event stream.
- Packages are kept 30 days, then purged. After Accept, the device owns the course.

### Operations

- At most 2 builds run at once per token; further builds wait in the queue and show their position.
- Source API responses are cached in Postgres (24 hours for searches, 30 days for metadata) to stay within free quotas such as the YouTube Data API’s daily unit limit.
- Database changes use Alembic migrations, run when the container starts.
- A nightly `pg_dump` backs up the database. It holds no learner data, so a loss costs only cached results and unfinished builds.

### CoursePackage (shared contract)

```json
{
  "schemaVersion": 1,
  "course": { "title": "", "subject": "", "goal": "", "level": "beginner",
              "dailyMinutes": 20, "estimatedHours": 40, "symbolName": "flask", "accentHue": 0.55 },
  "modules": [ { "id": "", "order": 1, "title": "", "summary": "", "objectives": [],
                  "lessons": [ { "id": "", "kind": "read", "title": "", "estMinutes": 15,
                                 "bodyMarkdown": null, "isAIWritten": true, "sourceRefs": [],
                                 "quiz": null, "cards": [] } ],
                  "gateQuiz": null, "contentStatus": "ready | pending" } ],
  "sources": [],
  "placement": null,
  "buildReport": { "warnings": [], "rejectedSources": [], "tokens": { "in": 0, "out": 0 } }
}
```

Module 1 is fully generated at build time; later modules ship with `contentStatus: "pending"` and are filled by `POST /v1/content/module` when the learner reaches 50% of the previous module. This keeps builds fast and lets later content adapt to quiz results.
