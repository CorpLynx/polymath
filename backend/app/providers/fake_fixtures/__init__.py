"""Canned output for the FakeProvider, chosen by prompt name.

A prompt is served by `<prompt_name>.json` in this folder, or by a generator registered in GENERATORS when the
output must depend on the input (generators read `CompletionRequest.inputs`). Outputs are camelCase JSON that
validates against the prompt's output schema (strings for text prompts); tests check every one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.providers.base import CompletionRequest
from app.providers.fake_fixtures.intake_turn import intake_turn
from app.providers.fake_fixtures.pipeline import (
    critic,
    critic_followup,
    curriculum_map,
    fact_check,
    gate_quiz,
    lesson_patch,
    lesson_writer,
    outline,
    outline_revision,
    source_rank,
)
from app.providers.fake_fixtures.study import cards_from_selection, critique, grade, tutor

FIXTURES_DIR = Path(__file__).resolve().parent
NAME = re.compile(r"^[a-z][a-z0-9_]*$")

Generator = Callable[[CompletionRequest], Any]
GENERATORS: dict[str, Generator] = {
    "intake_turn": intake_turn,
    "grade": grade,
    "critique": critique,
    "cards_from_selection": cards_from_selection,
    "tutor": tutor,
    "curriculum_map": curriculum_map,
    "source_rank": source_rank,
    "outline": outline,
    "outline_revision": outline_revision,
    "lesson_writer": lesson_writer,
    "lesson_patch": lesson_patch,
    "gate_quiz": gate_quiz,
    "critic": critic,
    "critic_followup": critic_followup,
    "fact_check": fact_check,
}


def served() -> list[str]:
    """Every prompt name the FakeProvider has output for."""
    return sorted({*GENERATORS, *(p.stem for p in FIXTURES_DIR.glob("*.json"))})


def output_for(req: CompletionRequest) -> Any | None:
    """The canned output for this request's prompt, or None when there is none."""
    if (generate := GENERATORS.get(req.prompt_name)) is not None:
        return generate(req)
    if not NAME.match(req.prompt_name):
        return None
    path = FIXTURES_DIR / f"{req.prompt_name}.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None
