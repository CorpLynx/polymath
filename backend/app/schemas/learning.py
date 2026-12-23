"""Model outputs for study-time calls: grading answers, critiquing work and making cards from a selection."""

from __future__ import annotations

from pydantic import Field

from app.schemas.base import APIModel
from app.schemas.course_package import Card


class GradeResult(APIModel):
    """POST /v1/grade: a short or worked answer graded against the expected one."""

    score: float = Field(ge=0, le=1)  # partial credit allowed
    correct: bool
    feedback: str  # two sentences or fewer
    misconception: str | None = None  # the likely misunderstanding behind a wrong answer


class RubricScore(APIModel):
    criterion_id: str
    score: int = Field(ge=1, le=4)
    note: str  # why, pointing at the work


class CritiqueFix(APIModel):
    criterion_id: str  # every fix is tied to a rubric criterion
    text: str


class Critique(APIModel):
    """POST /v1/critique. Scores are a list, since structured output can't carry maps."""

    rubric_scores: list[RubricScore]
    strengths: list[str] = Field(min_length=1)
    fixes: list[CritiqueFix] = Field(min_length=2, max_length=3)
    exercise: str  # one exercise for the next attempt
    comparison: str | None = None  # with the previous submission, when there was one

    def scores_by_criterion(self) -> dict[str, int]:
        return {s.criterion_id: s.score for s in self.rubric_scores}


class CardList(APIModel):
    """POST /v1/cards: cards made from a text selection (the spec's `Card[]`, wrapped in an object)."""

    cards: list[Card] = Field(max_length=5)
