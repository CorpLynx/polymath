## Versioning and migrations

Three things change over time: the on-device schema, the course package format and the API. Each has rules so that updates never lose a learner’s progress.

### On-device schema (SwiftData and CloudKit)

- Define every release’s models as a `VersionedSchema` (`SchemaV1`, `SchemaV2`, ...) with a `SchemaMigrationPlan`; prefer lightweight stages.
- CloudKit production schemas are add-only: new fields and entities are fine, but never rename or delete a field once it is deployed. Deprecated fields stay and are ignored.
- TestFlight builds use the CloudKit **production** environment. Deploy the schema to production in the CloudKit Console before every TestFlight upload that changes models.

### Course package

- Every item in a package (module, lesson, quiz question, card, source) has a stable string ID assigned by the backend and kept across revisions and rebuilds.
- The app sends `X-Client-Schema: <n>` and supports package versions n and n−1. The backend emits the version the client asks for, or returns a clear error.
- Packages record the `promptVersion` and model used by each stage, for debugging and quality tracking.

### Updating a course the learner already started

Rebuild, Revise after acceptance and later-module generation all send a `CourseSnapshot` (structure, IDs and per-objective mastery; no notes or answers) and merge the result by ID:

| Change | What happens to learner data |
| --- | --- |
| Item unchanged | Everything kept |
| Lesson text edited, same objectives | New body; progress, position and completion kept |
| Lesson objectives changed | New body; completion reset; its cards kept with their FSRS history |
| Item removed | Lesson archived (hidden, history kept); card suspended, never deleted |
| Item added | Inserted with state set by the normal unlock rules |
| Gate questions changed | Past attempts kept; mastery recomputed at the next attempt |

The app shows a short “What changed” summary after every merge.

### API

- The app sends `X-Client-Version`. Below the backend’s minimum version the API returns 426 with a message telling the user to update the TestFlight build.
- `/v1` only takes additive changes. Breaking changes go to `/v2`, and the backend serves both until every client has moved.
