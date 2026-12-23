"""Stage 1, brief: normalize the brief, pick the subject archetype and work out the time available.

The archetype comes from keywords in the topic, scope and goal (no model call): it only sets the default
lesson mix and special handling, and the outline stage may adjust the mix. Anything unrecognized is treated as
a conceptual subject, the read-heavy default.
"""

from __future__ import annotations

import re
from typing import Literal

from app.pipeline.context import BuildContext, StageResult
from app.schemas.base import APIModel
from app.schemas.intake import Brief

Archetype = Literal["conceptual_science", "language", "technical", "visual_craft", "writing_craft"]

ARCHETYPE_NAMES: dict[Archetype, str] = {
    "conceptual_science": "Conceptual science",
    "language": "Language",
    "technical": "Technical and mathematical",
    "visual_craft": "Visual craft",
    "writing_craft": "Writing craft",
}

# Default lesson mix per archetype (docs/spec/12-course-builder-pipeline.md), in percent.
LESSON_MIX: dict[Archetype, dict[str, int]] = {
    "conceptual_science": {"read": 50, "practice": 30, "watch": 20},
    "language": {"read": 40, "practice": 50, "watch": 10},
    "technical": {"read": 40, "practice": 40, "project": 20},
    "visual_craft": {"watch": 30, "project": 40, "critique": 20, "read": 10},
    "writing_craft": {"read": 40, "project": 30, "critique": 30},
}

SPECIAL_HANDLING: dict[Archetype, str] = {
    "conceptual_science": "worked problems with units, chemistry notation, links to interactive "
    "simulations; home experiments only when clearly safe",
    "language": "vocabulary cards ranked by frequency, morphology drills with typed answers, graded "
    "readings that progress to real texts",
    "technical": "prerequisite modules where needed, step-by-step derivations, optional coding projects",
    "visual_craft": "an assignment per module with a critique lesson; studying master works",
    "writing_craft": "reading public domain and linked works, imitation and form exercises, critique of "
    "drafts",
}

# Checked in this order; the first archetype with a matching word wins.
KEYWORDS: list[tuple[Archetype, tuple[str, ...]]] = [
    (
        "language",
        (
            "latin",
            "ancient greek",
            "greek language",
            "spanish",
            "french",
            "german",
            "italian",
            "portuguese",
            "japanese",
            "chinese",
            "mandarin",
            "cantonese",
            "korean",
            "russian",
            "arabic",
            "hebrew",
            "hindi",
            "swahili",
            "dutch",
            "swedish",
            "norwegian",
            "polish",
            "turkish",
            "vietnamese",
            "sanskrit",
            "grammar",
            "vocabulary",
            "conjugation",  # not "language": "a programming language"
        ),
    ),
    (
        "writing_craft",
        (
            "poetry",
            "poem",
            "poems",
            "fiction",
            "creative writing",
            "short story",
            "short stories",
            "novel",
            "screenwriting",
            "screenplay",
            "memoir",
            "essay writing",
            "playwriting",
            "songwriting",
            "prose",
        ),
    ),
    (
        "visual_craft",
        (
            "photography",
            "photograph",
            "painting",
            "paint",
            "watercolor",
            "watercolour",
            "oil painting",
            "drawing",
            "sketching",
            "illustration",
            "sculpture",
            "ceramics",
            "pottery",
            "calligraphy",
            "graphic design",
            "printmaking",
            "cinematography",
            "filmmaking",
        ),
    ),
    (
        "technical",
        (
            "cryptography",
            "quantum computing",
            "quantum information",
            "algorithm",
            "algorithms",
            "programming",
            "coding",
            "software",
            "python",
            "javascript",
            "rust",
            "computer science",
            "machine learning",
            "deep learning",
            "data science",
            "statistics",
            "probability",
            "calculus",
            "linear algebra",
            "algebra",
            "geometry",
            "mathematics",
            "math",
            "maths",
            "engineering",
            "electronics",
            "networking",
            "cybersecurity",
            "security",
        ),
    ),
]


class BriefOutput(APIModel):
    brief: Brief
    archetype: Archetype
    lesson_mix: str  # "read 50%, practice 30%, watch 20%", as the prompts take it
    special_handling: str
    days_available: int | None = None  # until the target date, counting today
    minutes_available: int | None = None


def classify(brief: Brief) -> Archetype:
    text = " ".join([brief.topic, brief.scope, brief.goal]).lower()
    for archetype, words in KEYWORDS:
        if any(re.search(rf"\b{re.escape(word)}\b", text) for word in words):
            return archetype
    return "conceptual_science"


def describe_mix(archetype: Archetype) -> str:
    return ", ".join(f"{kind} {share}%" for kind, share in LESSON_MIX[archetype].items())


def normalize(brief: Brief) -> Brief:
    seen: set[str] = set()
    prior: list[str] = []
    for item in (p.strip() for p in brief.prior_knowledge):
        if item and item.lower() not in seen:
            seen.add(item.lower())
            prior.append(item)
    return brief.model_copy(
        update={
            "topic": " ".join(brief.topic.split()),
            "scope": brief.scope.strip(),
            "goal": brief.goal.strip(),
            "prior_knowledge": prior,
            "formats": list(dict.fromkeys(brief.formats)),
        }
    )


async def run(ctx: BuildContext) -> StageResult:
    brief = normalize(ctx.brief)
    archetype = classify(brief)
    days = minutes = None
    if brief.target_date is not None:
        days = max((brief.target_date - ctx.today).days + 1, 1)
        minutes = days * brief.daily_minutes
    output = BriefOutput(
        brief=brief,
        archetype=archetype,
        lesson_mix=describe_mix(archetype),
        special_handling=SPECIAL_HANDLING[archetype],
        days_available=days,
        minutes_available=minutes,
    )
    return StageResult(output.model_dump(mode="json", by_alias=True), message=ARCHETYPE_NAMES[archetype])
