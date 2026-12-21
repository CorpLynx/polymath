#!/usr/bin/env python3
"""Split docs/SPEC.md into docs/spec/NN-<slug>.md, one file per top-level (##) section, plus an index.

Headings inside fenced code blocks (``` or ````) are ignored. Re-run after editing SPEC.md.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "docs" / "SPEC.md"
OUT = ROOT / "docs" / "spec"

# Which sections each milestone touches (the Glossary is always included).
MILESTONE_SECTIONS: dict[str, list[str]] = {
    "M0": ["Tech stack and repo layout", "Dependencies and configuration", "Backend API",
           "API events and errors", "AI provider layer", "iOS app screens", "Sync, offline, security and privacy",
           "Testing, evaluation and observability"],
    "M1": ["Data model", "State machines", "Swift service interfaces", "iOS app screens", "Lesson content format",
           "Onboarding and system features", "Design system and motion", "Versioning and migrations",
           "Bundled sample course", "Testing, evaluation and observability"],
    "M2": ["Data model", "Swift service interfaces", "iOS app screens", "Learning engine",
           "Onboarding and system features", "Design system and motion"],
    "M3": ["Course-builder pipeline", "Prompt contracts", "Content sourcing", "AI provider layer", "Backend API",
           "API events and errors", "State machines", "iOS app screens", "Lesson content format"],
    "M4": ["Course-builder pipeline", "Prompt contracts", "Learning engine", "Versioning and migrations",
           "Backend API", "iOS app screens"],
    "M5": ["Learning engine", "Prompt contracts", "Backend API", "API events and errors", "iOS app screens"],
    "M6": ["AI provider layer", "Content sourcing", "Backend API", "iOS app screens"],
    "M7": ["Sync, offline, security and privacy", "Onboarding and system features", "Design system and motion",
           "Performance targets", "Testing, evaluation and observability", "Open decisions"],
}


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def split(text: str) -> tuple[str, list[tuple[str, str]]]:
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    fence: str | None = None
    for line in text.splitlines(keepends=True):
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            marker = m.group(1)
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and line.strip() == marker:
                fence = None
        if fence is None and line.startswith("## "):
            sections.append((line[3:].strip(), [line]))
        elif sections:
            sections[-1][1].append(line)
        else:
            preamble.append(line)
    return "".join(preamble), [(t, "".join(b).rstrip() + "\n") for t, b in sections]


def main() -> None:
    preamble, sections = split(SPEC.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("[0-9][0-9]-*.md"):
        old.unlink()
    files: dict[str, str] = {}
    for i, (title, body) in enumerate(sections, start=1):
        name = f"{i:02d}-{slug(title)}.md"
        files[title] = name
        (OUT / name).write_text(body)

    lines = ["# Spec index", "", "Generated from `docs/SPEC.md` by `scripts/split_spec.py`. Edit SPEC.md, then re-run.", "",
             preamble.strip().splitlines()[0].lstrip("# ").strip(), "", "## Sections", ""]
    lines += [f"- [{t}]({files[t]})" for t, _ in sections]
    lines += ["", "## Context per milestone", "",
              "Give the IDE only these sections plus the Glossary for each milestone.", ""]
    glossary = files.get("Glossary")
    for ms, titles in MILESTONE_SECTIONS.items():
        missing = [t for t in titles if t not in files]
        if missing:
            raise SystemExit(f"{ms}: unknown sections {missing}")
        refs = [f"[{t}]({files[t]})" for t in titles] + ([f"[Glossary]({glossary})"] if glossary else [])
        lines.append(f"- **{ms}:** " + ", ".join(refs))
    (OUT / "README.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {len(sections)} sections to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
