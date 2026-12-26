"""Versioned prompts (app/pipeline/prompts/<name>.md) and their safe rendering.

A prompt file has YAML front matter and two sections:

    ---
    version: 1            # bump on any change that alters behavior; logs and packages record it
    role: planner         # model role: planner, writer, fast or vision
    output: IntakeTurn    # output schema name (OUTPUT_SCHEMAS), or "text"
    max_tokens: 4000      # thinking counts toward it on Claude
    inputs:               # every placeholder, and whether its value is trusted text or untrusted data
      level: text
      conversation: data
    ---
    # System
    Static instructions (no placeholders, so the provider can cache them).
    # Input
    The user message, with {placeholders}.

Placeholders are filled in one pass, so a value can't inject another placeholder. `data` values (the learner's
own words, sources, web pages, files) are wrapped in `<data name="...">` tags with any tag-like text inside
escaped, and every prompt tells the model to treat them as material, never as instructions.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from pydantic import BaseModel

from app.providers.base import CompletionRequest, ImagePart, Message, TextPart
from app.schemas.course_package import Quiz
from app.schemas.evaluation import EvalRubric
from app.schemas.intake import IntakeTurn
from app.schemas.learning import CardList, Critique, GradeResult
from app.schemas.pipeline import (
    CriticFollowUpReport,
    CriticReport,
    FactCheckReport,
    LessonContent,
    LessonPatch,
    ObjectiveGraph,
    Outline,
    OutlinePatch,
    RankedSources,
    RevisionPatch,
)
from app.schemas.providers import MODEL_ROLES, ModelRole

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
DATA_TAG = re.compile(r"<(/?)(data\b)", re.IGNORECASE)
# In the Input section: everything above this line is the same for every call of the prompt in a build and is
# cached (see Prompt.request).
CACHE_MARKER = re.compile(r"\n?^@cache$\n?", re.MULTILINE)

InputKind = Literal["text", "data"]

OUTPUT_SCHEMAS: dict[str, type[BaseModel]] = {
    "IntakeTurn": IntakeTurn,
    "Quiz": Quiz,
    "ObjectiveGraph": ObjectiveGraph,
    "RankedSources": RankedSources,
    "Outline": Outline,
    "OutlinePatch": OutlinePatch,
    "LessonContent": LessonContent,
    "CriticReport": CriticReport,
    "CriticFollowUpReport": CriticFollowUpReport,
    "FactCheckReport": FactCheckReport,
    "LessonPatch": LessonPatch,
    "GradeResult": GradeResult,
    "Critique": Critique,
    "CardList": CardList,
    "RevisionPatch": RevisionPatch,
    "EvalRubric": EvalRubric,
}


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    text: str  # everything after the front matter
    role: ModelRole
    output: str
    max_tokens: int
    inputs: Mapping[str, InputKind]
    system: str
    template: str

    @property
    def output_schema(self) -> type[BaseModel] | None:
        return OUTPUT_SCHEMAS.get(self.output)

    def render(self, values: Mapping[str, Any], *, keep_marker: bool = False) -> str:
        """The user message with every placeholder filled. Raises PromptError for missing or extra values."""
        missing = sorted(set(self.inputs) - set(values))
        extra = sorted(set(values) - set(self.inputs))
        if missing or extra:
            raise PromptError(f"{self.name}: missing values {missing}, unexpected values {extra}")
        filled = {
            key: data_block(key, value) if self.inputs[key] == "data" else _text(self.name, key, value)
            for key, value in values.items()
        }
        text = PLACEHOLDER.sub(lambda m: filled[m.group(1)], self.template)
        return text if keep_marker else CACHE_MARKER.sub("\n", text)

    def render_parts(self, values: Mapping[str, Any]) -> list[str]:
        """The user message split at the template's `@cache` line: the part shared by every call of this
        prompt in a build (cached), and the rest. One part when there's no marker."""
        text = self.render(values, keep_marker=True)
        return [part.strip("\n") for part in CACHE_MARKER.split(text, maxsplit=1)]

    def request(
        self,
        values: Mapping[str, Any],
        *,
        images: Sequence[ImagePart] = (),
        web_search: bool = False,
        max_tokens: int | None = None,
    ) -> CompletionRequest:
        """A ready CompletionRequest: static system prompt, one user message (images first), this prompt's
        schema, name and version. `values` also travel as `inputs` for the FakeProvider. With an `@cache`
        line, the message up to it is marked for prompt caching."""
        parts = self.render_parts(values)
        text_parts = [TextPart(parts[0], cache=len(parts) > 1), *(TextPart(p) for p in parts[1:] if p)]
        return CompletionRequest(
            role=self.role,
            system=self.system,
            messages=[Message("user", [*images, *text_parts])],
            response_schema=self.output_schema,
            web_search=web_search,
            max_tokens=max_tokens or self.max_tokens,
            prompt_name=self.name,
            prompt_version=str(self.version),
            inputs=dict(values),
        )


def data_block(name: str, value: Any) -> str:
    """Untrusted material inside a clearly marked tag. Tag-like text inside it is escaped."""
    if isinstance(value, BaseModel):
        body = value.model_dump_json(by_alias=True, exclude_none=True)
    elif isinstance(value, str):
        body = value
    else:
        body = json.dumps(_jsonable(value), ensure_ascii=False)
    body = DATA_TAG.sub(lambda m: f"&lt;{m.group(1)}{m.group(2)}", body)
    return f'<data name="{name}">\n{body}\n</data>'


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_none=True)
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, date):
        return value.isoformat()
    return value


def _text(prompt: str, key: str, value: Any) -> str:
    """Trusted values: short program-made text (a level, a count, a date)."""
    if isinstance(value, bool) or not isinstance(value, str | int | float | date):
        raise PromptError(f"{prompt}: text input {key} must be a string, number or date")
    text = value.isoformat() if isinstance(value, date) else str(value)
    if DATA_TAG.search(text):
        raise PromptError(f"{prompt}: text input {key} contains a data tag; pass it as data")
    return text


def names() -> list[str]:
    """Every prompt. Files starting with "_" are shared parts for `@include`, not prompts."""
    return sorted(p.stem for p in PROMPTS_DIR.glob("*.md") if not p.name.startswith("_"))


INCLUDE = re.compile(r"^@include (_[a-z][a-z0-9_]*)$", re.MULTILINE)


def expand_includes(name: str, text: str) -> str:
    """Replaces each `@include _part` line with prompts/_part.md (shared text such as the writing style)."""

    def part(match: re.Match[str]) -> str:
        path = PROMPTS_DIR / f"{match.group(1)}.md"
        if not path.is_file():
            raise PromptError(f"{name}: includes {match.group(1)}, which doesn't exist")
        return path.read_text(encoding="utf-8").strip()

    return INCLUDE.sub(part, text)


@lru_cache(maxsize=64)
def load(name: str) -> Prompt:
    if not NAME.match(name):
        raise PromptError(f"invalid prompt name {name!r}")
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"no prompt named {name}")
    return parse(name, path.read_text(encoding="utf-8"))


def parse(name: str, source: str) -> Prompt:
    if not source.startswith("---\n"):
        raise PromptError(f"{name}: missing front matter")
    header, sep, text = source[4:].partition("\n---\n")
    if not sep:
        raise PromptError(f"{name}: front matter is never closed")
    meta = yaml.safe_load(header) or {}
    if not isinstance(meta, dict):
        raise PromptError(f"{name}: front matter must be a mapping")
    version, role, output = meta.get("version"), meta.get("role"), meta.get("output")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise PromptError(f"{name}: version must be a positive integer")
    if role not in MODEL_ROLES:
        raise PromptError(f"{name}: role must be one of {list(MODEL_ROLES)}")
    if output != "text" and output not in OUTPUT_SCHEMAS:
        raise PromptError(f"{name}: unknown output schema {output!r}")
    max_tokens = meta.get("max_tokens", 4096)
    if not isinstance(max_tokens, int) or max_tokens < 256:
        raise PromptError(f"{name}: max_tokens must be an integer of at least 256")
    inputs = meta.get("inputs") or {}
    if not isinstance(inputs, dict) or any(
        not isinstance(k, str) or not NAME.match(k) or v not in ("text", "data") for k, v in inputs.items()
    ):
        raise PromptError(f"{name}: inputs must map names to text or data")

    system, template = _sections(name, expand_includes(name, text))
    if found := PLACEHOLDER.findall(system):
        raise PromptError(
            f"{name}: the System section must be static, found placeholders {sorted(set(found))}"
        )
    if len(CACHE_MARKER.findall(template)) > 1:
        raise PromptError(f"{name}: at most one @cache line")
    if CACHE_MARKER.search(system):
        raise PromptError(
            f"{name}: @cache belongs in the Input section (the System section is always cached)"
        )
    used = set(PLACEHOLDER.findall(template))
    if used != set(inputs):
        raise PromptError(f"{name}: placeholders {sorted(used)} don't match declared inputs {sorted(inputs)}")
    return Prompt(
        name=name,
        version=version,
        text=text,
        role=cast(ModelRole, role),
        output=str(output),
        max_tokens=max_tokens,
        inputs=cast(dict[str, InputKind], inputs),
        system=system,
        template=template,
    )


def _sections(name: str, text: str) -> tuple[str, str]:
    lines = text.splitlines()
    try:
        system_at = lines.index("# System")
        input_at = lines.index("# Input")
    except ValueError:
        raise PromptError(f"{name}: needs a '# System' and a '# Input' section") from None
    if not system_at < input_at or any(line.strip() for line in lines[:system_at]):
        raise PromptError(f"{name}: '# System' must come first, then '# Input'")
    system = "\n".join(lines[system_at + 1 : input_at]).strip()
    template = "\n".join(lines[input_at + 1 :]).strip()
    if not system or not template:
        raise PromptError(f"{name}: both sections need text")
    return system, template
