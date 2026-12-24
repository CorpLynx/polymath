"""The intake conversation and the placement quiz: prompt inputs, and the server-side rules applied to
whatever the model returns (the eight-question cap, a valid brief before `done`, the placement quiz's shape).
"""

from __future__ import annotations

import re
from datetime import date

from pydantic import ValidationError
from pydantic.alias_generators import to_camel

from app.pipeline import prompts
from app.providers.base import CompletionRequest
from app.schemas.course_package import Quiz, QuizQuestion
from app.schemas.intake import Brief, BriefDraft, ChatMessage, IntakeRequest, IntakeTurn, PlacementRequest

MAX_QUESTIONS = 8  # after this many assistant turns the intake ends as soon as the brief is complete
MAX_SUGGESTED_REPLIES = 4
PLACEMENT_MIN, PLACEMENT_MAX = 5, 10
I_DONT_KNOW = "I don't know"
DIFFICULTY_ORDER = {"easy": 0, "medium": 1, "hard": 2}
LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
FIELD_BY_ALIAS = {to_camel(name): name for name in Brief.model_fields}
TEXT_LIMITS = {"topic": 200, "scope": 500, "goal": 500, "reason": 500, "notes": 1000}

WRAP_UP = "Thanks, that's everything I need. Check the brief and change anything that's off."
# The opening question. It's the same for everyone, so no model writes it: the app shows it locally, and a
# request without any learner message gets it from here (no call, no tokens).
GREETING = "What do you want to learn? Name the subject and, if you like, which part of it."
GREETING_REPLIES = ["Organic chemistry", "Latin for reading Caesar", "Film photography", "Linear algebra"]
# Asked by the server when the model ends the interview with a required field still missing or invalid.
QUESTIONS: dict[str, tuple[str, list[str]]] = {
    "topic": ("What do you want to learn? Name the subject and, if you like, which part of it.", []),
    "goal": (
        "What would you like to be able to do when you finish? A sentence is plenty.",
        ["Pass an exam", "Use it at work", "Just curious"],
    ),
    "level": (
        "How much do you know about it already?",
        ["Complete beginner", "I know the basics", "Fairly advanced"],
    ),
    "daily_minutes": (
        "How many minutes a day can you study, and is there a date you'd like to finish by?",
        ["15 minutes, no deadline", "20 minutes a day", "30 minutes a day"],
    ),
    "formats": (
        "How do you like to learn? Any mix of reading, videos and hands-on practice works.",
        ["Reading", "Videos", "Hands-on practice", "A mix of all three"],
    ),
    "scope": ("Which parts of the subject should the course cover, and is there anything to leave out?", []),
}


def questions_asked(messages: list[ChatMessage]) -> int:
    return sum(1 for m in messages if m.role == "assistant")


def intake_request(req: IntakeRequest, today: date) -> CompletionRequest:
    draft = req.brief
    missing = ", ".join(to_camel(field) for field in draft.missing()) or "none"
    return prompts.load("intake_turn").request(
        {
            "today": today,
            "questions_asked": questions_asked(req.messages),
            "missing": missing,
            "level": draft.level or "not known yet",
            "goal": draft.goal or "not known yet",
            "brief_draft": draft,
            "conversation": [m.model_dump(mode="json") for m in req.messages],
        }
    )


def clean_patch(patch: BriefDraft) -> BriefDraft:
    """The model's patch with text trimmed and capped, minutes clamped to 5-240, and nonsense dropped."""
    values = patch.model_dump(by_alias=False)
    for field, limit in TEXT_LIMITS.items():
        text = (values.get(field) or "").strip()
        values[field] = text[:limit] or None
    if values.get("daily_minutes") is not None:
        values["daily_minutes"] = min(max(int(values["daily_minutes"]), 5), 240)
    if values.get("formats") is not None:
        values["formats"] = list(dict.fromkeys(values["formats"])) or None
    if values.get("prior_knowledge") is not None:
        items = [item.strip()[:200] for item in values["prior_knowledge"] if item.strip()]
        values["prior_knowledge"] = items[:20] or None
    language = (values.get("language") or "").strip()
    values["language"] = language if LANGUAGE.match(language) else None
    return BriefDraft.model_validate(values)


def brief_problems(draft: BriefDraft) -> list[str]:
    """Required fields still missing or invalid, in the order the intake asks for them."""
    missing = draft.missing()
    if missing:
        return missing
    try:
        Brief.model_validate(draft.model_dump(exclude_none=True, by_alias=False))
    except ValidationError as exc:
        fields = [FIELD_BY_ALIAS.get(str(e["loc"][0]), str(e["loc"][0])) for e in exc.errors() if e["loc"]]
        return list(dict.fromkeys(fields))
    return []


def finish_turn(req: IntakeRequest, turn: IntakeTurn) -> IntakeTurn:
    """Server-side rules on top of the model's turn. The returned turn never has `declined` set."""
    patch = clean_patch(turn.brief_patch)
    merged = req.brief.merged(patch)
    asked = questions_asked(req.messages)
    message = turn.message.strip()
    replies = [r.strip()[:80] for r in turn.suggested_replies if r.strip()]
    replies = list(dict.fromkeys(replies))[:MAX_SUGGESTED_REPLIES]
    done = turn.done
    forced = not done and asked >= MAX_QUESTIONS

    if done or forced:
        if not merged.scope and merged.topic:
            patch = patch.model_copy(update={"scope": f"The essentials of {merged.topic.lower()}"})
            merged = req.brief.merged(patch)
        problems = brief_problems(merged)
        if not problems:
            done = True
            if forced:
                message, replies = WRAP_UP, []
        elif done:
            # The model ended the interview too early: ask for the first thing still missing instead.
            done = False
            message, replies = QUESTIONS.get(problems[0], QUESTIONS["topic"])
            replies = list(replies)
    if not message:
        message = WRAP_UP if done else QUESTIONS[(brief_problems(merged) or ["topic"])[0]][0]
    return IntakeTurn(
        message=message,
        suggested_replies=[] if done else replies,
        brief_patch=patch,
        done=done,
        offer_placement=done and turn.offer_placement,
    )


def placement_request(req: PlacementRequest) -> CompletionRequest:
    brief = req.brief
    return prompts.load("placement").request(
        {"level": brief.level or "not stated", "goal": brief.goal or "not stated", "brief": brief}
    )


def _is_i_dont_know(option: str) -> bool:
    return option.strip().lower().replace("\u2019", "'").rstrip(".") in {"i don't know", "i do not know"}


def placement_problems(quiz: Quiz) -> list[str]:
    """What the model must fix (sent back in the one repair call)."""
    problems: list[str] = []
    if not PLACEMENT_MIN <= len(quiz.questions) <= PLACEMENT_MAX:
        problems.append(
            f"the quiz needs {PLACEMENT_MIN} to {PLACEMENT_MAX} questions, not {len(quiz.questions)}"
        )
    for i, q in enumerate(quiz.questions, start=1):
        if not q.objective_id.strip():
            problems.append(f"question {i} needs an objectiveId")
        if q.type in ("mcq", "multiSelect"):
            options = [o for o in q.options or [] if not _is_i_dont_know(o)]
            answers = [q.answer] if isinstance(q.answer, str) else q.answer
            if len(options) < 2:
                problems.append(f'question {i} needs at least two real options besides "{I_DONT_KNOW}"')
            if any(_is_i_dont_know(a) for a in answers):
                problems.append(f'question {i}: the answer can\'t be "{I_DONT_KNOW}"')
            elif any(a not in options for a in answers):
                problems.append(f"question {i}: the answer must be the exact text of one of its options")
    return problems


def finish_placement(quiz: Quiz) -> Quiz:
    """Kind "placement", easy to hard, stable ids, and "I don't know" last on every choice question."""
    ordered = sorted(quiz.questions, key=lambda q: DIFFICULTY_ORDER[q.difficulty])
    questions: list[QuizQuestion] = []
    for n, q in enumerate(ordered, start=1):
        update: dict[str, object] = {"id": f"placement-q{n}"}
        if q.type in ("mcq", "multiSelect"):
            options = [o for o in q.options or [] if not _is_i_dont_know(o)]
            update["options"] = [*options, I_DONT_KNOW]
        questions.append(q.model_copy(update=update))
    return quiz.model_copy(
        update={"id": "placement", "kind": "placement", "question_count": None, "questions": questions}
    )
