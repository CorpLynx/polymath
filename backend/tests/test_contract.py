from __future__ import annotations

import copy
import json
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import contract
from app.main import create_app
from app.package_check import check_package
from app.schemas.course_package import CoursePackage, TokenUsage
from app.statemachines import JOB_TRANSITIONS, InvalidTransition, JobStatus
from tests.conftest import make_settings


def test_committed_schema_is_up_to_date() -> None:
    """CI regenerates the schema from the Pydantic models and fails if the committed copy differs."""
    assert contract.SCHEMA_PATH.read_text() == contract.render(), "run: uv run python -m app.contract write"


def test_schema_uses_camel_case_names() -> None:
    schema = contract.course_schema()
    lesson = schema["$defs"]["Lesson"]["properties"]
    assert {"estMinutes", "bodyMarkdown", "isAIWritten", "sourceRefs", "objectiveIds"} <= set(lesson)
    assert set(schema["$defs"]["TokenUsage"]["properties"]) == {"in", "out"}
    assert schema["properties"]["schemaVersion"]["const"] == 1


def test_token_usage_wire_names() -> None:
    assert TokenUsage(input=3, output=4).model_dump() == {"in": 3, "out": 4}
    assert TokenUsage.model_validate({"in": 1, "out": 2}).input == 1


def minimal_package() -> dict[str, Any]:
    q = {"type": "mcq", "prompt": "p", "options": ["a", "b"], "answer": "a", "explanation": "e"}
    return {
        "course": {
            "title": "T",
            "subject": "S",
            "goal": "G",
            "level": "beginner",
            "dailyMinutes": 20,
            "estimatedHours": 0.6,
            "symbolName": "flask",
            "accentHue": 0.5,
        },
        "sources": [
            {
                "id": "src",
                "kind": "textbook",
                "title": "Book",
                "provider": "openstax",
                "access": "freeFullText",
                "isCore": True,
            }
        ],
        "modules": [
            {
                "id": "m1",
                "order": 1,
                "title": "M",
                "summary": "s",
                "contentStatus": "ready",
                "objectives": [{"id": f"o{i}", "text": "t", "bloomLevel": "apply"} for i in (1, 2, 3)],
                "lessons": [
                    {
                        "id": "l1",
                        "kind": "read",
                        "title": "L",
                        "estMinutes": 25,
                        "objectiveIds": ["o1"],
                        "bodyMarkdown": "Objective: x\n\n## S\n\n" + "word " * 650 + "[[cite:src @ ch. 1]]",
                        "sourceRefs": [{"sourceId": "src", "locator": "ch. 1"}],
                        "quiz": {
                            "id": "q1",
                            "kind": "lesson",
                            "questions": [{**q, "id": f"q1-{i}", "objectiveId": "o1"} for i in (1, 2, 3)],
                        },
                        "cards": [
                            {"id": f"c{i}", "type": "basic", "front": "f", "back": "b"} for i in range(6)
                        ],
                    }
                ],
                "gateQuiz": {
                    "id": "g1",
                    "kind": "gate",
                    "questionCount": 8,
                    "questions": [{**q, "id": f"g1-{i}", "objectiveId": f"o{i % 3 + 1}"} for i in range(16)],
                },
            }
        ],
    }


def test_minimal_package_passes() -> None:
    report = check_package(CoursePackage.model_validate(minimal_package()))
    assert report.errors == [] and report.warnings == []


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (
            lambda p: p["modules"][0]["lessons"][0]["cards"].append(
                {"id": "src", "type": "basic", "front": "f", "back": "b"}
            ),
            "used 2 times",
        ),
        (lambda p: p["modules"][0].update(order=2), "module order"),
        (lambda p: p["modules"][0]["lessons"][0].update(objectiveIds=["nope"]), "objective 'nope'"),
        (lambda p: p["modules"][0]["lessons"][0]["sourceRefs"].append({"sourceId": "ghost"}), "'ghost'"),
        (lambda p: p["modules"][0]["lessons"][0].update(bodyMarkdown=None), "need a lesson body"),
        (lambda p: p["modules"][0].update(gateQuiz=None), "need a gate quiz"),
        (
            lambda p: p["modules"][0]["gateQuiz"]["questions"].__setitem__(
                slice(None), [q for q in p["modules"][0]["gateQuiz"]["questions"] if q["objectiveId"] != "o3"]
            ),
            "'o3' has no gate question",
        ),
        (lambda p: p["modules"][0]["gateQuiz"]["questions"][0].update(answer="z"), "isn't among the options"),
        (lambda p: p["modules"][0]["lessons"][0]["cards"][0].update(type="cloze"), "{{c1::"),
        (lambda p: p["modules"][0].update(contentStatus="pending"), "pending modules ship without"),
        (
            lambda p: p["modules"][0]["lessons"][0].update(
                bodyMarkdown="Objective: x\n\n## S\n\n[[cite:ghost]]"
            ),
            "unknown source 'ghost'",
        ),
    ],
)
def test_package_errors(mutate: Any, fragment: str) -> None:
    raw = copy.deepcopy(minimal_package())
    mutate(raw)
    errors = check_package(CoursePackage.model_validate(raw)).errors
    assert any(fragment in e for e in errors), errors


def test_hours_far_from_lesson_time_warns() -> None:
    raw = minimal_package()
    raw["course"]["estimatedHours"] = 6
    assert any("25%" in w for w in check_package(CoursePackage.model_validate(raw)).warnings)


def test_package_round_trips_with_camel_case() -> None:
    pkg = CoursePackage.model_validate(minimal_package())
    dumped = json.loads(pkg.model_dump_json())
    assert dumped["schemaVersion"] == 1
    assert dumped["modules"][0]["lessons"][0]["isAIWritten"] is True
    assert dumped["buildReport"]["tokens"] == {"in": 0, "out": 0}
    assert CoursePackage.model_validate(dumped) == pkg


# --- build job state machine ---------------------------------------------------------------------------

ALL_PAIRS = [(a, b) for a in JobStatus for b in JobStatus]


@pytest.mark.parametrize(("current", "target"), ALL_PAIRS)
def test_job_transitions(current: JobStatus, target: JobStatus) -> None:
    allowed = {
        (JobStatus.QUEUED, JobStatus.RUNNING),
        (JobStatus.QUEUED, JobStatus.CANCELLED),
        (JobStatus.RUNNING, JobStatus.SUCCEEDED),
        (JobStatus.RUNNING, JobStatus.NEEDS_INPUT),
        (JobStatus.RUNNING, JobStatus.FAILED),
        (JobStatus.RUNNING, JobStatus.CANCELLED),
        (JobStatus.NEEDS_INPUT, JobStatus.RUNNING),
        (JobStatus.NEEDS_INPUT, JobStatus.CANCELLED),
        (JobStatus.FAILED, JobStatus.RUNNING),
        (JobStatus.FAILED, JobStatus.CANCELLED),
    }
    assert sum(len(v) for v in JOB_TRANSITIONS.values()) == len(allowed)
    if (current, target) in allowed:
        assert current.transition(target) is target
    else:
        with pytest.raises(InvalidTransition):
            current.transition(target)


# --- mock mode -----------------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_mock_mode_serves_only_the_fake_provider(
    sessionmaker: async_sessionmaker[AsyncSession], auth: dict[str, str]
) -> None:
    app = create_app(make_settings(mock_mode=True), sessionmaker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        body = (await c.get("/v1/providers", headers=auth)).json()
    assert [(p["name"], p["isDefault"]) for p in body] == [("fake", True)]
