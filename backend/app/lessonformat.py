"""Validator for the lesson Markdown dialect (CommonMark + tables + KaTeX/mhchem + fenced YAML blocks).

Returns exact, line-numbered errors so a writer stage can repair them, plus softer warnings (length).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import yaml

KNOWN_BLOCKS = {"check", "video", "callout", "exercise", "figure", "gloss"}
QUESTION_TYPES = {"mcq", "multiSelect", "shortAnswer", "ordering", "workedProblem"}
CALLOUT_KINDS = {"note", "tip", "warning", "safety"}
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CITE = re.compile(r"\[\[cite:([^\]\s@]+)\s*(?:@\s*([^\]]*?))?\s*\]\]")
FENCE = re.compile(r"^(?P<indent> {0,3})(?P<marker>`{3,}|~{3,})(?P<info>.*)$")
MIN_WORDS, MAX_WORDS = 600, 2500
# Watch lessons carry most of their content in the video, so their text can be shorter.
MIN_WORDS_BY_KIND = {"watch": 150}


@dataclass
class LessonReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    word_count: int = 0
    objective_refs: set[str] = field(default_factory=set)
    cited_sources: set[str] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_lesson(
    markdown: str, *, source_ids: Iterable[str], objective_ids: Iterable[str], lesson_kind: str | None = None
) -> LessonReport:
    report = LessonReport()
    block_words = 0
    sources, objectives = set(source_ids), set(objective_ids)
    lines = markdown.splitlines()
    prose: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if not m:
            prose.append((i + 1, lines[i]))
            i += 1
            continue
        marker, info = m.group("marker"), m.group("info").strip()
        start = i + 1
        body: list[str] = []
        i += 1
        closed = False
        while i < len(lines):
            close = FENCE.match(lines[i])
            if (
                close
                and close.group("marker")[0] == marker[0]
                and len(close.group("marker")) >= len(marker)
                and not close.group("info").strip()
            ):
                closed = True
                break
            body.append(lines[i])
            i += 1
        if not closed:
            report.errors.append(f"line {start}: code block is never closed")
            break
        i += 1
        kind = info.split()[0] if info else ""
        if kind in KNOWN_BLOCKS:
            _check_block(kind, "\n".join(body), start, objectives, report)
            # Prompts, hints and explanations are lesson text too.
            block_words += sum(len(re.findall(r"[A-Za-z0-9']+", b.partition(":")[2])) for b in body)

    _check_prose(prose, sources, report, block_words, MIN_WORDS_BY_KIND.get(lesson_kind or "", MIN_WORDS))
    return report


def _check_prose(
    prose: list[tuple[int, str]], sources: set[str], report: LessonReport, block_words: int, min_words: int
) -> None:
    first = next(((n, t) for n, t in prose if t.strip()), None)
    if first is None or not first[1].lstrip().startswith("Objective:"):
        line = first[0] if first else 1
        report.errors.append(f"line {line}: a lesson must open with a one-line 'Objective: ...' statement")
    sections = 0
    words = 0
    display_math = 0
    for n, text in prose:
        if re.match(r"^#\s", text):
            report.errors.append(f"line {n}: use '##' for sections; '#' is reserved for the lesson title")
        if re.match(r"^##\s", text):
            sections += 1
        display_math += text.count("$$")
        for cite in CITE.finditer(text):
            source_id, locator = cite.group(1), cite.group(2)
            report.cited_sources.add(source_id)
            if source_id not in sources:
                report.errors.append(f"line {n}: citation points at unknown source '{source_id}'")
            if locator is not None and not locator.strip():
                report.errors.append(f"line {n}: citation for '{source_id}' has an empty locator after '@'")
        if "[[cite" in CITE.sub("", text):
            report.errors.append(f"line {n}: malformed citation; use [[cite:SOURCE_ID @ locator]]")
        words += len(re.findall(r"[A-Za-z0-9']+", CITE.sub("", text)))
    if sections == 0:
        report.errors.append("lesson has no '##' sections")
    if display_math % 2:
        report.errors.append("unbalanced '$$': a display math block is never closed")
    words += block_words
    report.word_count = words
    if words < min_words:
        report.warnings.append(f"lesson has {words} words; the target is {min_words}-{MAX_WORDS}")
    elif words > MAX_WORDS:
        report.warnings.append(f"lesson has {words} words; split it into two lessons (max {MAX_WORDS})")


def _check_block(kind: str, text: str, line: int, objectives: set[str], report: LessonReport) -> None:
    where = f"line {line}: {kind} block"
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        at = f" (block line {mark.line + 1})" if mark is not None else ""
        report.errors.append(f"{where}: YAML doesn't parse{at}: {getattr(exc, 'problem', exc)}")
        return
    if not isinstance(data, dict):
        report.errors.append(f"{where}: expected 'key: value' lines")
        return

    def need(key: str, check: Callable[[Any], bool], what: str) -> Any:
        value = data.get(key)
        if value is None:
            report.errors.append(f"{where}: missing '{key}'")
        elif not check(value):
            report.errors.append(f"{where}: '{key}' must be {what}")
        return value

    def is_str(v: Any) -> bool:
        return isinstance(v, str) and bool(v.strip())

    def is_str_list(v: Any) -> bool:
        return isinstance(v, list) and bool(v) and all(isinstance(x, str | int | float) for x in v)

    if kind == "check":
        qtype = need("type", lambda v: v in QUESTION_TYPES, f"one of {sorted(QUESTION_TYPES)}")
        need("prompt", is_str, "text")
        need("explanation", is_str, "text")
        objective = need("objective", is_str, "an objective ID")
        if isinstance(objective, str):
            report.objective_refs.add(objective)
            if objective not in objectives:
                report.errors.append(f"{where}: unknown objective '{objective}'")
        answer = data.get("answer")
        if answer is None:
            report.errors.append(f"{where}: missing 'answer'")
        if qtype in {"mcq", "multiSelect", "ordering"}:
            options = need("options", is_str_list, "a list of choices")
            if isinstance(options, list) and answer is not None:
                opts = [str(o) for o in options]
                answers = [str(a) for a in answer] if isinstance(answer, list) else [str(answer)]
                missing = [a for a in answers if a not in opts]
                if missing:
                    report.errors.append(f"{where}: answer {missing} is not among the options")
                if qtype == "mcq" and len(answers) != 1:
                    report.errors.append(f"{where}: an mcq has exactly one answer")
    elif kind == "video":
        need(
            "youtubeId",
            lambda v: isinstance(v, str) and bool(YOUTUBE_ID.match(v)),
            "an 11-character video ID",
        )
        start, end = data.get("start", 0), data.get("end")
        if not isinstance(start, int) or start < 0:
            report.errors.append(f"{where}: 'start' must be whole seconds, 0 or more")
        if end is not None and (not isinstance(end, int) or (isinstance(start, int) and end <= start)):
            report.errors.append(f"{where}: 'end' must be whole seconds after 'start'")
    elif kind == "callout":
        need("kind", lambda v: v in CALLOUT_KINDS, f"one of {sorted(CALLOUT_KINDS)}")
        need("text", is_str, "text")
    elif kind == "exercise":
        need("prompt", is_str, "text")
        need("solution", is_str, "text")
        hints = data.get("hints", [])
        if not isinstance(hints, list) or not all(isinstance(h, str) for h in hints):
            report.errors.append(f"{where}: 'hints' must be a list of text")
    elif kind == "figure":
        need("url", lambda v: isinstance(v, str) and v.startswith("https://"), "an https URL")
        need("alt", is_str, "a description of the image (required)")
        need("credit", is_str, "text")
        need("license", is_str, "an open license name")
    elif kind == "gloss":
        text_v = need("text", is_str, "text")
        gloss_v = need("gloss", is_str, "text")
        need("translation", is_str, "text")
        if (
            isinstance(text_v, str)
            and isinstance(gloss_v, str)
            and len(text_v.split()) != len(gloss_v.split())
        ):
            report.errors.append(f"{where}: 'text' and 'gloss' need the same number of words")
