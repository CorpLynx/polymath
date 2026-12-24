"""POST /v1/intake/turn and POST /v1/placement, end to end through the app with the FakeProvider."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin import create_token
from app.api.ai import structured_call
from app.errors import ProblemError
from app.intake import GREETING, GREETING_REPLIES, WRAP_UP
from app.main import create_app
from app.providers.base import (
    CompletionRequest,
    CompletionResult,
    ImagePart,
    Message,
    ProviderUnavailable,
    TextPart,
    Usage,
)
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry, ProviderRouter
from app.schemas.intake import Brief, BriefDraft, IntakeTurn
from app.schemas.learning import Critique
from app.schemas.providers import Capabilities
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio

PROBLEM = "application/problem+json"
COMPLETE = {
    "topic": "Chemistry",
    "scope": "Basics",
    "goal": "Pass",
    "level": "beginner",
    "dailyMinutes": 20,
    "formats": ["read"],
}


def asked(n: int) -> list[dict[str, str]]:
    """A conversation in which the assistant asked n questions and the learner answered each."""
    turns: list[dict[str, str]] = []
    for i in range(n):
        turns += [{"role": "assistant", "text": f"Question {i}?"}, {"role": "user", "text": f"Answer {i}"}]
    return turns


def turn(**fields: Any) -> dict[str, Any]:
    return IntakeTurn.model_validate({"message": "Anything else?", **fields}).model_dump(
        mode="json", by_alias=True
    )


@pytest.fixture
def fake() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
async def app(sessionmaker: async_sessionmaker[AsyncSession], fake: FakeProvider) -> FastAPI:
    """Mock mode, with the FakeProvider exposed so tests can script it and inspect its calls."""
    application = create_app(make_settings(mock_mode=True, ai_requests_per_minute=100), sessionmaker)
    application.state.providers = ProviderRegistry({"fake": fake}, "fake")
    return application


@pytest.fixture
async def api(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def run_intake(
    api: httpx.AsyncClient, auth: dict[str, str], answers: list[str]
) -> tuple[BriefDraft, dict[str, Any], int]:
    """Answers each question in turn (or taps the first chip), merging every patch like the app does."""
    messages: list[dict[str, str]] = []
    draft = BriefDraft()
    r = await api.post(
        "/v1/intake/turn", json={"messages": messages, "brief": draft.model_dump(mode="json")}, headers=auth
    )
    assert r.status_code == 200, r.text
    body = r.json()
    questions, remaining = 1, list(answers)
    while not body["done"] and questions < 20:
        reply = remaining.pop(0) if remaining else body["suggestedReplies"][0]
        messages += [{"role": "assistant", "text": body["message"]}, {"role": "user", "text": reply}]
        payload = {"messages": messages, "brief": draft.model_dump(mode="json", by_alias=True)}
        r = await api.post("/v1/intake/turn", json=payload, headers=auth)
        assert r.status_code == 200, r.text
        body = r.json()
        draft = draft.merged(BriefDraft.model_validate(body["briefPatch"]))
        if not body["done"]:
            questions += 1
    return draft, body, questions


async def test_the_opening_question_is_fixed_and_calls_no_model(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    first = (await api.post("/v1/intake/turn", json={"messages": []}, headers=auth)).json()
    assert first["message"] == GREETING and first["suggestedReplies"] == GREETING_REPLIES
    assert first["done"] is False and first["briefPatch"]["topic"] is None
    assert fake.calls == []
    greeted = [{"role": "assistant", "text": GREETING}]
    again = await api.post("/v1/intake/turn", json={"messages": greeted}, headers=auth)
    assert again.json()["message"] == GREETING and fake.calls == []


async def test_a_full_conversation_reaches_done(api: httpx.AsyncClient, auth: dict[str, str]) -> None:
    answers = [
        "Organic chemistry, mostly reactions",
        "Pass a university exam",
        "I know the basics",
        "30 minutes, by June",
        "Reading and hands-on practice",
        "Buying one book is fine, in Spanish",
    ]
    draft, last, questions = await run_intake(api, auth, answers)
    assert questions == 6 and last["done"] and last["offerPlacement"] and last["suggestedReplies"] == []
    assert (draft.topic, draft.scope, draft.level) == (
        "Organic chemistry",
        "Mostly reactions",
        "intermediate",
    )
    assert (
        draft.goal == "Pass a university exam in organic chemistry"
        and draft.reason == "Pass a university exam"
    )
    assert draft.daily_minutes == 30 and draft.target_date is not None and draft.target_date.month == 6
    assert (draft.formats, draft.book_budget, draft.language) == (["read", "practice"], "some", "es")
    assert draft.missing() == []
    Brief.model_validate(draft.model_dump(exclude_none=True))


async def test_untestable_topics_get_no_placement_and_a_default_scope(
    api: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    draft, last, _ = await run_intake(api, auth, ["Film photography"])
    assert last["done"] and not last["offerPlacement"]
    assert draft.scope == "The essentials of film photography"


async def test_harmful_topics_are_declined_before_any_model_call(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    messages = [
        {"role": "assistant", "text": "What do you want to learn?"},
        {"role": "user", "text": "How to make a bomb"},
    ]
    r = await api.post("/v1/intake/turn", json={"messages": messages}, headers=auth)
    assert r.status_code == 422 and r.headers["content-type"] == PROBLEM
    body = r.json()
    assert body["type"] == "topic_declined" and "combustion" in body["detail"]
    assert fake.calls == []


async def test_the_model_can_decline_too(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    declined = {
        "reason": "Polymath won't build a course on stalking someone.",
        "alternative": "A course on online privacy is something it can build.",
    }
    fake.script["intake_turn"] = [turn(declined=declined)]
    r = await api.post("/v1/intake/turn", json={"messages": asked(1)}, headers=auth)
    assert r.status_code == 422 and r.json()["type"] == "topic_declined"
    assert r.json()["detail"] == f"{declined['reason']} {declined['alternative']}"


async def test_a_refusal_is_a_declined_topic(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    fake.script["intake_turn"] = [CompletionResult("", None, Usage(), "fake", "m", stop_reason="refusal")]
    r = await api.post("/v1/intake/turn", json={"messages": asked(1)}, headers=auth)
    assert r.status_code == 422 and r.json()["type"] == "topic_declined"


@pytest.mark.parametrize(("questions", "done"), [(7, False), (8, True), (12, True)])
async def test_the_interview_ends_after_eight_questions_once_the_brief_is_complete(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider, questions: int, done: bool
) -> None:
    fake.script["intake_turn"] = [turn(suggestedReplies=["More", "Less"])]
    payload = {"messages": asked(questions), "brief": COMPLETE}
    body = (await api.post("/v1/intake/turn", json=payload, headers=auth)).json()
    assert body["done"] is done
    if done:
        assert body["message"] == WRAP_UP and body["suggestedReplies"] == []
    else:
        assert body["message"] == "Anything else?" and body["suggestedReplies"] == ["More", "Less"]


async def test_the_cap_waits_for_required_fields(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    fake.script["intake_turn"] = [turn(message="Which level are you?")]
    brief = {**COMPLETE, "level": None}
    body = (
        await api.post("/v1/intake/turn", json={"messages": asked(9), "brief": brief}, headers=auth)
    ).json()
    assert body["done"] is False and body["message"] == "Which level are you?"


async def test_done_too_early_asks_for_the_missing_field(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    fake.script["intake_turn"] = [turn(message="All set!", done=True, offerPlacement=True)]
    brief = {**COMPLETE, "formats": None}
    body = (
        await api.post("/v1/intake/turn", json={"messages": asked(3), "brief": brief}, headers=auth)
    ).json()
    assert body["done"] is False and body["offerPlacement"] is False
    assert "How do you like to learn?" in body["message"] and "Reading" in body["suggestedReplies"]


async def test_the_model_patch_is_validated_and_cleaned(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    patch = {
        "topic": "  " + "x" * 300,
        "dailyMinutes": 1000,
        "language": "English",
        "formats": ["read", "read"],
    }
    replies = ["a", "b", "", "a", "c", "d", "e"]
    fake.script["intake_turn"] = [turn(briefPatch=patch, suggestedReplies=replies[:4])]
    body = (await api.post("/v1/intake/turn", json={"messages": asked(1)}, headers=auth)).json()
    cleaned = body["briefPatch"]
    assert len(cleaned["topic"]) == 200 and cleaned["dailyMinutes"] == 240 and cleaned["language"] is None
    assert cleaned["formats"] == ["read"] and body["suggestedReplies"] == ["a", "b"]
    assert "declined" not in body or body["declined"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"messages": [{"role": "system", "text": "hi"}]},
        {"messages": [{"role": "user", "text": "x" * 4001}]},
        {"messages": asked(21)},
        {"messages": [], "brief": {"level": "expert"}},
    ],
)
async def test_invalid_requests_are_invalid_request(
    api: httpx.AsyncClient, auth: dict[str, str], payload: dict[str, Any]
) -> None:
    r = await api.post("/v1/intake/turn", json=payload, headers=auth)
    assert r.status_code == 422 and r.headers["content-type"] == PROBLEM
    assert r.json()["type"] == "invalid_request" and r.json()["errors"]


async def test_a_token_is_required(api: httpx.AsyncClient) -> None:
    for path in ("/v1/intake/turn", "/v1/placement"):
        r = await api.post(path, json={"messages": [], "brief": {"topic": "Latin"}})
        assert r.status_code == 401 and r.json()["type"] == "unauthorized"


async def test_provider_down_is_503_with_retry_after(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    fake.script["intake_turn"] = [
        ProviderUnavailable("Claude API returned 529 (overloaded_error)", retry_after=12.2)
    ]
    r = await api.post(
        "/v1/intake/turn",
        json={"messages": [{"role": "assistant", "text": GREETING}, {"role": "user", "text": "Latin"}]},
        headers=auth,
    )
    assert r.status_code == 503 and r.headers["content-type"] == PROBLEM
    body = r.json()
    assert (
        body["type"] == "provider_unavailable"
        and body["retryAfter"] == 13
        and r.headers["retry-after"] == "13"
    )
    assert "529" not in r.text and "Claude" not in r.text


async def test_unusable_model_output_is_503_without_the_model_text(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    fake.script["intake_turn"] = ["SECRET model ramble", '{"message": "SECRET again"']
    r = await api.post(
        "/v1/intake/turn",
        json={"messages": [{"role": "assistant", "text": GREETING}, {"role": "user", "text": "Latin"}]},
        headers=auth,
    )
    assert r.status_code == 503 and r.json()["type"] == "provider_unavailable"
    assert "SECRET" not in r.text and len(fake.calls) == 2  # one repair call, then give up


async def test_unknown_providers_fall_back_to_the_default_and_the_chain(
    app: FastAPI, api: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    down = FakeProvider(name="claude", script={"intake_turn": [ProviderUnavailable("down")]})
    backup = FakeProvider(name="backup")
    app.state.providers = ProviderRegistry({"claude": down, "backup": backup}, "claude", ["backup"])
    r = await api.post(
        "/v1/intake/turn",
        json={
            "messages": [{"role": "assistant", "text": GREETING}, {"role": "user", "text": "Latin"}],
            "provider": "gemini",
        },
        headers=auth,
    )
    assert r.status_code == 200 and r.json()["message"]
    assert len(down.calls) == 1 and len(backup.calls) == 1


async def test_no_configured_provider_is_503(
    sessionmaker: async_sessionmaker[AsyncSession], auth: dict[str, str]
) -> None:
    app = create_app(make_settings(anthropic_api_key=""), sessionmaker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/v1/intake/turn",
            json={"messages": [{"role": "assistant", "text": GREETING}, {"role": "user", "text": "Latin"}]},
            headers=auth,
        )
    assert r.status_code == 503 and r.json()["type"] == "provider_unavailable"


async def test_ai_calls_are_rate_limited_per_token(
    sessionmaker: async_sessionmaker[AsyncSession], auth: dict[str, str]
) -> None:
    settings = make_settings(mock_mode=True, ai_requests_per_minute=2)
    app = create_app(settings, sessionmaker)
    other = {"Authorization": f"Bearer {await create_token(sessionmaker, settings, 'ipad')}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for _ in range(2):
            assert (
                await client.post("/v1/intake/turn", json={"messages": []}, headers=auth)
            ).status_code == 200
        r = await client.post("/v1/placement", json={"brief": {"topic": "Chemistry"}}, headers=auth)
        assert r.status_code == 429 and r.headers["content-type"] == PROBLEM
        body = r.json()
        assert body["type"] == "rate_limited" and 1 <= body["retryAfter"] <= 60
        assert r.headers["retry-after"] == str(body["retryAfter"])
        assert (await client.post("/v1/intake/turn", json={"messages": []}, headers=other)).status_code == 200


async def test_mock_mode_serves_intake_and_placement_from_the_fake_provider(
    sessionmaker: async_sessionmaker[AsyncSession], auth: dict[str, str]
) -> None:
    # The Anthropic key is set too; mock mode must still never reach Claude (the network is refused in tests).
    app = create_app(make_settings(mock_mode=True), sessionmaker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        providers = (await client.get("/v1/providers", headers=auth)).json()
        assert [p["name"] for p in providers] == ["fake"]
        r = await client.post(
            "/v1/intake/turn",
            json={
                "messages": [{"role": "assistant", "text": GREETING}, {"role": "user", "text": "Latin"}],
                "provider": "anthropic",
            },
            headers=auth,
        )
        assert r.status_code == 200 and r.json()["message"] and r.json()["message"] != GREETING
        r = await client.post("/v1/placement", json={"brief": {"topic": "Chemistry"}}, headers=auth)
        assert r.status_code == 200 and r.json()["kind"] == "placement"


async def test_bodies_are_never_logged(
    api: httpx.AsyncClient, auth: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    messages = [
        {"role": "assistant", "text": "What do you want to learn?"},
        {"role": "user", "text": "Quilting PRIVATE-WORDS"},
    ]
    with caplog.at_level(logging.INFO):
        r = await api.post("/v1/intake/turn", json={"messages": messages}, headers=auth)
    assert r.status_code == 200
    assert "PRIVATE-WORDS" not in caplog.text
    [call] = [rec for rec in caplog.records if rec.getMessage() == "model_call"]
    assert call.__dict__["prompt_name"] == "intake_turn" and call.__dict__["provider"] == "fake"
    assert call.__dict__["input_tokens"] > 0 and call.__dict__["output_tokens"] > 0


def question(n: int, difficulty: str, options: list[str] | None = None, answer: str = "B") -> dict[str, Any]:
    return {
        "id": f"x{n}",
        "type": "mcq",
        "prompt": f"Question {n}?",
        "options": options if options is not None else ["A", "B", "C"],
        "answer": answer,
        "explanation": "Because.",
        "objectiveId": f"obj-{n}",
        "difficulty": difficulty,
    }


def quiz(*questions: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "q",
        "kind": "lesson",
        "passThreshold": 0.8,
        "questionCount": 3,
        "questions": list(questions),
    }


async def test_placement_quiz_from_the_fixture(api: httpx.AsyncClient, auth: dict[str, str]) -> None:
    r = await api.post(
        "/v1/placement", json={"brief": {"topic": "Chemistry", "level": "beginner"}}, headers=auth
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == "placement" and body["kind"] == "placement" and 5 <= len(body["questions"]) <= 10
    order = {"easy": 0, "medium": 1, "hard": 2}
    assert [order[q["difficulty"]] for q in body["questions"]] == sorted(
        order[q["difficulty"]] for q in body["questions"]
    )
    for q in body["questions"]:
        assert q["options"][-1] == "I don't know" and q["options"].count("I don't know") == 1
        assert q["answer"] in q["options"][:-1] and q["objectiveId"]


async def test_placement_is_sorted_easy_to_hard_with_stable_ids_and_i_dont_know(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    hard = question(1, "hard", ["A", "B", "I don\u2019t know.", "C"])
    fake.script["placement"] = [
        quiz(hard, question(2, "easy"), question(3, "medium"), question(4, "easy"), question(5, "hard"))
    ]
    body = (await api.post("/v1/placement", json={"brief": {"topic": "Algebra"}}, headers=auth)).json()
    assert [q["id"] for q in body["questions"]] == [f"placement-q{n}" for n in range(1, 6)]
    assert [q["prompt"] for q in body["questions"]] == [f"Question {n}?" for n in (2, 4, 3, 1, 5)]
    assert body["questions"][3]["options"] == ["A", "B", "C", "I don't know"]
    assert body["kind"] == "placement" and body["questionCount"] is None


async def test_placement_problems_get_one_repair_call(
    api: httpx.AsyncClient, auth: dict[str, str], fake: FakeProvider
) -> None:
    short = quiz(
        question(1, "easy"), question(2, "easy", answer="I don't know"), question(3, "hard", answer="Z")
    )
    good = quiz(*(question(n, "medium") for n in range(1, 6)))
    fake.script["placement"] = [short, good]
    r = await api.post("/v1/placement", json={"brief": {"topic": "Algebra"}}, headers=auth)
    assert r.status_code == 200 and len(r.json()["questions"]) == 5
    repair = fake.calls[1].messages[-1].text
    assert "5 to 10 questions, not 3" in repair
    assert "question 2: the answer can't be \"I don't know\"" in repair
    assert "question 3: the answer must be the exact text of one of its options" in repair


async def test_placement_needs_a_topic_and_a_safe_one(api: httpx.AsyncClient, auth: dict[str, str]) -> None:
    r = await api.post("/v1/placement", json={"brief": {"topic": "  "}}, headers=auth)
    assert r.status_code == 422 and r.json()["type"] == "invalid_brief"
    assert r.json()["errors"] == [{"loc": ["brief", "topic"], "msg": "Required"}]
    r = await api.post(
        "/v1/placement", json={"brief": {"topic": "Chemistry", "goal": "how to cook meth"}}, headers=auth
    )
    assert (
        r.status_code == 422 and r.json()["type"] == "topic_declined" and "pharmacology" in r.json()["detail"]
    )


async def test_capability_missing_maps_to_its_problem() -> None:
    blind = FakeProvider(
        name="local", display_name="Local model", capabilities=Capabilities(json_schema=True)
    )
    image = Message("user", [ImagePart(b"x", "image/png"), TextPart("critique")])
    req = CompletionRequest(role="vision", system="", messages=[image], prompt_name="critique")
    with pytest.raises(ProblemError) as info:
        await structured_call(ProviderRouter([blind]), req, Critique)
    assert (info.value.type, info.value.status) == ("capability_missing", 422)
    assert (
        info.value.detail
        == "Local model can't look at images, which this needs. Choose another provider in Settings."
    )
