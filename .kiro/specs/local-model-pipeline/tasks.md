# Implementation plan: Local models for part of the pipeline

The spike comes first because its answers can end the spec early: if neither local model returns
valid lessons in its 32k context, only the replay runs (task 6) are worth keeping. No learner-facing
profile uses a local model before task 7 passes. Backend checks run on dev-vm with
`scripts/check-backend.sh`. Ask the owner before any call that loads a model on archlinux-1, since a
load can unload the model another lab client is using.

---

## Phase 1: Find out what works

- [ ] 1. Spike (owner present, about an hour of GPU time)
- [ ] 1.1 Owner actions 1 to 4 from the design (Tailscale, ACL, token, expected clients); check
  dev-vm reaches `100.67.88.79:1234` and nothing else on archlinux-1
  - _Requirements: 2.1, 2.2, 2.3, 2.4_
- [ ] 1.2 From the saved 2026-12-25 packages, send three `lesson_writer` and two `gate_quiz` requests
  to each local model with the strict JSON schema: valid replies, repair rate, seconds per call,
  output tokens, and whether the 16k output limit fits in 32k
  - _Requirements: 1.2, 1.3, 1.4, 3.4_
- [ ] 1.3 Record the results and the model choice for each profile in `DECISIONS.md`; stop here if
  neither model returns valid lessons
  - _Requirements: 7.5_

## Phase 2: Provider and routing

- [ ] 2. Provider
- [ ] 2.1 `openai_compat.py`: chat completions, strict `response_format`, `reasoning_effort`, usage,
  error bodies, `finish_reason: length`; recorded-response tests
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.8_
- [ ] 2.2 `lmstudio.py`: settings, load-aware timeouts, latency, the Redis lock with expiry; lock tests
  - _Requirements: 1.6, 1.7, 5.1_

- [ ] 3. Profiles
- [ ] 3.1 `profiles:` in `providers.yaml`; loading and validation (refused prompts in app profiles,
  one local model, eval-only profiles); `standard` maps nothing and is the default
  - _Requirements: 3.1, 3.2, 3.3, 3.5, 8.1_
- [ ] 3.2 `ProfileRouter`: routing by prompt, size check against `LMSTUDIO_CONTEXT_TOKENS`, saved-call
  keys with the chosen provider and model
  - _Requirements: 3.4, 3.7_
- [ ] 3.3 Escalation for unavailability, invalid output and cut-offs; the per-job switch after 2
  unavailable calls; no build fails for local reasons
  - _Requirements: 4.1, 4.2, 4.3, 4.4_
- [ ] 3.4 Job profile in `jobs.input`; stages recorded per provider and model; parallelism 1 for
  local prompts in `write_module`
  - _Requirements: 3.6, 5.1_
- [ ] 3.5 Wait limit and optional time window for background jobs; no changes to the router or other
  clients
  - _Requirements: 5.2, 5.3, 5.4_

## Phase 3: Accounting and privacy

- [ ] 4. Accounting
- [ ] 4.1 Migration: `model_usage.latency_ms`, `model_usage.escalated`
  - _Requirements: 6.1_
- [ ] 4.2 Electricity pricing from `providers.yaml`, shown as missing until set; local minutes,
  electricity and escalations in the cost report and eval results; build time per profile
  - _Requirements: 4.5, 6.2, 6.3, 6.4_

- [ ] 5. Privacy
- [ ] 5.1 Sensitive-data checks before local calls (with the pipeline-prompt-security spec)
  - _Requirements: 10.1_
- [ ] 5.2 Record what `lmstudio-logs` keeps from Polymath's calls, for how long and who can read it
  - _Requirements: 10.2, 10.3_

## Phase 4: Comparison and use

- [ ] 6. Replay runs
- [ ] 6.1 `app.eval run --save-stages`, `--resume-from`, `--rerun-from`, `--profile`; test that a
  replay reruns only the chosen stages
  - _Requirements: 7.1, 7.2_
- [ ] 6.2 `local-smoke` profile: local model for prompts that fit, FakeProvider for the rest, eval
  only; run it once to check the prompts end to end
  - _Requirements: 8.1_

- [ ] 7. Quality comparison **(quality bar)**
- [ ] 7.1 Save stages for the comparison set, then replay from `write_module` with a Claude arm and an
  `economy` arm; grade every module 1 lesson with the Claude rubric
  - _Requirements: 7.3_
- [ ] 7.2 Apply the bar: the build-cost-reduction quality bar plus no new low-accuracy lessons,
  critic blocking issues within 25%, repair rate within twice Claude's
  - _Requirements: 7.4_
- [ ] 7.3 Report the batch-price Claude arm against the local arm's Claude dollars and electricity
  - _Requirements: 9.1_
- [ ] 7.4 Record the result in `DECISIONS.md`, pass or fail; put only passing prompts in `economy`
  - _Requirements: 7.5, 7.6, 9.2_

- [ ] 8. Use (only after 7 passes)
- [ ] 8.1 `LATER_MODULES_PROFILE` for later-module jobs (with M4); `FIRST_BUILD_PROFILE`, with the
  longer-build note on the progress screen; edit jobs always `standard`
  - _Requirements: 8.2, 8.3, 8.4_
- [ ] 8.2 Owner action: enable the router's service; add the lab steps to the compendium runbook
  - _Requirements: 2.5_
