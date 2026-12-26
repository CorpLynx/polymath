# Requirements: Local models for part of the pipeline

## Introduction

This spec adds a second way to run parts of the course pipeline: on the LM Studio models on
archlinux-1, which cost no API fees, with Claude still doing the work where quality depends on it.
A build uses a **profile** that says which prompts run where. The current all-Claude pipeline stays
the default profile, and no prompt moves to a local model for learners until it passes the same
quality bar as the build-cost-reduction spec.

### What the lab offers (from the compendium, 2026-12-25)

| Fact | Source | What it means here |
| --- | --- | --- |
| RTX 4070 Ti SUPER with 16 GB, 62 GB system memory | `02-hosts.md` | muse-glimmer (15.7 GB) barely fits the card |
| The router keeps one model in memory, swaps on request and unloads after idle time | `04-archlinux-1.md`, `lmstudio-router` README | Every model switch costs a load; Polymath should use one model |
| Models load with a 32,768-token context (`lms load ... -c 32768`) | `lmstudio_model_router.py` | Input plus output must fit in 32k tokens |
| muse-glimmer-1.5-30b: 23 of 24 coding tasks, about 3.5 min each; gpt-oss-20b: 15 of 24, about 30 s each | `04-archlinux-1.md` | Local calls take minutes, one at a time |
| News Intel and job-autopilot use gpt-oss-20b; doccast borrows the GPU when LM Studio is idle | `04-archlinux-1.md` | Polymath shares the card |
| The model port (1234) is open on the tailnet only. dev-vm isn't signed in to Tailscale | `01-network.md` | The backend can't reach LM Studio today |
| Only the MacBook and archlinux-1 are expected model clients; others raise an alert | `04-archlinux-1.md` | dev-vm has to be added |
| The router's service is disabled, and it doesn't come back after a power cut | `04-archlinux-1.md`, README "Needs attention" #4 | Local models can be down for days |
| `lmstudio-logs` keeps prompts on archlinux-1 and never sends them to Loki | `04-archlinux-1.md` | Course content and briefs sent locally are stored there |

### What fits

Costs from the 2026-12-25 Phase 2 run (`backend/eval/results/2026-12-25-phase2.json`, average of four builds); token sizes from the 2026-12-24 build's `model_usage` rows:

| Prompt | Cost per build | Input + output tokens | Fits 32k | Notes |
| --- | --- | --- | --- | --- |
| `lesson_writer` | about $0.83 | about 6k in, 6k to 14k out (about 3k is the lesson, the rest thinking) | Yes, with its 16k output limit | Most of the bill; learners read it |
| `gate_quiz` | about $0.12 | about 3k in, about 5k out | Yes | Learners take it |
| `critic`, `critic_followup` | about $0.40 | 30k to 100k in | **No** | The quality gate; stays on Claude |
| `outline`, `outline_revision` | about $0.30 | 11k to 26k in, up to 32k out | **No** | Structure of the whole course |
| `curriculum_map` | about $0.13 | about 1.5k in, about 9k out | Yes | Every later stage depends on it |
| `source_rank` | about $0.01 | about 25k in, up to 16k out | **No** | Already on Haiku; nothing to save |
| `eval_rubric` | about $0.06 per lesson | | | The measuring stick for quality; stays on Claude |

Output tokens were 93% of what lesson writing cost in the 2026-12-24 build, and output is what a local model makes for free.
So the candidates are the calls that write a lot and read little: lessons and gate quizzes, and
later the lesson patch mode (build-cost-reduction Requirement 11) and placement quizzes.

### The quality risk, stated plainly

Sonnet 5.5 writes every lesson today. A 20B to 30B local model is weaker at facts, at following long
rules (the lesson format, the plain-writing standard) and at matching a learner's level. Lessons are
what learners read, and the owner's standing preference is to lose as little content quality as
possible. So:

- Local models write nothing a learner sees until the comparison in Requirement 7 says they can.
- The comparison may well fail for lessons. That's an acceptable result: the spec still delivers a
  free way to smoke-test prompts with a real model (Requirement 8.1), and the routing to use local
  models for whatever does pass.
- The Batch API (build-cost-reduction Requirement 8) halves later-module costs with no change in
  quality. Local writing has to beat that option, not just the full price (Requirement 9).

### Terminology

- **Local model:** a model served by LM Studio on archlinux-1, through the model router.
- **Profile:** a named mapping from prompt to provider, model and effort, in `providers.yaml`.
- **Escalation:** sending a call that the local model failed, or couldn't take, to Claude instead.
- **Replay run:** an eval run that starts from the saved stage outputs of an earlier run, so only
  the stages under test run again.

---

## Requirement 1: An LM Studio provider

**User story:** As the server owner, I want the backend to call LM Studio like any other provider,
so that the pipeline can use local models without special cases.

### Acceptance criteria

1. A provider `lmstudio` SHALL call LM Studio's OpenAI-compatible `POST /v1/chat/completions` at
   `LMSTUDIO_BASE_URL` with the bearer token `LMSTUDIO_API_KEY`. It SHALL be enabled only when both
   are set.
2. Structured calls SHALL send the prompt's output schema as `response_format` with type
   `json_schema`, and the reply SHALL go through the same validation and repair as Claude's
   (`complete_structured`).
3. Each request SHALL send `reasoning_effort` from the profile, and `max_tokens` no higher than the
   profile's limit for that prompt.
4. A reply with HTTP 200 but an error in its body SHALL be treated as a failed call.
   `finish_reason: "length"` SHALL be treated as a cut-off, like Claude's `max_tokens`.
5. The provider SHALL report input and output tokens from the reply's `usage`, and the call's
   duration in milliseconds.
6. At most one local call SHALL run at a time across every worker and API process, enforced by a
   Redis lock with a timeout, because the GPU runs one model and one request well at a time.
7. Timeouts SHALL allow for a model load: 10 minutes to the first byte, 20 minutes in total per
   call. Both SHALL be settings.
8. The provider SHALL never log prompts, replies or the token, as for Claude.

## Requirement 2: Network path and credentials

**User story:** As the server owner, I want the backend to reach the local models through a narrow,
monitored path, so that adding Polymath doesn't open archlinux-1 to the LAN.

### Acceptance criteria

1. dev-vm (and any later Polymath host) SHALL reach the model router over Tailscale, with a tailnet
   ACL that allows that host only `100.67.88.79:1234`. archlinux-1's LAN firewall SHALL NOT change.
2. Polymath SHALL use its own LM Studio token, created in LM Studio's window and named for
   Polymath, so it can be revoked without affecting other clients.
3. dev-vm SHALL be added to the expected model clients in the AI logging stack, so its calls don't
   raise an alert, while any other new device still does.
4. The token SHALL live only in the backend's `.env` on the host, never in the repo, the app or logs.
5. The router's service SHALL be enabled (`systemctl --user enable lmstudio-model-router`), so it
   comes back after a restart. This is an owner action, listed in the runbook.

## Requirement 3: Profiles route each prompt

**User story:** As the server owner, I want to choose per prompt whether it runs on Claude or a
local model, so that I can move calls one at a time as they prove themselves.

### Acceptance criteria

1. `providers.yaml` SHALL define profiles. Each profile maps prompt names to a provider, a model, an
   effort and a `max_tokens`; prompts not listed use the job's default provider as today.
2. The profile `standard` SHALL map nothing, so it behaves exactly like the current pipeline. It SHALL
   be the default for every job.
3. In any profile that jobs from the app can use, these prompts SHALL NOT go to a local model, and
   the server SHALL fail to start if one is configured that way: `critic`, `critic_followup`,
   `outline`, `outline_revision`, `curriculum_map`, `source_rank`, `eval_rubric`, `intake_turn`,
   `tutor`, `grade`, `critique`. They are the quality gate, the course's structure, or a live
   conversation with the learner.
4. Before a local call, the server SHALL estimate input tokens plus `max_tokens`. WHEN that exceeds
   the local model's context (`LMSTUDIO_CONTEXT_TOKENS`, default 32,768) THEN the call SHALL go to
   Claude and be recorded as escalated for size.
5. A profile SHALL name one local model for all its local prompts, so a build never makes the router
   swap models.
6. Each job SHALL record its profile, and every package SHALL record which provider and model wrote
   each stage, as `buildReport.stages` already does.
7. Saved calls (build-cost-reduction Requirement 7) SHALL key on the provider and model the profile
   chose for that prompt, so a retry under another profile makes a new call.

## Requirement 4: Escalation and fallback

**User story:** As the server owner, I want a build to finish even when the local models are down
or struggling, so that profiles never cost a learner their course.

### Acceptance criteria

1. WHEN a local call fails (connection refused, timeout, error body, server busy past its wait) THEN
   the same request SHALL be sent to Claude, and the usage row SHALL record the escalation reason.
2. WHEN a local reply fails validation THEN the repair call SHALL also run locally. WHEN the repair
   fails too THEN the call SHALL escalate to Claude with the original request, not the repair.
3. WHEN a job has escalated 2 calls for unavailability (not for size or validation) THEN its other
   local calls SHALL go straight to Claude, so a job doesn't wait out every timeout.
4. A build SHALL never fail, pause or lose content because the local models are unavailable.
5. Escalations SHALL be counted per prompt in the cost report, since many escalations erase the
   saving and lengthen builds.

## Requirement 5: Sharing archlinux-1

**User story:** As the owner of the other things on archlinux-1, I want Polymath to share the GPU
politely, so that News Intel, job-autopilot and doccast keep working.

### Acceptance criteria

1. Polymath's local calls SHALL be one at a time (Requirement 1.6), and a job SHALL send them in
   one run where it can (for example all of a module's lessons in a row), not interleaved with
   Claude calls that would leave the model idle.
2. Background jobs that use a local profile (later modules, eval runs) MAY be limited to a time
   window, `LMSTUDIO_WINDOW` (for example `01:00-07:00`), and SHALL wait for it instead of
   escalating.
3. WHEN a local call waits more than `LMSTUDIO_MAX_WAIT` (default 15 minutes) for the router, for
   example because another client's model is loaded and busy, THEN it SHALL escalate.
4. Polymath SHALL NOT change the router's settings or another client's model choice.

## Requirement 6: Cost and time accounting

**User story:** As the server owner, I want to see what local calls really cost in time and power,
so that I can compare profiles fairly.

### Acceptance criteria

1. `model_usage` SHALL gain `latency_ms` and `escalated` (null, `size`, `unavailable`, `invalid`),
   recorded for every call, local or not.
2. Local calls SHALL be priced from `providers.yaml`: `power_watts` and `usd_per_kwh` for the
   `lmstudio` provider, times the call's duration. Both SHALL be the owner's figures; until they're
   set, local calls count as $0 and the report says so.
3. The cost report and `app.eval run` SHALL show per build: Claude dollars, local minutes, local
   electricity estimate, escalations, and total build time.
4. Build time SHALL be reported for each profile, because a local profile can take several times
   as long as `standard`.

## Requirement 7: A prompt moves to a local model only after it passes the quality bar

**User story:** As the owner, I want proof that a local model writes as well as Claude for a given
prompt before learners get its output, so that saving money doesn't cost course quality.

### Acceptance criteria

1. `app.eval run` SHALL accept `--save-stages`, which saves every stage's output with the results,
   and `--resume-from <results>` with `--rerun-from <stage>`, which starts each build from the saved
   outputs before that stage. A replay run SHALL change only the stages from `--rerun-from` on.
2. `app.eval run` SHALL accept `--profile <name>`.
3. A local arm SHALL be compared with a Claude arm on the same saved stage outputs (a replay from
   `write_module`), on the build-cost-reduction comparison set, with every module 1 lesson graded by
   the Claude rubric.
4. A prompt MAY move to a local model in a learner-facing profile only when the local arm meets the
   build-cost-reduction quality bar against the Claude arm, and also:
   - no lesson has an accuracy score of 2 or lower that the Claude arm's lesson for the same
     objective didn't have;
   - the critic's blocking issues on the local arm's first review are no more than 25% above the
     Claude arm's;
   - the lesson-format validator's repair rate for the prompt is no more than twice Claude's.
5. The result of every comparison, pass or fail, SHALL be recorded in `DECISIONS.md` with the
   numbers, the models and their settings.
6. WHEN the prompt, the local model or its settings change THEN the comparison SHALL be run again
   before the profile keeps using it.

## Requirement 8: Where profiles are used

**User story:** As the server owner, I want local models used first where nobody waits and nothing
reaches a learner, so that the risk grows only as the evidence does.

### Acceptance criteria

1. A profile `local-smoke` SHALL send every prompt that fits the local context to the local model,
   and every other prompt to the FakeProvider, so it makes no Claude calls. It SHALL be usable only by
   `app.eval` and SHALL be refused for jobs from the app. Its purpose is a free end-to-end check of
   new prompt versions, schemas and output limits with a real model before a paid run. Its results
   SHALL NOT count as quality evidence.
2. A profile `economy` SHALL contain only prompts that passed Requirement 7. Later-module jobs
   (`POST /v1/content/module`, M4) SHALL use it when `LATER_MODULES_PROFILE=economy`, and the
   build-cost-reduction batch otherwise.
3. First builds SHALL use `standard` unless `FIRST_BUILD_PROFILE` names another profile. WHEN they
   use a local profile THEN the build progress screen SHALL say the build may take longer, with the
   expected time from recent builds of that profile.
4. Edit-course jobs (accounts-offline-and-reading Requirement 9) SHALL use `standard`, because
   their lesson input includes up to 12,000 tokens of chapter text and won't fit a 32k context.

## Requirement 9: Local writing has to beat the batch price

**User story:** As the server owner, I want to know whether local writing saves more than simply
using the Batch API, so that I pick the option with the best cost for the same quality.

### Acceptance criteria

1. For later-module jobs, the comparison in Requirement 7 SHALL also report the cost of the Claude
   arm at batch prices and the local arm's total: Claude dollars for reviews, escalations and
   repairs, plus electricity.
2. `LATER_MODULES_PROFILE=economy` SHALL be recommended in `DECISIONS.md` only when the local arm
   passes the quality bar and costs less than the batch Claude arm, and its module time stays under
   the 3-minute target for later modules or the owner accepts a longer one.

## Requirement 10: Privacy of local calls

**User story:** As a learner, I want my words to be handled as carefully on the home server as with
Claude, so that a cheaper path isn't a leakier one.

### Acceptance criteria

1. The sensitive-data checks of the pipeline-prompt-security spec SHALL run before local calls,
   exactly as before Claude calls.
2. `DECISIONS.md` SHALL record what `lmstudio-logs` keeps from Polymath's calls, for how long, and who
   can read it, next to the retention terms recorded for Claude.
3. Local calls SHALL stay on the tailnet; nothing in this spec sends course content anywhere new.
