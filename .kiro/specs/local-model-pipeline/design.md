# Design: Local models for part of the pipeline

## Overview

```
MeteredProvider ─▶ RecordingProvider ─▶ ProfileRouter ─┬─▶ Claude (ProviderRouter, as today)
                                                      └─▶ LMStudioProvider ─▶ Redis lock ─▶ tailnet ─▶
                                                          model router on archlinux-1 ─▶ LM Studio
```

`ProfileRouter` is a provider wrapper built per job. For each request it looks up the prompt in the
job's profile and sends it to LM Studio or to the job's normal provider. Because it sits under
`RecordingProvider` and `MeteredProvider`, usage rows, budgets and saved calls work unchanged. The
stages don't know which model they got.

Claude keeps the critic, both outline prompts, the curriculum map, source ranking, the eval rubric and
every live conversation. The critic then always reviews a local model's lessons with a different and
stronger model, which is what the v1 spec asks of the critic ("on a different model where
possible").

## Design decisions

### D1: One local model per profile, muse-glimmer for writing

The router keeps one model in the GPU and swaps on request, and a swap means a load of up to a
minute or more. A build that switched between two local models would pay that over and over, and
could push News Intel's model out mid-run. So a profile names one model:

| Profile | Local model | Why |
| --- | --- | --- |
| `local-smoke` | `openai/gpt-oss-20b`, `medium` effort | About 30 s a call: a smoke run of module 1 takes minutes. Already the model the other lab clients use, so often loaded |
| `economy` | `muse-glimmer-1.5-30b`, `low` effort | The best local quality in the owner's benchmarks (23 of 24). About 3.5 min a call |

The spike (task 1) measures both on real lesson and gate prompts; the comparison (task 7) decides
whether either writes well enough.

### D2: The local context is 32,768 tokens, so size decides first

The router loads every model with `-c 32768`. `ProfileRouter` estimates input tokens (the existing
`estimate_input_tokens`) plus the request's `max_tokens`. Over the limit, the call goes to Claude
before anything is sent. This alone keeps the critic, the outlines and source ranking on Claude in
any profile, and edit jobs, whose lessons carry up to 12,000 tokens of chapter text, can't fit.

Raising the context isn't free: a 30B model's key-value cache at 64k would not fit beside its weights
in 16 GB, and the router's setting is shared with the lab's other clients.

### D3: Escalation, not failure

| What happens | What the router does |
| --- | --- |
| Request too big for the context | Claude, reason `size` |
| Connection refused, timeout, router busy past `LMSTUDIO_MAX_WAIT`, error body | Claude, reason `unavailable`. After 2 of these in a job, every later local call of that job goes straight to Claude |
| Reply fails validation | One repair call, locally. If it fails too, the original request goes to Claude, reason `invalid` |
| Cut off at `max_tokens` (`finish_reason: length`) | The existing cut-off retry with twice the room, if that still fits the context; otherwise Claude, reason `size` |

The escalation happens inside `ProfileRouter.complete`, so `complete_structured` sees one call that
succeeded. The usage rows record both attempts: the local one with its time and the escalation reason,
then the Claude one.

### D4: The lock lives in Redis

Builds run in arq workers and later in more than one process. A Redis key
`lmstudio:lock` set with `NX` and a 25-minute expiry lets one local call run at a time across all of
them. A waiting call polls every 2 seconds and escalates after `LMSTUDIO_MAX_WAIT`. Lessons that
the write stage starts three at a time therefore queue for the GPU; the stage still finishes when
the last one does.

Because local lessons run one after another, `write_module` keeps its parallelism setting for Claude
and uses 1 for local prompts, so that no lesson ties up a worker slot just waiting.

### D5: Replay runs make every comparison fairer and cheaper (built in build-cost-reduction, Requirement 13)

Today each eval arm rebuilds the whole course, so arms differ in their curriculum, sources and
outline as well as in the change being tested, and pay for those stages every time. With
`--save-stages`, a run saves each stage's output; with `--resume-from` and `--rerun-from
write_module`, a later run reuses everything before lesson writing. Both arms then write the same
lessons, from the same outline, with the same sources, and only lesson writing and the critic are
paid for again.

This helps the build-cost-reduction spec as much as this one: its effort comparison and its re-check
of the split critic prompts can replay from saved stages too.

The runner already resumes from saved outputs (`run_stages(ctx, store, STAGES, saved)`), so a replay
run passes the saved outputs of the stages before `--rerun-from` and nothing else.

### D6: Electricity is the local cost, and the owner sets it

LM Studio is free to call, but not free to run. `providers.yaml` gets, for `lmstudio`:

```yaml
lmstudio:
  power_watts: null      # the machine's draw while generating, measured at the wall
  usd_per_kwh: null      # from the power bill
```

A local call costs `power_watts / 1000 × hours × usd_per_kwh`. For scale only: at 400 W and
$0.15 per kWh, a 3.5-minute lesson costs about $0.0035, against about $0.08 on Sonnet. Until the
owner sets both values the report shows local calls as $0 and says the figure is missing.

## Expected effect

From the 2026-12-25 Phase 2 run (average build $1.78):

| Use | Claude cost per module | With local writing | Time per module |
| --- | --- | --- | --- |
| Module 1 in a first build | about $1.35 (lessons $0.83, gate $0.12, critic $0.40) | about $0.45 if the critic finds no more than before | about 3 min on Claude, about 35 min locally (8 to 10 calls of about 3.5 min) |
| A later module, normal price | about $1.35 | about $0.45 | |
| A later module, batch price | about $0.68 | about $0.45 | Batch can take up to an hour anyway |

- If weaker lessons make the critic ask for more rewrites, those rewrites are free locally but each
  extra follow-up review is about $0.10 to $0.20 on Claude.
- For an 8-module course, local writing of the 7 later modules saves roughly $1.50 against batch
  prices. That's the realistic gain, and it holds only if the lessons pass the quality bar.
- First builds stay on `standard` by default because 35 minutes for module 1 breaks the 10-minute
  target. `FIRST_BUILD_PROFILE` exists for an owner who prefers the saving.

## Components

| File | Change |
| --- | --- |
| `app/providers/openai_compat.py` | The OpenAI-compatible adapter M6 calls for: chat completions, `response_format` with the strict JSON schema, `reasoning_effort`, usage, error bodies, `finish_reason` |
| `app/providers/lmstudio.py` | `LMStudioProvider` on top of it: base URL and token from settings, the Redis lock, load-aware timeouts, latency |
| `app/providers/profiles.py` | Profile loading and validation (refused prompts, one local model, eval-only profiles); `ProfileRouter` with size checks and escalation |
| `app/providers.yaml` | `profiles:` and the `lmstudio:` block |
| `app/config.py` | `LMSTUDIO_BASE_URL`, `LMSTUDIO_API_KEY`, `LMSTUDIO_CONTEXT_TOKENS`, `LMSTUDIO_MAX_WAIT`, `LMSTUDIO_WINDOW`, `FIRST_BUILD_PROFILE`, `LATER_MODULES_PROFILE` |
| `app/pipeline/build.py`, `app/jobs.py` | The job's profile in `jobs.input`; `ProfileRouter` in the provider chain |
| `app/pipeline/stages/write_module.py` | Parallelism 1 for local prompts |
| `app/db.py` + migration | `model_usage.latency_ms`, `model_usage.escalated` |
| `app/costs.py` | Electricity price for local rows; local minutes and escalations in `JobUsage` |
| `app/eval/` | `--profile`, `--save-stages`, `--resume-from`, `--rerun-from`; local minutes, electricity and escalations in results and comparisons |

`openai_compat.py` also serves M6's other OpenAI-compatible endpoints later; the LM Studio specifics
stay in `lmstudio.py`.

## Network and lab changes (owner actions)

1. Sign dev-vm in to Tailscale (the compendium lists it as running the service but not signed in).
2. In the tailnet ACL, allow dev-vm to reach `100.67.88.79:1234` only.
3. In LM Studio's window on archlinux-1: Developer, Server Settings, Manage Tokens, create a token
   named `polymath`, and put it in dev-vm's `backend/.env` as `LMSTUDIO_API_KEY`.
4. Add dev-vm to the AI logging stack's expected model clients.
5. `systemctl --user enable lmstudio-model-router` on archlinux-1, so it comes back after a restart.
6. Add these steps to the compendium's runbook.

## Testing

- `openai_compat`: recorded replies for a normal answer, a JSON schema answer, a 200 with an error
  body, `finish_reason: length`, a 401 and a timeout.
- `ProfileRouter`: routing by prompt; refused prompts and eval-only profiles rejected at load;
  escalation for size, unavailability, invalid output and the cut-off case; the per-job switch after 2
  unavailable calls; usage rows for both attempts.
- Lock: two concurrent calls run one after the other; an expired lock is taken over.
- Eval: a replay run reruns only the stages from `--rerun-from`, and its earlier stages match the
  saved run byte for byte.
- A live test, skipped unless `LMSTUDIO_BASE_URL` is set, that runs one `gate_quiz` call locally.

## Open decisions

| Decision | Default here | Needed by |
| --- | --- | --- |
| Model for `economy` | muse-glimmer-1.5-30b at low effort | Task 1 spike |
| Local window for background jobs | None (any time) | Task 6 |
| Power figures | Unset; local calls shown as $0 | Task 5 |
| `FIRST_BUILD_PROFILE` | `standard` | After task 7 |
| `LATER_MODULES_PROFILE` | Batch (build-cost-reduction) | After task 7 and M4 |
| Whether to raise the router's context above 32k | No | Only if a prompt that passed needs it |
