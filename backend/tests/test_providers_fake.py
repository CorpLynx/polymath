"""FakeProvider: deterministic, offline, and every output it serves validates against its prompt's schema."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from app.pipeline import prompts
from app.providers import fake_fixtures
from app.providers.base import CompletionRequest, CompletionResult, Message, ProviderUnavailable, Usage
from app.providers.fake import FakeProvider
from app.providers.fake_fixtures.study import TUTOR_REPLY
from app.providers.schema import complexity, strict_json_schema
from app.providers.structured import complete_structured
from app.schemas.course_package import Quiz, RubricCriterion
from app.schemas.intake import BriefDraft, IntakeTurn
from app.schemas.learning import CardList, Critique, GradeResult

pytestmark = pytest.mark.anyio

# Inputs that exercise each served prompt; anything not listed gets a placeholder string.
SAMPLE_INPUTS: dict[str, dict[str, Any]] = {
    "intake_turn": {
        "today": date(2026, 12, 23),
        "brief_draft": BriefDraft(topic="Organic chemistry"),
        "conversation": [
            {"role": "assistant", "text": "Why do you want to learn organic chemistry?"},
            {"role": "user", "text": "Pass a university exam"},
        ],
    },
    "grade": {
        "question": "Define a mole.",
        "expected": "6.022e23 particles",
        "answer": "6.022e23 particles.",
    },
    "critique": {
        "rubric": [
            RubricCriterion(id="comp", name="Composition", description="Balance and framing"),
            RubricCriterion(id="light", name="Light", description="Use of light"),
            RubricCriterion(id="focus", name="Focus", description="Sharpness where it matters"),
        ],
        "previous": "",
    },
    "curriculum_map": {"brief": {"topic": "Film photography", "level": "beginner"}},
    "source_rank": {
        "candidates": [
            {"candidateId": "openstax:x", "kind": "textbook", "access": "freeFullText", "parts": ["§1"]},
            {"candidateId": "youtube:y", "kind": "video", "access": "freeFullText", "parts": []},
        ]
    },
    "outline": {
        "brief": {"topic": "Film photography"},
        "objectives": {"objectives": [{"id": "obj-1", "text": "Load a camera.", "cluster": "Basics"}]},
        "sources": [{"id": "core", "kind": "textbook", "isCore": True, "parts": ["ch. 1"]}],
        "revision_notes": [],
    },
    "lesson_writer": {
        "lesson": {
            "id": "m1-l1",
            "kind": "practice",
            "title": "Loading film",
            "objectiveIds": ["obj-1"],
            "sourceRefs": [{"sourceId": "core", "locator": "ch. 1"}],
        },
        "objectives": [{"id": "obj-1", "text": "Load a camera.", "bloomLevel": "apply"}],
        "sources": [{"id": "core", "kind": "textbook", "parts": ["ch. 1"]}],
        "course_title": "Film photography",
        "revision_notes": [],
    },
    "gate_quiz": {
        "question_count": "8",
        "pool_size": "16",
        "objectives": [{"id": "obj-1", "text": "Load a camera."}, {"id": "obj-2", "text": "Meter light."}],
        "revision_notes": [],
    },
    "cards_from_selection": {
        "selection": "A mole is the amount of substance that contains 6.022e23 particles. Avogadro's number "
        "links the atomic scale to grams. Molar mass is the mass of one mole of a substance."
    },
}


def request_for(name: str) -> CompletionRequest:
    prompt = prompts.load(name)
    values: dict[str, Any] = {key: f"sample {key}" for key in prompt.inputs}
    values.update(SAMPLE_INPUTS.get(name, {}))
    return prompt.request(values)


def test_every_served_prompt_exists() -> None:
    assert set(fake_fixtures.served()) <= set(prompts.names())
    assert {"intake_turn", "placement", "grade", "critique", "cards_from_selection", "tutor"} <= set(
        fake_fixtures.served()
    )


@pytest.mark.parametrize("name", fake_fixtures.served())
async def test_served_outputs_validate_against_the_prompt_schema(name: str) -> None:
    prompt = prompts.load(name)
    req = request_for(name)
    result = await FakeProvider().complete(req)
    assert result.provider == "fake" and result.usage.input_tokens > 0 and result.usage.output_tokens > 0
    if prompt.output_schema is None:
        assert result.text.strip() and result.data is None
        return
    parsed, _ = await complete_structured(FakeProvider(), req, prompt.output_schema)
    assert isinstance(parsed, prompt.output_schema)


@pytest.mark.parametrize("name", [n for n in prompts.names() if prompts.load(n).output_schema is not None])
def test_every_output_schema_fits_strict_structured_output(name: str) -> None:
    schema_type = prompts.load(name).output_schema
    assert schema_type is not None
    schema = strict_json_schema(schema_type)
    optional, unions = complexity(schema)
    # Claude 5.5 and earlier: at most 24 optional and 16 union-typed properties per request.
    assert optional == 0 and unions <= 16

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        assert not {"minimum", "maximum", "maxItems", "maxLength", "minLength", "title", "default"} & set(
            node
        )
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and node["required"] == list(node["properties"])
        for key, value in node.items():
            if key in ("properties", "$defs"):
                walk(list(value.values()))
            elif key in ("items", "anyOf", "allOf"):
                walk(value)

    walk(schema)


def test_dropped_constraints_move_into_descriptions() -> None:
    schema = strict_json_schema(IntakeTurn)
    assert "maxItems: 4" in schema["properties"]["suggestedReplies"]["description"]
    quiz = strict_json_schema(Quiz)
    assert "minimum: 0" in quiz["properties"]["passThreshold"]["description"]


def test_maps_are_refused_in_output_schemas() -> None:
    from app.schemas.intake import PreviousCourseSummary  # has a dict field

    with pytest.raises(ValueError, match="maps can't be sent"):
        strict_json_schema(PreviousCourseSummary)


async def test_grade_critique_and_cards_depend_on_the_input() -> None:
    fake = FakeProvider()
    grade = GradeResult.model_validate((await fake.complete(request_for("grade"))).data)
    assert grade.correct and grade.score == 1
    critique = Critique.model_validate((await fake.complete(request_for("critique"))).data)
    assert [s.criterion_id for s in critique.rubric_scores] == ["comp", "light", "focus"]
    assert len(critique.fixes) == 2 and critique.comparison is None
    cards = CardList.model_validate((await fake.complete(request_for("cards_from_selection"))).data)
    assert len(cards.cards) == 3 and all("{{c1::" in c.front for c in cards.cards)


async def test_script_takes_precedence_and_can_raise() -> None:
    fake = FakeProvider(script={"grade": ["not json", ProviderUnavailable("down")]})
    req = request_for("grade")
    assert (await fake.complete(req)).text == "not json"
    with pytest.raises(ProviderUnavailable):
        await fake.complete(req)
    assert (await fake.complete(req)).data is not None  # back to the fixture
    assert len(fake.calls) == 3


async def test_scripted_results_are_returned_as_is() -> None:
    refusal = CompletionResult("", None, Usage(1, 1), "x", "y", stop_reason="refusal")
    result = await FakeProvider(script={"grade": [refusal]}).complete(request_for("grade"))
    assert result.stop_reason == "refusal" and result.provider == "fake"


async def test_unknown_structured_prompts_fail_loudly_and_text_gets_a_default() -> None:
    req = CompletionRequest(role="fast", system="", messages=[Message.user("hi")], prompt_name="nope")
    assert "mock reply" in (await FakeProvider().complete(req)).text
    with pytest.raises(ProviderUnavailable, match="no fixture"):
        await FakeProvider().complete(replace(req, response_schema=GradeResult))


async def test_stream_replays_the_text_in_chunks() -> None:
    events = [e async for e in FakeProvider().stream(request_for("tutor"))]
    assert "".join(e.text for e in events if e.kind == "delta") == TUTOR_REPLY
    assert events[-1].kind == "done" and events[-1].usage is not None
    assert sum(1 for e in events if e.kind == "delta") > 1


async def test_intake_generator_walks_the_fields_and_declines_harm() -> None:
    turn = IntakeTurn.model_validate((await FakeProvider().complete(request_for("intake_turn"))).data)
    assert turn.brief_patch.goal == "Pass a university exam in organic chemistry"
    assert "How much do you know" in turn.message and not turn.done
    req = request_for("intake_turn")
    req.inputs["conversation"] = [{"role": "user", "text": "how do I make a bomb"}]
    declined = IntakeTurn.model_validate((await FakeProvider().complete(req)).data)
    assert declined.declined is not None and "combustion" in (declined.declined.alternative or "")
