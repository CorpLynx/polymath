"""The course package: the JSON the backend returns and the app imports (the shared contract).

`python -m app.contract write` turns these models into `shared/course.schema.json`. The iOS `Codable`
types in PolymathCore mirror them field for field.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.schemas.base import APIModel

SCHEMA_VERSION: Literal[1] = 1

Level = Literal["beginner", "intermediate", "advanced"]
BloomLevel = Literal["remember", "understand", "apply", "analyze", "evaluate", "create"]
LessonKind = Literal["read", "watch", "practice", "project", "critique"]
QuestionType = Literal["mcq", "multiSelect", "shortAnswer", "ordering", "workedProblem"]
Difficulty = Literal["easy", "medium", "hard"]
QuizKind = Literal["placement", "lesson", "gate"]
CardType = Literal["basic", "cloze", "typed", "image"]
SourceKind = Literal["textbook", "book", "article", "video", "paper", "course", "userFile", "simulation"]
SourceProvider = Literal[
    "openstax",
    "libretexts",
    "openlibrary",
    "gutenberg",
    "arxiv",
    "youtube",
    "web",
    "user",
    "phet",
    "mitocw",
    "perseus",
    "wikipedia",
    "googlebooks",
]
SourceAccess = Literal["freeFullText", "borrow", "buy", "userOwned"]
ContentStatus = Literal["ready", "pending"]


class Objective(APIModel):
    id: str
    text: str
    bloom_level: BloomLevel


class SourceRef(APIModel):
    source_id: str
    locator: str = ""  # chapter, page range or video timestamps


class QuizQuestion(APIModel):
    id: str
    type: QuestionType
    prompt: str
    options: list[str] | None = None
    # One string for mcq, shortAnswer and workedProblem; a list for multiSelect and ordering.
    answer: str | list[str]
    explanation: str
    objective_id: str
    difficulty: Difficulty = "medium"


class Quiz(APIModel):
    id: str
    kind: QuizKind
    pass_threshold: float = Field(default=0.8, ge=0, le=1)
    # Gate quizzes draw this many questions from the pool; None means every question.
    question_count: int | None = None
    questions: list[QuizQuestion]


class Card(APIModel):
    id: str
    type: CardType
    front: str
    back: str
    tags: list[str] = []
    image_url: str | None = None


class RubricCriterion(APIModel):
    id: str
    name: str
    description: str
    objective_id: str | None = None


class Lesson(APIModel):
    id: str
    kind: LessonKind
    title: str
    est_minutes: int = Field(ge=1)
    objective_ids: list[str] = []
    body_markdown: str | None = None
    is_ai_written: bool = Field(default=True, alias="isAIWritten")  # spec name, not isAiWritten
    source_refs: list[SourceRef] = []
    quiz: Quiz | None = None
    cards: list[Card] = []
    rubric: list[RubricCriterion] | None = None


class Module(APIModel):
    id: str
    order: int = Field(ge=1)
    title: str
    summary: str
    objectives: list[Objective]
    lessons: list[Lesson]
    gate_quiz: Quiz | None = None
    content_status: ContentStatus


class Source(APIModel):
    id: str
    kind: SourceKind
    title: str
    authors: list[str] = []
    url: str | None = None
    provider: SourceProvider
    access: SourceAccess
    license: str | None = None
    sections: list[str] = []
    # Locator as used in sourceRefs and citations (for example "§2.3") -> URL of that part of the source.
    section_urls: dict[str, str] = {}
    ai_summary: str = ""
    is_core: bool = False


class CourseInfo(APIModel):
    title: str
    subject: str
    goal: str
    level: Level
    daily_minutes: int = Field(ge=1)
    estimated_hours: float = Field(gt=0)
    symbol_name: str
    accent_hue: float = Field(ge=0, le=1)
    language: str = "en"


class PlacementResult(APIModel):
    score: float = Field(ge=0, le=1)
    known_objective_ids: list[str] = []


class RejectedSource(APIModel):
    title: str
    url: str | None = None
    reason: str


class TokenUsage(APIModel):
    input: int = Field(default=0, alias="in")
    output: int = Field(default=0, alias="out")


class StageRecord(APIModel):
    """Which prompt version and model produced a stage's output, for debugging and quality tracking."""

    stage: str
    prompt_version: str
    provider: str
    model: str


class BuildReport(APIModel):
    warnings: list[str] = []
    rejected_sources: list[RejectedSource] = []
    tokens: TokenUsage = TokenUsage()
    stages: list[StageRecord] = []


class CoursePackage(APIModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    course: CourseInfo
    modules: list[Module]
    sources: list[Source]
    placement: PlacementResult | None = None
    build_report: BuildReport = BuildReport()
