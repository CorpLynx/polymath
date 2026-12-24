"""The eval harness's model-graded rubric for a course's sample lesson (python -m app.eval run --rubric)."""

from __future__ import annotations

from pydantic import Field

from app.schemas.base import APIModel


class EvalRubric(APIModel):
    accuracy: int = Field(ge=1, le=5)  # facts and worked examples are correct and agree with the sources
    level_fit: int = Field(ge=1, le=5)  # vocabulary, pace and depth suit the learner's level and goal
    clarity: int = Field(ge=1, le=5)  # explanations are clear and concrete, examples come before practice
    source_quality: int = Field(ge=1, le=5)  # credible, suitable sources, cited for the major claims
    plain_style: int = Field(ge=1, le=5)  # titles, headings, objectives and prose follow prompts/_style.md
    notes: list[str] = []  # the specific problems behind any score below 5, most important first
