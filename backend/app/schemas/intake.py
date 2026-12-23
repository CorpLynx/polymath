"""The brief and the intake conversation that produces it (POST /v1/intake/turn, POST /v1/placement)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from app.schemas.base import APIModel
from app.schemas.course_package import Level, PlacementResult

Format = Literal["read", "watch", "practice", "project"]
BookBudget = Literal["free_only", "some", "any"]


class ObjectiveMastery(APIModel):
    objective_id: str
    text: str
    mastery: float = Field(ge=0, le=1)


class PreviousCourseSummary(APIModel):
    """Set by Level up: what the learner did in the course before this one. No notes or answers."""

    title: str
    level: Level
    objectives: list[ObjectiveMastery] = []
    weak_objective_ids: list[str] = []
    core_text_title: str | None = None
    chapters_covered: list[str] = []
    critique_scores: dict[str, list[float]] = {}


class Brief(APIModel):
    topic: str = Field(min_length=1)
    scope: str  # what is in and out
    goal: str  # the learner's end goal, in their words
    reason: str | None = None
    level: Level
    prior_knowledge: list[str] = []
    placement: PlacementResult | None = None
    daily_minutes: int = Field(ge=5, le=240)
    target_date: date | None = None
    formats: list[Format] = Field(min_length=1)
    book_budget: BookBudget = "free_only"
    language: str = "en"
    notes: str | None = None
    previous_course: PreviousCourseSummary | None = None


class BriefDraft(APIModel):
    """A brief while the intake chat is still filling it in: every field optional."""

    topic: str | None = None
    scope: str | None = None
    goal: str | None = None
    reason: str | None = None
    level: Level | None = None
    prior_knowledge: list[str] | None = None
    daily_minutes: int | None = None
    target_date: date | None = None
    formats: list[Format] | None = None
    book_budget: BookBudget | None = None
    language: str | None = None
    notes: str | None = None

    def merged(self, patch: BriefDraft) -> BriefDraft:
        """This draft with every field the patch sets replaced."""
        return self.model_copy(update=patch.model_dump(exclude_none=True, by_alias=False))

    def missing(self) -> list[str]:
        """Required brief fields still unanswered, in the order the intake should ask."""
        order = ["topic", "goal", "level", "daily_minutes", "formats", "scope"]
        return [f for f in order if getattr(self, f) in (None, [], "")]


class ChatMessage(APIModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class IntakeRequest(APIModel):
    """The app sends the whole conversation so far and the current draft; the server keeps no state."""

    messages: list[ChatMessage] = Field(max_length=40)
    brief: BriefDraft = BriefDraft()
    provider: str | None = None


class Declined(APIModel):
    """Why a course can't be built, and a safe related course where one exists."""

    reason: str
    alternative: str | None = None


class IntakeTurn(APIModel):
    message: str
    suggested_replies: list[str] = Field(default=[], max_length=4)
    brief_patch: BriefDraft = BriefDraft()
    done: bool = False
    offer_placement: bool = False
    # Set by the model when the course's purpose is harmful. POST /v1/intake/turn turns it into a
    # `topic_declined` problem, so the app never receives a turn with it set.
    declined: Declined | None = None


class PlacementRequest(APIModel):
    brief: BriefDraft
    provider: str | None = None
