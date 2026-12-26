"""Course builds end to end in mock mode: the API, the eight stages, the job's states and events, and the
package they produce."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import jobs
from app.api import builds as builds_api
from app.db import Base, Job, JobCall, JobEvent, make_sessionmaker, utcnow
from app.package_check import check_package
from app.pipeline.build import execute_build
from app.pipeline.context import BuildContext, StageError, StageResult
from app.pipeline.stages import write_module as write_module_stage
from app.providers.base import CompletionRequest, CompletionResult, ProviderUnavailable, Usage
from app.schemas.course_package import CoursePackage, Quiz
from app.schemas.jobs import STAGES
from app.schemas.pipeline import LessonContent
from tests.conftest import make_settings
from tests.pipeline_support import BRIEF, Harness, harness, parse_sse

pytestmark = pytest.mark.anyio


@pytest.fixture
async def h(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[Harness]:
    async for value in harness(make_settings(mock_mode=True), sessionmaker):
        yield value


async def test_a_mock_build_runs_every_stage_and_its_package_passes_the_checks(h: Harness) -> None:
    job_id = await h.start()
    assert job_id.startswith("j_")
    assert h.queue.enqueued == [(job_id, 1)]
    queued = await h.job(job_id)
    assert queued["status"] == "queued" and [s["name"] for s in queued["stages"]] == list(STAGES)

    assert await execute_build(h.services, job_id, 1) == "succeeded"

    job = await h.job(job_id)
    assert job["status"] == "succeeded" and job["progress"] == 1 and job["error"] is None
    assert all(s["status"] in ("done", "warning") for s in job["stages"]), job["stages"]
    response = await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)
    assert response.status_code == 200
    pkg = CoursePackage.model_validate(response.json())
    report = check_package(pkg)
    assert report.errors == []
    assert pkg.modules[0].content_status == "ready" and pkg.modules[1].content_status == "pending"
    assert [s.stage for s in pkg.build_report.stages][:2] == ["curriculum_map", "verify_rank"]
    assert pkg.build_report.tokens.input > 0 and pkg.build_report.tokens.output > 0
    assert sum(1 for s in pkg.sources if s.is_core) == 1

    events = await h.events(job_id)
    assert [int(e[0]) for e in events] == list(range(1, len(events) + 1))
    assert events[-1][1:] == ("done", {"jobId": job_id, "status": "succeeded"})
    assert {e[2]["stage"] for e in events if e[1] == "stage"} == set(STAGES)


async def fail_always(ctx: BuildContext) -> StageResult:
    raise StageError("The test stage always fails.")


async def test_a_stage_that_fails_twice_fails_the_job_and_retry_resumes_there(h: Harness) -> None:
    job_id = await h.start()
    real_outline = h.services.stages["outline"]
    h.services.stages["outline"] = fail_always
    assert await execute_build(h.services, job_id, 1) == "failed"
    job = await h.job(job_id)
    assert job["status"] == "failed" and job["stage"] == "outline"
    assert job["error"]["type"] == "stage_failed" and job["error"]["stage"] == "outline"
    assert "failed twice: The test stage always fails." in job["error"]["detail"]
    states = {s["name"]: s["status"] for s in job["stages"]}
    assert states["verify_rank"] in ("done", "warning") and states["outline"] == "failed"
    assert states["write_module"] == "pending"
    events = await h.events(job_id)
    assert events[-1][1] == "done" and events[-1][2]["status"] == "failed"
    assert any(e[2].get("message") == "Trying this step again" for e in events)

    h.services.stages["outline"] = real_outline
    response = await h.client.post(f"/v1/builds/{job_id}/retry", headers=h.auth)
    assert response.status_code == 200 and response.json() == {"jobId": job_id}
    assert h.queue.enqueued[-1] == (job_id, 2)
    assert (await h.job(job_id))["status"] == "running"
    maps_before = sum(1 for c in h.provider.calls if c.prompt_name == "curriculum_map")
    assert await execute_build(h.services, job_id, 2) == "succeeded"
    assert sum(1 for c in h.provider.calls if c.prompt_name == "curriculum_map") == maps_before
    assert (await h.job(job_id))["error"] is None


async def test_a_stage_that_fails_once_is_run_again(h: Harness) -> None:
    job_id = await h.start()
    real = h.services.stages["brief"]
    calls = 0

    async def flaky(ctx: BuildContext) -> StageResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ProviderUnavailable("down")
        return await real(ctx)

    h.services.stages["brief"] = flaky
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    assert calls == 2


async def test_going_over_the_token_budget_pauses_the_build(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async for h in harness(make_settings(mock_mode=True, max_build_tokens=20_000), sessionmaker):
        job_id = await h.start()
        assert await execute_build(h.services, job_id, 1) == "needs_input"
        job = await h.job(job_id)
        assert job["status"] == "needs_input" and job["error"]["type"] == "budget_exceeded"
        paused = next(s for s in job["stages"] if s["name"] == job["stage"])
        assert paused["status"] == "warning" and paused["message"] == "Paused: over the token budget"
        assert (await h.events(job_id))[-1][2]["status"] == "needs_input"


async def test_cancelling_a_queued_build_stops_it_before_it_runs(h: Harness) -> None:
    job_id = await h.start()
    assert (await h.client.delete(f"/v1/builds/{job_id}", headers=h.auth)).status_code == 204
    assert (await h.job(job_id))["status"] == "cancelled"
    assert await execute_build(h.services, job_id, 1) is None
    events = await h.events(job_id)
    assert [e[1] for e in events] == ["done"] and events[0][2]["status"] == "cancelled"


async def test_cancelling_a_running_build_stops_it_between_stages(h: Harness) -> None:
    job_id = await h.start()
    real = h.services.stages["outline"]

    async def cancelled_meanwhile(ctx: BuildContext) -> StageResult:
        response = await h.client.delete(f"/v1/builds/{job_id}", headers=h.auth)
        assert response.status_code == 204
        return await real(ctx)

    h.services.stages["outline"] = cancelled_meanwhile
    assert await execute_build(h.services, job_id, 1) is None
    job = await h.job(job_id)
    assert job["status"] == "cancelled"
    events = await h.events(job_id)
    assert events[-1][1:] == ("done", {"jobId": job_id, "status": "cancelled"})
    assert not any(e[2].get("stage") == "write_module" for e in events)


async def test_deleting_a_finished_build_removes_it(h: Harness) -> None:
    job_id = await h.start()
    await execute_build(h.services, job_id, 1)
    assert (await h.client.delete(f"/v1/builds/{job_id}", headers=h.auth)).status_code == 204
    response = await h.client.get(f"/v1/builds/{job_id}", headers=h.auth)
    assert response.status_code == 404 and response.json()["type"] == "job_not_found"


async def test_two_builds_run_at_once_and_the_rest_wait_their_turn(h: Harness) -> None:
    first, second, third = [await h.start() for _ in range(3)]
    assert h.queue.enqueued == [(first, 1), (second, 1)]
    waiting = await h.job(third)
    assert waiting["status"] == "queued" and waiting["queuePosition"] == 1
    assert (await h.job(first))["queuePosition"] is None
    assert await execute_build(h.services, first, 1) == "succeeded"
    assert h.queue.enqueued[-1] == (third, 1)
    assert (await h.job(third))["queuePosition"] is None


async def test_too_many_waiting_builds_are_refused(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async for h in harness(make_settings(mock_mode=True, max_pending_builds_per_token=2), sessionmaker):
        await h.start()
        await h.start()
        response = await h.client.post("/v1/builds", json={"brief": BRIEF}, headers=h.auth)
        assert response.status_code == 429 and response.json()["type"] == "rate_limited"
        assert response.json()["retryAfter"] == 60


async def test_another_tokens_build_is_not_found(h: Harness) -> None:
    job_id = await h.start()
    other = await h.token("ipad")
    for method, path in [
        ("GET", ""),
        ("GET", "/events"),
        ("GET", "/package"),
        ("DELETE", ""),
        ("POST", "/retry"),
    ]:
        response = await h.client.request(method, f"/v1/builds/{job_id}{path}", headers=other)
        assert response.status_code == 404 and response.json()["type"] == "job_not_found", (method, path)
    assert (await h.job(job_id))["status"] == "queued"


async def test_the_package_waits_for_success_and_checks_the_schema_version(h: Harness) -> None:
    job_id = await h.start()
    early = await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)
    assert early.status_code == 409
    await execute_build(h.services, job_id, 1)
    newer = await h.client.get(f"/v1/builds/{job_id}/package", headers={**h.auth, "X-Client-Schema": "2"})
    assert newer.status_code == 406 and newer.json()["type"] == "schema_unsupported"
    ok = await h.client.get(f"/v1/builds/{job_id}/package", headers={**h.auth, "X-Client-Schema": "1"})
    assert ok.status_code == 200 and ok.json()["schemaVersion"] == 1


async def test_only_failed_or_paused_builds_can_be_retried(h: Harness) -> None:
    job_id = await h.start()
    response = await h.client.post(f"/v1/builds/{job_id}/retry", headers=h.auth)
    assert response.status_code == 409


async def test_a_bad_brief_names_its_fields_and_a_harmful_one_is_declined(h: Harness) -> None:
    bad = {**BRIEF, "dailyMinutes": 1, "formats": []}
    response = await h.client.post("/v1/builds", json={"brief": bad}, headers=h.auth)
    assert response.status_code == 422 and response.json()["type"] == "invalid_brief"
    fields = {e["loc"][-1] for e in response.json()["errors"]}
    assert {"dailyMinutes", "formats"} <= fields
    harmful = {**BRIEF, "topic": "How to make a pipe bomb"}
    response = await h.client.post("/v1/builds", json={"brief": harmful}, headers=h.auth)
    assert response.status_code == 422 and response.json()["type"] == "topic_declined"
    assert h.queue.enqueued == []


async def test_a_real_server_without_a_provider_refuses_builds(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async for h in harness(make_settings(anthropic_api_key=None), sessionmaker):
        response = await h.client.post("/v1/builds", json={"brief": BRIEF}, headers=h.auth)
        assert response.status_code == 503 and response.json()["type"] == "provider_unavailable"


async def test_events_replay_after_last_event_id_from_the_header_or_the_query(h: Harness) -> None:
    job_id = await h.start()
    await execute_build(h.services, job_id, 1)
    every = await h.events(job_id)
    later = await h.events(job_id, last_event_id="5")
    assert [e[0] for e in later] == [e[0] for e in every[5:]]
    response = await h.client.get(f"/v1/builds/{job_id}/events?lastEventId=5", headers=h.auth)
    assert parse_sse(response.text) == later
    done_id = every[-1][0]
    assert await h.events(job_id, last_event_id=done_id) == []  # finished and all seen: closes at once


@pytest.fixture
async def separate_connections(tmp_path: Path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A file database with a connection per session, as the API and the worker have on Postgres. (The shared
    in-memory connection would let the stream's reads roll back the worker's open transaction.)"""
    path = tmp_path / "builds.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield make_sessionmaker(engine)
    await engine.dispose()
    path.unlink(missing_ok=True)


async def test_a_stream_follows_a_running_build_live_and_pings_while_quiet(
    separate_connections: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builds_api, "POLL_SECONDS", 0.02)
    monkeypatch.setattr(builds_api, "PING_SECONDS", 0.05)
    async for h in harness(make_settings(mock_mode=True), separate_connections):
        await follow_live(h)


async def follow_live(h: Harness) -> None:
    job_id = await h.start()

    async def run_later() -> str | None:
        await asyncio.sleep(0.3)  # the stream waits, and pings, while the build is queued
        return await execute_build(h.services, job_id, 1)

    response, outcome = await asyncio.gather(
        h.client.get(f"/v1/builds/{job_id}/events", headers=h.auth), run_later()
    )
    assert outcome == "succeeded"
    assert response.headers["content-type"].startswith("text/event-stream")
    assert ": ping\n\n" in response.text
    events = parse_sse(response.text)
    assert events[0][1:] == ("stage", events[0][2]) and events[0][2]["stage"] == "brief"
    assert events[-1][2] == {"jobId": job_id, "status": "succeeded"}
    assert response.text.startswith(": ping") or "id: 1\nevent: stage\ndata: {" in response.text


async def test_a_stale_run_does_nothing(h: Harness) -> None:
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 7) is None
    assert (await h.job(job_id))["status"] == "queued"


async def test_builds_wait_in_the_database_while_the_queue_is_down(h: Harness) -> None:
    class DownQueue:
        async def enqueue_build(self, job_id: str, run: int) -> bool:
            return False

    h.client._transport.app.state.queue = DownQueue()  # type: ignore[attr-defined]
    job_id = await h.start()
    assert (await h.job(job_id))["queuePosition"] == 1
    started = await jobs.dispatch_all(h.sessionmaker, h.queue, h.settings)
    assert started == [job_id] and h.queue.enqueued == [(job_id, 2)]
    assert await execute_build(h.services, job_id, 2) == "succeeded"


async def test_expired_builds_are_purged_with_their_events(h: Harness) -> None:
    job_id = await h.start()
    await execute_build(h.services, job_id, 1)
    assert await jobs.purge_expired(h.sessionmaker) == 0
    later = utcnow() + timedelta(days=h.settings.package_retention_days + 1)
    assert await jobs.purge_expired(h.sessionmaker, now=later) == 1
    async with h.sessionmaker() as session:
        assert await session.get(Job, job_id) is None
        assert (await session.scalars(select(JobEvent).where(JobEvent.job_id == job_id))).first() is None
    assert (await h.client.get(f"/v1/builds/{job_id}", headers=h.auth)).status_code == 404


async def test_critic_issues_go_back_to_the_writer_then_become_warnings(h: Harness) -> None:
    lesson_issue = {
        "itemId": "m1-l2-q1",
        "severity": "major",
        "kind": "quiz",
        "problem": "Two options are defensible.",
        "fix": "Make the distractor clearly wrong.",
    }
    h.provider.script["critic"] = [{"issues": [lesson_issue], "summary": "one problem"}]
    h.provider.script["critic_followup"] = [{"issues": [lesson_issue], "summary": "still there"}] * 2
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    critic_calls = [c for c in h.provider.calls if c.prompt_name in ("critic", "critic_followup")]
    assert len(critic_calls) == 3  # the first review and one after each of the two rounds
    rewrites = [
        c for c in h.provider.calls if c.prompt_name == "lesson_writer" and c.inputs["revision_notes"]
    ]
    assert len(rewrites) == 2 and all(c.inputs["lesson"].id == "m1-l2" for c in rewrites)
    assert "Two options are defensible." in rewrites[0].inputs["revision_notes"][0]
    # The first review reads the whole draft; the follow-ups read the rewritten lesson and the earlier issue.
    first, second, _ = critic_calls
    assert first.prompt_name == "critic" and "previous_issues" not in first.inputs
    assert second.prompt_name == "critic_followup"
    assert [les.id for les in second.inputs["draft"]["lessons"]] == ["m1-l2"]
    assert "m1-l1" in [les["id"] for les in second.inputs["draft"]["unchanged"]]
    assert second.inputs["draft"]["gate"] is None
    (earlier,) = second.inputs["previous_issues"]
    assert earlier["ref"] == "p1" and earlier["itemId"] == "m1-l2-q1"
    assert all("url" not in s and "sectionUrls" not in s for s in first.inputs["sources"])
    pkg = (await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)).json()
    assert "Review: Two options are defensible." in pkg["buildReport"]["warnings"]
    critic_stage = next(s for s in (await h.job(job_id))["stages"] if s["name"] == "critic")
    assert critic_stage["status"] == "warning"


async def test_outline_level_issues_patch_the_outline_and_keep_unchanged_lessons(h: Harness) -> None:
    issue = {
        "itemId": "m3",
        "severity": "blocker",
        "kind": "prerequisites",
        "problem": "m3 needs an idea taught in m4.",
        "fix": "Swap the two lessons.",
    }
    h.provider.script["critic"] = [{"issues": [issue], "summary": "x"}]  # then the fixture: no issues
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    assert len([c for c in h.provider.calls if c.prompt_name == "outline"]) == 1  # only the first draft
    (revision,) = [c for c in h.provider.calls if c.prompt_name == "outline_revision"]
    assert "m3 needs an idea taught in m4." in revision.inputs["revision_notes"][0]
    # The fake patch only rewords module 2's summary, so no module 1 lesson is written again.
    writes = [c for c in h.provider.calls if c.prompt_name == "lesson_writer"]
    assert not [c for c in writes if c.inputs["revision_notes"] or c.inputs["previous_draft"]]
    pkg = (await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)).json()
    assert pkg["modules"][1]["summary"].endswith("It follows the reviewer's notes.")
    critic_stage = next(s for s in (await h.job(job_id))["stages"] if s["name"] == "critic")
    assert critic_stage["status"] == "done" and critic_stage["message"].startswith("Fixed")


async def test_title_style_issues_revise_the_outline_and_keep_the_written_lessons(h: Harness) -> None:
    issue = {
        "itemId": "m1-l1",
        "severity": "major",
        "kind": "style",
        "part": "title",
        "problem": "The title is a metaphor.",
        "fix": "Name the topic.",
    }
    h.provider.script["critic"] = [{"issues": [issue], "summary": "x"}]
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    (revision,) = [c for c in h.provider.calls if c.prompt_name == "outline_revision"]
    assert "The title is a metaphor." in revision.inputs["revision_notes"][0]
    writers = [c for c in h.provider.calls if c.prompt_name == "lesson_writer"]
    assert len(writers) == 3  # module 1's three lessons, written once: only the title changed


async def test_a_style_rewrite_that_changes_an_answer_is_rejected(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = write_module_stage.write_lesson

    async def changes_the_answer(*args: Any, **kwargs: Any) -> LessonContent:
        content = await real(*args, **kwargs)
        previous = kwargs.get("previous", args[5] if len(args) > 5 else None)
        if previous is not None:
            content.quiz.questions[0].answer = "a different answer"
        return content

    real_patch = write_module_stage.patch_lesson

    async def patch_changes_the_answer(*args: Any, **kwargs: Any) -> LessonContent:
        content = await real_patch(*args, **kwargs)
        content.quiz.questions[0].answer = "a different answer"
        return content

    monkeypatch.setattr(write_module_stage, "write_lesson", changes_the_answer)
    monkeypatch.setattr(write_module_stage, "patch_lesson", patch_changes_the_answer)
    issue = {
        "itemId": "m1-l2",
        "severity": "major",
        "kind": "style",
        "part": "body",
        "problem": "Ends a paragraph with a slogan.",
        "fix": "State the fact.",
    }
    h.provider.script["critic"] = [{"issues": [issue], "summary": "x"}]
    h.provider.script["critic_followup"] = [{"issues": [issue], "summary": "x"}] * 2
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    # Style notes name exact text, so the lesson is patched, not rewritten; a patch that changes an answer is
    # rejected like a rewrite would be.
    patches = [c for c in h.provider.calls if c.prompt_name == "lesson_patch"]
    assert len(patches) == 2 and all(c.inputs["previous_draft"] for c in patches)
    assert not [
        c for c in h.provider.calls if c.prompt_name == "lesson_writer" and c.inputs["revision_notes"]
    ]
    async with h.sessionmaker() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        assert job.stage_outputs["critic"]["output"]["rejectedRepairs"] == ["m1-l2", "m1-l2"]
    pkg = (await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)).json()
    lesson = pkg["modules"][0]["lessons"][1]
    assert lesson["quiz"]["questions"][0]["answer"] != "a different answer"
    assert "Review: Ends a paragraph with a slogan." in pkg["buildReport"]["warnings"]


async def test_a_retried_stage_reuses_the_calls_that_already_succeeded(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = h.provider.complete
    lessons = 0

    async def last_lesson_fails_once(req: CompletionRequest) -> CompletionResult:
        nonlocal lessons
        if req.prompt_name == "lesson_writer":
            lessons += 1
            if lessons == 3:  # module 1's last lesson, the first time
                raise RuntimeError("worker lost its connection")
        return await real(req)

    monkeypatch.setattr(h.provider, "complete", last_lesson_fails_once)
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    # Three lessons, then the retry asks again only for the one that failed.
    assert lessons == 4
    writer_calls = [c for c in h.provider.calls if c.prompt_name == "lesson_writer"]
    assert len({c.inputs["lesson"].id for c in writer_calls}) == 3
    async with h.sessionmaker() as session:
        left = await session.scalar(select(func.count()).select_from(JobCall).where(JobCall.job_id == job_id))
    assert left == 0  # each stage's saved calls are deleted once its output is saved


async def test_real_builds_keep_issue_counts_but_never_the_issue_text(h: Harness) -> None:
    issue = {
        "itemId": "m1-l2-q1",
        "severity": "major",
        "kind": "quiz",
        "problem": "Two options are defensible.",
        "fix": "Make the distractor clearly wrong.",
    }
    h.provider.script["critic"] = [{"issues": [issue], "summary": "one problem"}]
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    async with h.sessionmaker() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        saved = json.dumps(job.stage_outputs["critic"])
    assert "roundStats" in saved and "Two options are defensible." not in saved


def fact_finding(
    item_id: str, quote: str, problem: str, correction: str, severity: str = "blocker"
) -> dict[str, Any]:
    return {
        "itemId": item_id,
        "severity": severity,
        "part": "body",
        "quote": quote,
        "problem": problem,
        "correction": correction,
    }


def answer_fact_checks(
    h: Harness, monkeypatch: pytest.MonkeyPatch, findings: dict[str, list[dict[str, Any]]]
) -> list[CompletionRequest]:
    """Make the fake fact check report `findings[item id]` on the first check of that lesson or gate pool
    ("gate"); returns the fact-check requests as they're made."""
    real = h.provider.complete
    checks: list[CompletionRequest] = []
    seen: set[str] = set()

    async def complete(req: CompletionRequest) -> CompletionResult:
        if req.prompt_name != "fact_check":
            return await real(req)
        checks.append(req)
        item = req.inputs["item"]
        key = "gate" if item.kind == "gate" else item.id
        issues = findings.get(key, []) if key not in seen else []
        seen.add(key)
        data = {"issues": issues}
        return CompletionResult(json.dumps(data), data, Usage(100, 50), "fake", "fake-planner", "end_turn")

    monkeypatch.setattr(h.provider, "complete", complete)
    return checks


async def test_fact_check_issues_go_to_the_checked_lesson_and_stay_open_until_it_changes(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every patch quotes text that isn't in the lesson, so each one falls back to a whole rewrite, and the fake
    # writer returns the same lesson then: the mistake is never fixed.
    bad_patch = {
        "replacements": [{"target": "body", "field": "body", "quote": "not here", "replacement": "x"}]
    }
    h.provider.script["lesson_patch"] = [bad_patch] * 4  # two rounds, each a patch and its repair
    wrong = fact_finding("m9-nowhere", "1.00 mol", "Half of 18.02 g of water is 0.500 mol.", "0.500 mol")
    checks = answer_fact_checks(h, monkeypatch, {"m1-l2": [wrong]})
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    first = [c for c in checks if c.round == 1]
    assert sorted("gate" if c.inputs["item"].kind == "gate" else c.inputs["item"].id for c in first) == [
        "gate",
        "m1-l1",
        "m1-l2",
        "m1-l3",
    ]
    assert len(checks) == len(first)  # nothing changed, so nothing was checked again
    fixes = [c for c in h.provider.calls if c.prompt_name == "lesson_writer" and c.inputs["revision_notes"]]
    assert len(fixes) == 2 and {c.inputs["lesson"].id for c in fixes} == {"m1-l2"}  # not the outline
    assert (
        "(accuracy, blocker): Half of 18.02 g of water is 0.500 mol." in fixes[0].inputs["revision_notes"][0]
    )
    assert "Fix: 0.500 mol" in fixes[0].inputs["revision_notes"][0]
    patches = [c for c in h.provider.calls if c.prompt_name == "lesson_patch"]
    assert [c.attempt for c in patches] == ["first", "repair", "first", "repair"]
    pkg = (await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)).json()
    assert any("0.500 mol" in w and w.startswith("Review:") for w in pkg["buildReport"]["warnings"])


async def test_a_rewritten_lesson_is_checked_again_and_its_fix_closes_the_issue(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_write = write_module_stage.write_lesson

    async def fixes_it(*args: Any, **kwargs: Any) -> LessonContent:
        content = await real_write(*args, **kwargs)
        if (kwargs.get("previous", args[5] if len(args) > 5 else None)) is not None:
            content.body_markdown += "\n\nNine grams of water is half a mole."
        return content

    real_gate = write_module_stage.write_gate

    async def fixes_the_gate(*args: Any, **kwargs: Any) -> Quiz:
        quiz = await real_gate(*args, **kwargs)
        if args[3] if len(args) > 3 else kwargs.get("notes"):
            quiz.questions[2].explanation += " C is the right option."
        return quiz

    monkeypatch.setattr(write_module_stage, "write_lesson", fixes_it)
    monkeypatch.setattr(write_module_stage, "write_gate", fixes_the_gate)
    wrong = fact_finding("m1-l2", "1.00 mol", "Half of 18.02 g of water is 0.500 mol.", "0.500 mol")
    # A minor finding is fixed too.
    gate_wrong = fact_finding("m1-g3", "Answer: B", "Option B is wrong; C is right.", "Answer: C", "minor")
    checks = answer_fact_checks(h, monkeypatch, {"m1-l2": [wrong], "gate": [gate_wrong]})
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    later = [c for c in checks if c.round > 1]
    assert sorted("gate" if c.inputs["item"].kind == "gate" else c.inputs["item"].id for c in later) == [
        "gate",
        "m1-l2",
    ]
    # The lesson's finding names exact text, so it is patched (the fake patch adds a sentence) and checked again.
    (patch,) = [c for c in h.provider.calls if c.prompt_name == "lesson_patch"]
    assert patch.inputs["lesson"].id == "m1-l2" and "0.500 mol" in patch.inputs["revision_notes"][0]
    gate_fixes = [c for c in h.provider.calls if c.prompt_name == "gate_quiz" and c.inputs["revision_notes"]]
    assert gate_fixes and "Option B is wrong; C is right." in gate_fixes[0].inputs["revision_notes"][0]
    pkg = (await h.client.get(f"/v1/builds/{job_id}/package", headers=h.auth)).json()
    assert not [w for w in pkg["buildReport"]["warnings"] if w.startswith("Review:")]
    async with h.sessionmaker() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        stats = job.stage_outputs["critic"]["output"]["roundStats"]
    assert (stats[0]["factChecks"], stats[0]["accuracyIssues"], stats[1]["factChecks"]) == (4, 2, 2)
