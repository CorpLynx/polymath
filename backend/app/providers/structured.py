"""Structured output with validation: parse the reply with Pydantic, and on failure make exactly one repair
call that sends the validation errors back. A second failure raises StructuredOutputInvalid.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import replace

from pydantic import BaseModel, ValidationError

from app.providers.base import (
    CompletionRequest,
    CompletionResult,
    LLMProvider,
    Message,
    ModelRefused,
    StructuredOutputInvalid,
    Usage,
)

# Extra checks a schema can't express (answer is one of the options, cited sources exist, ...): a list of
# problems in plain words, empty when the output is fine.
type Check[M: BaseModel] = Callable[[M], Sequence[str]]

MAX_REPORTED_ERRORS = 30
# The most output the retry after a cut-off reply may ask for.
MAX_OUTPUT_TOKENS = 64_000
FENCE = re.compile(r"^```[a-zA-Z]*\s*\n(?P<body>.*)\n```\s*$", re.DOTALL)


async def complete_structured[T: BaseModel](
    provider: LLMProvider,
    req: CompletionRequest,
    schema: type[T],
    *,
    check: Check[T] | None = None,
) -> tuple[T, CompletionResult]:
    """Ask for `schema`, validate, repair once. A reply cut off at max_tokens is asked for again with twice
    the room instead (a repair would only see half an answer). The result's usage covers both calls."""
    req = replace(req, response_schema=schema)
    result = await provider.complete(req)
    usage = Usage()
    usage.add(result.usage)
    if result.stop_reason == "max_tokens":
        retry = replace(req, max_tokens=min(req.max_tokens * 2, MAX_OUTPUT_TOKENS), attempt="cutoff_retry")
        second = await provider.complete(retry)
        usage.add(second.usage)
        parsed, errors = parse_output(second, schema, check)
        if parsed is None:
            raise StructuredOutputInvalid("\n".join(errors))
        return parsed, replace(second, usage=usage)
    parsed, errors = parse_output(result, schema, check)
    if parsed is not None:
        return parsed, replace(result, usage=usage)

    repair = replace(
        req,
        messages=[
            *req.messages,
            Message.assistant(result.text.strip() or "(no output)"),
            Message.user(repair_instructions(errors)),
        ],
        attempt="repair",
        problems=problem_categories(errors),
    )
    second = await provider.complete(repair)
    usage.add(second.usage)
    parsed, errors = parse_output(second, schema, check)
    if parsed is None:
        raise StructuredOutputInvalid("\n".join(errors))
    return parsed, replace(second, usage=usage)


def parse_output[T: BaseModel](
    result: CompletionResult, schema: type[T], check: Check[T] | None = None
) -> tuple[T | None, list[str]]:
    """The validated output, or None and the problems found."""
    if result.stop_reason == "refusal":
        raise ModelRefused(f"{result.provider} refused ({result.model})")
    try:
        if result.data is not None:
            parsed = schema.model_validate(result.data)
        else:
            parsed = schema.model_validate_json(_strip_fence(result.text))
    except ValidationError as exc:
        return None, format_errors(exc)
    problems = list(check(parsed)) if check else []
    if problems:
        return None, problems[:MAX_REPORTED_ERRORS]
    return parsed, []


def format_errors(exc: ValidationError) -> list[str]:
    """`path: message` lines without the offending values (they can be long, and they're the model's own)."""
    lines = []
    for error in exc.errors(include_input=False, include_url=False)[:MAX_REPORTED_ERRORS]:
        path = ".".join(str(part) for part in error["loc"]) or "(root)"
        lines.append(f"{path}: {error['msg']}")
    return lines


MAX_PROBLEM_CATEGORIES = 10
_QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”')
_WITH_DIGIT = re.compile(r"[\w.-]*\d[\w.-]*")


def problem_categories(errors: Sequence[str]) -> tuple[str, ...]:
    """The kinds of problem a repair was for, safe to store: ids, numbers and quoted text become placeholders
    (`m1-l9: objective obj-3 isn't one of m1's objectiveIds` -> `#: objective # isn't one of #'s
    objectiveIds`). Distinct, in order, at most ten."""
    found: dict[str, None] = {}
    for error in errors:
        text = _WITH_DIGIT.sub("#", _QUOTED.sub('"…"', error))
        text = " ".join(text.split())[:120]
        if text:
            found.setdefault(text, None)
    return tuple(found)[:MAX_PROBLEM_CATEGORIES]


def repair_instructions(errors: Sequence[str]) -> str:
    listed = "\n".join(f"- {e}" for e in errors) or "- the reply was not valid JSON"
    return (
        "Your reply didn't match the required JSON schema. These problems were found:\n"
        f"{listed}\n\n"
        "Reply again with the complete corrected JSON object only, following the same instructions."
    )


def _strip_fence(text: str) -> str:
    """Providers without native JSON output sometimes wrap it in a Markdown code fence."""
    text = text.strip()
    match = FENCE.match(text)
    return match.group("body") if match else text
