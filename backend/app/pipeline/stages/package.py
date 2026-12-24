"""Stage 8, package: assemble the CoursePackage and run the server's last checks.

- No denylisted URL can reach the package: links to denied sites are removed from lesson text, and sources
  and section links pointing at them are dropped.
- Long quotes (over about 50 words) from sources that aren't openly licensed are flagged as warnings.
- Hands-on lessons that mention risky materials without a `safety` callout are flagged as warnings.
- `package_check` must find no errors; its warnings went to the critic already.
"""

from __future__ import annotations

import re

from app.package_check import check_package
from app.pipeline.context import BuildContext, StageError, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.pipeline.stages.outline import course_minutes
from app.pipeline.stages.verify_rank import Verified
from app.pipeline.stages.write_module import ModuleContent
from app.schemas.course_package import BuildReport, CoursePackage, Lesson, Source, TokenUsage
from app.schemas.pipeline import ObjectiveGraph, Outline
from app.sources.denylist import is_denied

QUOTE_WORDS = 50
MARKDOWN_LINK = re.compile(r"!?\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
BARE_URL = re.compile(r"https?://[^\s)<>\]\"']+")
SAFETY_CALLOUT = re.compile(r"```callout[^`]*?kind:\s*[\"']?safety", re.DOTALL)
# Materials and tools that need a safety note in hands-on lessons. Not "chemical": every chemistry lesson
# says it.
RISKY = (
    "solvent",
    "turpentine",
    "acid",
    "bleach",
    "ammonia",
    "flame",
    "burner",
    "lighter",
    "hot plate",
    "boiling",
    "pigment",
    "cadmium",
    "lead paint",
    "resin",
    "knife",
    "blade",
    "scalpel",
    "saw",
    "mains",
    "soldering",
    "laser",
)
OPEN_LICENSE = re.compile(r"\b(cc|creative commons|public domain|pd|cc0|mit|gfdl)\b", re.IGNORECASE)


def scrub_links(markdown: str) -> tuple[str, int]:
    """Removes links to denied sites (keeping a link's text). Returns the text and how many were removed."""
    removed = 0

    def link(match: re.Match[str]) -> str:
        nonlocal removed
        if is_denied(match.group(2)) is None:
            return match.group(0)
        removed += 1
        return match.group(1)

    def bare(match: re.Match[str]) -> str:
        nonlocal removed
        if is_denied(match.group(0)) is None:
            return match.group(0)
        removed += 1
        return "(link removed)"

    text = MARKDOWN_LINK.sub(link, markdown)
    return BARE_URL.sub(bare, text), removed


FENCED = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.DOTALL | re.MULTILINE)
QUOTED = re.compile(r"[“\"]([^”\"\n]{200,})[”\"]")


def long_quotes(markdown: str) -> int:
    """Block quotes, and passages in quotation marks within one line, of more than QUOTE_WORDS words. Fenced
    blocks don't count (checks and exercises are YAML full of quoted values)."""
    prose = FENCED.sub("", markdown)
    count = 0
    block: list[str] = []
    for line in [*prose.splitlines(), ""]:
        if line.lstrip().startswith(">"):
            block.append(line.lstrip()[1:])
            continue
        if len(" ".join(block).split()) > QUOTE_WORDS:
            count += 1
        block = []
    return count + sum(1 for q in QUOTED.findall(prose) if len(q.split()) > QUOTE_WORDS)


def risky_word(lesson: Lesson) -> str | None:
    if lesson.kind not in ("practice", "project") or lesson.body_markdown is None:
        return None
    if SAFETY_CALLOUT.search(lesson.body_markdown):
        return None
    text = lesson.body_markdown.lower()
    return next((w for w in RISKY if re.search(rf"\b{re.escape(w)}s?\b", text)), None)


def is_open(source: Source) -> bool:
    return source.license is not None and OPEN_LICENSE.search(source.license) is not None


def assemble(ctx: BuildContext, outline: Outline, content: ModuleContent) -> CoursePackage:
    """The package from the outline and module 1's content."""
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    verified = ctx.output("verify_rank", Verified)
    modules = outline.to_modules(outline.reword(graph))
    written = {c.lesson_id: c for c in content.lessons}
    first = modules[0]
    modules[0] = first.model_copy(
        update={
            "lessons": [written[les.id].apply_to(les) if les.id in written else les for les in first.lessons],
            "gate_quiz": content.gate_quiz,
        }
    )
    course = outline.to_course_info(b.brief, estimated_hours=round(course_minutes(outline) / 60, 1))
    return CoursePackage(
        course=course,
        modules=modules,
        sources=[v.source for v in verified.sources],
        placement=b.brief.placement,
        build_report=BuildReport(
            warnings=list(ctx.warnings),
            rejected_sources=verified.rejected,
            tokens=TokenUsage(input=ctx.meter.usage.total_input, output=ctx.meter.usage.output_tokens),
            stages=list(ctx.records),
        ),
    )


def finish(pkg: CoursePackage) -> tuple[CoursePackage, list[str]]:
    """The server-side link, quote and safety rules. Returns the cleaned package and new warnings."""
    warnings: list[str] = []
    sources = []
    for source in pkg.sources:
        if source.url and is_denied(source.url):
            continue
        urls = {k: v for k, v in source.section_urls.items() if is_denied(v) is None}
        sources.append(source.model_copy(update={"section_urls": urls}))
    by_id = {s.id: s for s in sources}
    removed = 0
    modules = []
    for module in pkg.modules:
        lessons = []
        for lesson in module.lessons:
            refs = [r for r in lesson.source_refs if r.source_id in by_id]
            body = lesson.body_markdown
            if body is not None:
                body, n = scrub_links(body)
                removed += n
                cited = [by_id[r.source_id] for r in refs]
                if long_quotes(body) and not all(is_open(s) for s in cited):
                    warnings.append(
                        f"“{lesson.title}” quotes a passage of more than {QUOTE_WORDS} words; "
                        "check it's allowed."
                    )
            lesson = lesson.model_copy(update={"source_refs": refs, "body_markdown": body})
            if (word := risky_word(lesson)) is not None:
                warnings.append(f"“{lesson.title}” mentions {word}s but has no safety note.")
            lessons.append(lesson)
        modules.append(module.model_copy(update={"lessons": lessons}))
    if removed:
        warnings.append(f"Removed {removed} links to sites that aren't allowed.")
    report = pkg.build_report.model_copy(update={"warnings": [*pkg.build_report.warnings, *warnings]})
    return pkg.model_copy(update={"sources": sources, "modules": modules, "build_report": report}), warnings


async def run(ctx: BuildContext) -> StageResult:
    from app.pipeline.stages.critic import CriticOutput  # critic imports assemble from here

    reviewed = ctx.output("critic", CriticOutput)
    pkg, warnings = finish(assemble(ctx, reviewed.outline, reviewed.module))
    report = check_package(pkg)
    if report.errors:
        raise StageError(f"The course didn't pass its final checks ({len(report.errors)} problems).")
    return StageResult(pkg.model_dump(mode="json", by_alias=True), warnings=warnings)
