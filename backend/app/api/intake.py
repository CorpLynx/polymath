"""POST /v1/intake/turn and POST /v1/placement: the builder conversation and the optional placement quiz."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request

from app import intake, safety
from app.api.ai import provider_for, structured_call
from app.errors import ProblemError
from app.providers.base import ModelRefused
from app.ratelimit import AIRateLimited
from app.schemas.course_package import Quiz
from app.schemas.intake import Declined, IntakeRequest, IntakeTurn, PlacementRequest

router = APIRouter(prefix="/v1")

REFUSED = Declined(
    reason="Polymath can't build a course on this topic, because it could be used to cause harm."
)


def _declined(declined: Declined) -> ProblemError:
    return ProblemError("topic_declined", 422, safety.problem_detail(declined))


@router.post("/intake/turn", response_model=IntakeTurn, response_model_by_alias=True)
async def intake_turn(body: IntakeRequest, request: Request, _: AIRateLimited) -> IntakeTurn:
    """One turn of the builder conversation. The app sends the whole conversation and the current draft."""
    if (declined := safety.screen_intake(body.messages, body.brief)) is not None:
        raise _declined(declined)
    if not any(m.role == "user" for m in body.messages):
        return IntakeTurn(message=intake.GREETING, suggested_replies=list(intake.GREETING_REPLIES))
    router_ = provider_for(request, body.provider)
    req = intake.intake_request(body, date.today())
    try:
        turn = await structured_call(router_, req, IntakeTurn, usage_to=request.app.state.sessionmaker)
    except ModelRefused as exc:
        raise _declined(REFUSED) from exc
    if turn.declined is not None:
        raise _declined(turn.declined)
    return intake.finish_turn(body, turn)


@router.post("/placement", response_model=Quiz, response_model_by_alias=True)
async def placement(body: PlacementRequest, request: Request, _: AIRateLimited) -> Quiz:
    """A 5-10 question placement quiz for the brief, easy to hard, always with an "I don't know" option."""
    if not (body.brief.topic or "").strip():
        raise ProblemError(
            "invalid_brief",
            422,
            "The brief needs a topic.",
            errors=[{"loc": ["brief", "topic"], "msg": "Required"}],
        )
    if (declined := safety.screen_intake([], body.brief)) is not None:
        raise _declined(declined)
    router_ = provider_for(request, body.provider)
    try:
        quiz = await structured_call(
            router_,
            intake.placement_request(body),
            Quiz,
            check=intake.placement_problems,
            usage_to=request.app.state.sessionmaker,
        )
    except ModelRefused as exc:
        raise _declined(REFUSED) from exc
    return intake.finish_placement(quiz)
