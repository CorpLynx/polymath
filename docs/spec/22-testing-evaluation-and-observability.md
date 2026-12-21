## Testing, evaluation and observability

Code is tested the usual way. Course quality also needs its own evaluation, because the biggest risk is a polished app teaching wrong or badly ordered material.

### Automated tests

- **iOS:** Swift Testing for FSRS, `SessionPlanner`, progress math, course merge rules and package decoding (fixtures from `shared/`). UI tests cover onboarding, a review session and a build against the mock server. Every screen has SwiftUI previews with fixture data in light, dark and accessibility text sizes.
- **Backend:** pytest with a `FakeProvider` that returns canned structured output, and recorded HTTP responses for providers and source APIs, so tests run offline at no cost. Tests cover the denylist, the lesson-format validator and each pipeline stage.
- **Contract:** CI regenerates the JSON Schema from the Pydantic models and fails if it differs from the committed `shared/course.schema.json`.
- **Mock mode:** `docker compose --profile mock up` runs the API with `FakeProvider`, so UI work needs no API key and costs nothing.

### Course quality evaluation

- `python -m app.eval run` builds the five golden briefs from the Milestones quality bar and scores each package:
  - Automated checks: schema, links, denylist, objective coverage by gates, prerequisite order, lesson-format validity, time estimates.
  - A model-graded rubric (accuracy, level fit, clarity, source quality, each 1–5), using a different model from the writer where possible.
- Results are saved to `eval/results/<date>.json` and compared with the previous run. Run it before changing any prompt or model.
- Before each TestFlight release, a person reads the sample lesson of each golden course and checks it for factual errors.
- **In-app feedback:** a “Report a problem” action on every lesson, question and card (wrong, unclear, too easy, too hard). Reports are stored on device and, if the user allows, sent to `POST /v1/feedback` with the item ID and `promptVersion`.

### Observability

- **Backend:** structured JSON logs with job ID, stage, provider, model, latency and token counts; never request bodies. `GET /v1/admin/usage` (admin token) reports tokens and estimated cost per day and provider. Error tracking through Sentry when `SENTRY_DSN` is set.
- **iOS:** `os.Logger` with one category per feature, MetricKit for crash and hang diagnostics, and TestFlight crash reports and feedback. No third-party analytics in v1.
