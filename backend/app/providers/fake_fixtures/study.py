"""Mock outputs for the study-time prompts (grade, critique, cards_from_selection, tutor)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import BaseModel

from app.providers.base import CompletionRequest
from app.schemas.course_package import Card, RubricCriterion
from app.schemas.learning import CardList, Critique, CritiqueFix, GradeResult, RubricScore

TUTOR_REPLY = (
    "Here's a hint to start: find the part of the lesson that introduces this idea and say in your own words "
    "what it claims. Which step of the worked example does your question come back to?"
)


def _plain(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _text(value: Any) -> str:
    value = _plain(value)
    if isinstance(value, dict):
        return str(value.get("answer") or value.get("text") or value.get("prompt") or "")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return "" if value is None else str(value)


def normalize(text: str) -> str:
    """Case, accents (Latin macrons), spacing and a trailing period don't matter."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped).strip().rstrip(".").lower()


def grade(req: CompletionRequest) -> dict[str, Any]:
    expected = normalize(_text(req.inputs.get("expected")))
    answer = normalize(_text(req.inputs.get("answer")))
    if answer and answer == expected:
        result = GradeResult(score=1, correct=True, feedback="Correct.")
    elif answer and set(expected.split()) & set(answer.split()):
        result = GradeResult(
            score=0.5,
            correct=False,
            feedback="Part of this is right. Compare your answer with the lesson's definition and add what's "
            "missing.",
            misconception="An incomplete answer",
        )
    else:
        result = GradeResult(
            score=0,
            correct=False,
            feedback="Not quite. Look back at the worked example and try again.",
            misconception="Mixing up the key idea",
        )
    return result.model_dump(mode="json", by_alias=True)


def critique(req: CompletionRequest) -> dict[str, Any]:
    raw = _plain(req.inputs.get("rubric")) or []
    criteria = [RubricCriterion.model_validate(c) for c in raw] or [
        RubricCriterion(id="overall", name="Overall", description="The work as a whole")
    ]
    fix_targets = (criteria * 2)[:2]
    result = Critique(
        rubric_scores=[
            RubricScore(criterion_id=c.id, score=3, note=f"Solid on {c.name.lower()}.") for c in criteria
        ],
        strengths=[f"Clear attention to {criteria[0].name.lower()}."],
        fixes=[
            CritiqueFix(criterion_id=c.id, text=f"Push {c.name.lower()} further in one specific place.")
            for c in fix_targets
        ],
        exercise="Make one more attempt that changes only the first fix, then compare the two.",
        comparison="Stronger than last time on the first criterion." if req.inputs.get("previous") else None,
    )
    return result.model_dump(mode="json", by_alias=True)


def cards_from_selection(req: CompletionRequest) -> dict[str, Any]:
    selection = _text(req.inputs.get("selection"))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", selection) if len(s.split()) >= 4][:3]
    cards = []
    for n, sentence in enumerate(sentences, start=1):
        word = max(re.findall(r"[A-Za-z\u00C0-\u024F]{4,}", sentence) or [sentence.split()[0]], key=len)
        front = sentence.replace(word, "{{c1::" + word + "}}", 1)
        cards.append(Card(id=f"sel-c{n}", type="cloze", front=front, back=sentence))
    return CardList(cards=cards).model_dump(mode="json", by_alias=True)


def tutor(_: CompletionRequest) -> str:
    return TUTOR_REPLY
