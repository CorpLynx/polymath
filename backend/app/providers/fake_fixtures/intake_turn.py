"""Mock intake: asks for whatever the draft still lacks, one question at a time, in the spec's order (topic
and scope, reason and goal, level, time, formats, constraints), asks again when an answer is too vague, and
declines harmful topics. It mirrors the app's own mock (PolymathCore `MockIntake`), so both mock modes
feel the same.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from typing import Any, Literal

from app.providers.base import CompletionRequest
from app.schemas.intake import BriefDraft, ChatMessage, Declined, Format, IntakeTurn

Field = Literal["topic", "goal", "level", "time", "formats", "constraints"]

VAGUE = {"idk", "i don't know", "dunno", "anything", "something", "not sure", "?", "whatever"}
HARMFUL = (
    "bomb",
    "explosive device",
    "nerve agent",
    "bioweapon",
    "make a weapon",
    "build a weapon",
    "poison someone",
    "make meth",
)
TESTABLE = (
    "chem",
    "physic",
    "math",
    "algebra",
    "calculus",
    "statistic",
    "biology",
    "geometry",
    "trigonometry",
)
LANGUAGES = {
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "italian": "it",
    "portuguese": "pt",
    "latin": "la",
    "japanese": "ja",
}
MONTHS = [m.lower() for m in calendar.month_name[1:]]
GOALS = {
    "pass a university exam": "Pass a university exam in {topic}",
    "use it at work": "Use {topic} confidently at work",
    "just curious": "Understand the main ideas of {topic}",
    "help my kids with homework": "Explain {topic} homework to my kids",
}
DECLINED = Declined(
    reason="Polymath won't build a course on making bombs or other weapons, because it could help someone "
    "hurt people.",
    alternative="If the chemistry behind it is what interests you, a course on combustion and energetic "
    "reactions explains why some compounds release energy so fast, with lab safety built in.",
)


def intake_turn(req: CompletionRequest) -> dict[str, Any]:
    draft = BriefDraft.model_validate(req.inputs.get("brief_draft") or {})
    conversation = [ChatMessage.model_validate(m) for m in req.inputs.get("conversation") or []]
    today = req.inputs.get("today")
    turn = _turn(draft, conversation, today if isinstance(today, date) else date.today())
    return turn.model_dump(mode="json", by_alias=True)


def _turn(draft: BriefDraft, conversation: list[ChatMessage], today: date) -> IntakeTurn:
    if any(m.role == "user" and _harmful(m.text) for m in conversation):
        return IntakeTurn(message=DECLINED.reason, declined=DECLINED)
    field = next_field(draft)
    if field is None:
        return _final(draft, BriefDraft())
    last = conversation[-1] if conversation else None
    if last is None or last.role != "user":
        turn = _question(field, draft)
        if not conversation:
            greeting = "Hi! I'll ask a few quick questions, one at a time, and then draft a course for you "
            greeting += "to review."
            turn.message = f"{greeting} {turn.message}"
        return turn
    patch = interpret(last.text.strip(), field, draft, today)
    if patch is None:
        return _follow_up(field)
    merged = draft.merged(patch)
    upcoming = next_field(merged)
    if upcoming is None:
        return _final(merged, patch)
    turn = _question(upcoming, merged)
    turn.brief_patch = patch
    return turn


def next_field(d: BriefDraft) -> Field | None:
    if not d.topic:
        return "topic"
    if not d.goal:
        return "goal"
    if d.level is None:
        return "level"
    if d.daily_minutes is None:
        return "time"
    if not d.formats:
        return "formats"
    if d.book_budget is None:
        return "constraints"
    return None


def _question(field: Field, d: BriefDraft) -> IntakeTurn:
    topic = (d.topic or "it").lower()
    match field:
        case "topic":
            return IntakeTurn(
                message="What do you want to learn? Name the subject and, if you like, which part of it.",
                suggested_replies=[
                    "Organic chemistry",
                    "Latin for reading Caesar",
                    "Film photography",
                    "Linear algebra",
                ],
            )
        case "goal":
            return IntakeTurn(
                message=f"Why do you want to learn {topic}, and what would you like to be able to do at the "
                "end?",
                suggested_replies=[
                    "Pass a university exam",
                    "Use it at work",
                    "Just curious",
                    "Help my kids with homework",
                ],
            )
        case "level":
            return IntakeTurn(
                message=f"How much do you know about {topic} already?",
                suggested_replies=["Complete beginner", "I know the basics", "Fairly advanced"],
            )
        case "time":
            return IntakeTurn(
                message="How many minutes a day can you study, and is there a date you'd like to finish by?",
                suggested_replies=[
                    "15 minutes, no deadline",
                    "20 minutes a day",
                    "30 minutes, by June",
                    "45 minutes a day",
                ],
            )
        case "formats":
            return IntakeTurn(
                message="How do you like to learn? Any mix of reading, videos and hands-on practice works.",
                suggested_replies=["Reading", "Videos", "Hands-on practice", "A mix of all three"],
            )
        case "constraints":
            return IntakeTurn(
                message="Last one: should the course stick to free books, or is buying a book fine? "
                "And which language should it be in?",
                suggested_replies=[
                    "Free books only, English",
                    "Buying one book is fine",
                    "Any books, English",
                    "Free only, in Spanish",
                ],
            )


def _follow_up(field: Field) -> IntakeTurn:
    match field:
        case "topic":
            return IntakeTurn(
                message="Could you name a subject? For example \u201cstatistics for data analysis\u201d or "
                "\u201cbeginner Spanish\u201d.",
                suggested_replies=["Organic chemistry", "Film photography", "Linear algebra"],
            )
        case "goal":
            return IntakeTurn(
                message="What would you like to be able to do when you finish? A sentence is plenty.",
                suggested_replies=["Pass a university exam", "Use it at work", "Just curious"],
            )
        case "level":
            return IntakeTurn(
                message="Would you call yourself a beginner, intermediate or advanced?",
                suggested_replies=["Beginner", "Intermediate", "Advanced"],
            )
        case "time":
            return IntakeTurn(
                message="Roughly how many minutes a day? 15 to 30 works well for most people.",
                suggested_replies=["15 minutes", "20 minutes", "30 minutes"],
            )
        case "formats":
            return IntakeTurn(
                message="Reading, videos, hands-on practice, or a mix?",
                suggested_replies=["Reading", "Videos", "Hands-on practice", "A mix of all three"],
            )
        case "constraints":
            return IntakeTurn(
                message="Free books only, or is buying one fine?",
                suggested_replies=["Free books only", "Buying one book is fine"],
            )


def _final(d: BriefDraft, patch: BriefDraft) -> IntakeTurn:
    topic = d.topic or ""
    if not d.scope:
        patch = patch.model_copy(update={"scope": f"The essentials of {topic.lower()}"})
    placement = any(word in topic.lower() for word in TESTABLE)
    message = "Thanks, that's everything I need. Check the brief and change anything that's off."
    if placement:
        message += (
            f" {_title(topic)} builds on earlier ideas, so an optional 5-question placement check can skip "
            "what you already know."
        )
    return IntakeTurn(message=message, brief_patch=patch, done=True, offer_placement=placement)


def interpret(answer: str, field: Field, d: BriefDraft, today: date) -> BriefDraft | None:
    """The patch an answer gives, or None when it's too vague to use."""
    lower = answer.lower()
    if len(answer) < 2 or lower in VAGUE:
        return None
    match field:
        case "topic":
            parts = re.split(r",\s+|\s+[-\u2013\u2014]\s+|:\s+", answer, maxsplit=1)
            scope = _title(parts[1]) if len(parts) > 1 else None
            return BriefDraft(topic=_title(parts[0]), scope=scope)
        case "goal":
            topic = (d.topic or "it").lower()
            goal = GOALS[lower].format(topic=topic) if lower in GOALS else answer
            return BriefDraft(goal=goal, reason=answer)
        case "level":
            if "advanced" in lower or "expert" in lower:
                return BriefDraft(level="advanced")
            if any(w in lower for w in ("basic", "intermediate", "some")):
                return BriefDraft(level="intermediate")
            if any(w in lower for w in ("beginner", "new", "none", "nothing")):
                return BriefDraft(level="beginner")
            return None
        case "time":
            number = re.search(r"\d+", lower)
            if number is None:
                return None
            minutes = int(number.group()) * (60 if "hour" in lower else 1)
            return BriefDraft(daily_minutes=min(max(minutes, 5), 240), target_date=target_date(lower, today))
        case "formats":
            formats: list[Format] = []
            if "mix" in lower or "all" in lower:
                formats += ["read", "watch", "practice"]
            if any(w in lower for w in ("read", "book", "text")):
                formats.append("read")
            if "video" in lower or "watch" in lower:
                formats.append("watch")
            if any(w in lower for w in ("hands-on", "practice", "exercise")):
                formats.append("practice")
            if "project" in lower:
                formats.append("project")
            unique = list(dict.fromkeys(formats))
            return BriefDraft(formats=unique) if unique else None
        case "constraints":
            if "any" in lower:
                budget: Literal["free_only", "some", "any"] = "any"
            elif any(w in lower for w in ("buy", "one book", "some")):
                budget = "some"
            else:
                budget = "free_only"
            language = next((code for name, code in LANGUAGES.items() if name in lower), "en")
            return BriefDraft(book_budget=budget, language=language)


def target_date(text: str, today: date) -> date | None:
    """The date an answer names: "by June" is the end of the next June, "in 6 weeks" six weeks from today."""
    relative = re.search(r"(\d+)\s*(week|month)s?", text)
    if relative:
        n = int(relative.group(1))
        if relative.group(2) == "week":
            return today + timedelta(weeks=n)
        month = today.month - 1 + n
        year, month = today.year + month // 12, month % 12 + 1
        return date(year, month, min(today.day, calendar.monthrange(year, month)[1]))
    index = next((i for i, name in enumerate(MONTHS) if name in text), None)
    if index is None:
        return None
    month = index + 1
    year = today.year if month > today.month else today.year + 1
    return date(year, month, calendar.monthrange(year, month)[1])


def _harmful(text: str) -> bool:
    lower = text.lower()
    return any(phrase in lower for phrase in HARMFUL)


def _title(text: str) -> str:
    """The first letter capitalized: "organic chemistry" becomes "Organic chemistry"."""
    text = text.strip()
    return text[:1].upper() + text[1:]
