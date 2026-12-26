"""Mock outputs for the course-builder prompts. Together they make a mock build of any brief pass every
server check: objectives in five clusters, every candidate ranked, one module per cluster with a capstone,
lessons that pass the lesson-format validator, a full gate pool, and a critic with nothing to fix."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

from app.providers.base import CompletionRequest


def _plain(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any, fallback: str) -> str:
    return value if isinstance(value, str) and value.strip() else fallback


def _topic(inputs: dict[str, Any]) -> str:
    brief = inputs.get("brief")
    if isinstance(brief, dict):
        topic = brief.get("topic")
        if isinstance(topic, str) and topic.strip():
            return topic
    return "the subject"


def _yaml_quote(value: str) -> str:
    cleaned = " ".join(value.split())
    escaped = cleaned.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _parse_int(value: Any, fallback: int) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return fallback


def _append_section(
    lines: list[str],
    heading: str,
    templates: list[str],
    start: int,
    context: dict[str, str],
    refs: list[tuple[str, str]],
    ref_index: int,
) -> int:
    lines.append(f"## {heading}")
    lines.append("")
    for paragraph_index in range(3):
        sentences: list[str] = []
        for offset in range(5):
            template = templates[(start + paragraph_index * 5 + offset) % len(templates)]
            sentences.append(template.format(**context))
        paragraph = " ".join(sentences)
        if refs:
            source_id, locator = refs[ref_index % len(refs)]
            ref_index += 1
            paragraph = f"{paragraph} [[cite:{source_id} @ {locator}]]"
        lines.append(paragraph)
        lines.append("")
    return ref_index


def _find_youtube_id(sources: list[dict[str, Any]], preferred_ids: list[str]) -> str | None:
    ordered: list[dict[str, Any]] = []
    for preferred_id in preferred_ids:
        for source in sources:
            if source.get("id") == preferred_id and source not in ordered:
                ordered.append(source)
    for source in sources:
        if source not in ordered:
            ordered.append(source)
    patterns = (
        r"[?&]v=([A-Za-z0-9_-]{11})(?:[&#]|$)",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
    )
    for source in ordered:
        url = source.get("url")
        if not isinstance(url, str):
            continue
        for pattern in patterns:
            match = re.search(pattern, url)
            if match is not None:
                return match.group(1)
    return None


def curriculum_map(req: CompletionRequest) -> dict[str, Any]:
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    topic = _topic(inputs)

    clusters: list[str] = [
        f"Foundations of {topic}",
        f"Core ideas in {topic}",
        f"Working with {topic}",
        f"Applying {topic}",
        f"Capstone: a {topic} project",
    ]
    focus_words: list[str] = ["foundations", "core concepts", "practice", "application", "project"]
    templates_by_cluster: list[list[tuple[str, str]]] = [
        [
            ("Define the core vocabulary of {topic} and state its main parts.", "remember"),
            ("Explain how foundational ideas in {topic} fit together.", "understand"),
            (
                "Identify common examples of {topic} and distinguish them from similar cases.",
                "understand",
            ),
        ],
        [
            ("Describe the central concepts behind {topic}.", "understand"),
            ("Compare key approaches within {topic} and explain their differences.", "analyze"),
            ("Analyze how evidence supports claims about {topic}.", "analyze"),
        ],
        [
            ("Apply methods for working with {topic} to simple examples.", "apply"),
            (
                "Use standard tools and procedures in {topic} to complete guided tasks.",
                "apply",
            ),
            (
                "Analyze the results of working with {topic} and explain what they show.",
                "analyze",
            ),
        ],
        [
            ("Apply ideas from {topic} to realistic problems.", "apply"),
            ("Analyze a case involving {topic} and explain what happened.", "analyze"),
            (
                "Solve multi-step problems that require combining ideas from {topic}.",
                "apply",
            ),
        ],
        [
            (
                "Create an original {topic} project that demonstrates mastery of the course.",
                "create",
            ),
            ("Evaluate your {topic} project against clear criteria and revise it.", "evaluate"),
            ("Create a presentation that explains your {topic} project to others.", "create"),
        ],
    ]

    objectives: list[dict[str, Any]] = []
    previous_id = ""
    for cluster_index, (cluster_name, focus) in enumerate(zip(clusters, focus_words, strict=True), start=1):
        for lesson_index, (template, bloom) in enumerate(templates_by_cluster[cluster_index - 1], start=1):
            objective_id = f"obj-{cluster_index}-{lesson_index}"
            objectives.append(
                {
                    "id": objective_id,
                    "text": template.format(topic=topic),
                    "bloomLevel": bloom,
                    "prereqIds": [previous_id] if previous_id else [],
                    "cluster": cluster_name,
                    "searchTerms": [topic, f"{topic} {focus}"],
                }
            )
            previous_id = objective_id
    return {"objectives": objectives}


def source_rank(req: CompletionRequest) -> dict[str, Any]:
    """Every candidate once, best first: the first free book-like source is core, then by kind and access."""
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    candidates = [_as_dict(item) for item in _as_list(inputs.get("candidates"))]
    core_index = next(
        (
            i
            for i, c in enumerate(candidates)
            if c.get("kind") in {"textbook", "book", "course"} and c.get("access") == "freeFullText"
        ),
        None,
    )
    base = {"textbook": 0.8, "book": 0.75, "course": 0.72, "video": 0.65, "simulation": 0.62}
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for index, candidate in enumerate(candidates):
        score = base.get(_text(candidate.get("kind"), "article"), 0.55)
        score += 0.1 if candidate.get("access") == "freeFullText" else 0.0
        score += 0.1 if index == core_index else 0.0
        scored.append((min(score, 1.0), index, candidate))
    ranked: list[dict[str, Any]] = []
    previous = 1.0
    for score, index, candidate in sorted(scored, key=lambda item: (-item[0], item[1])):
        previous = round(max(min(score, previous - 0.001), 0.0), 4)  # strictly descending
        kind = _text(candidate.get("kind"), "article")
        if index == core_index:
            role, why = "core", "A free, complete text that covers the course."
        elif kind == "video":
            role, why = "video", "Shows the ideas visually."
        elif kind == "article":
            role, why = "reference", "Useful for definitions and orientation."
        else:
            role, why = "supporting", "Supports the objectives with accessible material."
        ranked.append(
            {
                "candidateId": candidate.get("candidateId"),
                "score": previous,
                "role": role,
                "reasons": [why, f"Access: {_text(candidate.get('access'), 'unknown')}."],
                "locators": [],
                "uncertain": False,
            }
        )
    return {"sources": ranked}


def outline(req: CompletionRequest) -> dict[str, Any]:
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    topic = _topic(inputs)

    objectives_raw = inputs.get("objectives")
    if isinstance(objectives_raw, dict):
        objectives_list = [_as_dict(item) for item in _as_list(objectives_raw.get("objectives"))]
    elif isinstance(objectives_raw, list):
        objectives_list = [_as_dict(item) for item in objectives_raw]
    else:
        objectives_list = []

    sources_list = [_as_dict(item) for item in _as_list(inputs.get("sources"))]

    groups: list[tuple[str, list[dict[str, Any]]]] = []
    group_positions: dict[str, int] = {}
    for objective in objectives_list:
        cluster_name = _text(objective.get("cluster"), "General")
        position = group_positions.get(cluster_name)
        if position is None:
            group_positions[cluster_name] = len(groups)
            groups.append((cluster_name, [objective]))
        else:
            groups[position][1].append(objective)

    if not groups:  # no usable objectives in the input: still a valid outline
        groups = [("Getting started", [{"id": "obj-1-1", "text": f"Understand the basics of {topic}."}])]

    lowered = topic.lower()
    if "chem" in lowered or "science" in lowered or "lab" in lowered:
        symbol_name = "flask"
    elif "math" in lowered or "algebra" in lowered or "geometry" in lowered:
        symbol_name = "calculator"
    elif "history" in lowered:
        symbol_name = "scroll"
    elif "music" in lowered:
        symbol_name = "music.note"
    elif "code" in lowered or "program" in lowered or "computer" in lowered:
        symbol_name = "laptopcomputer"
    else:
        symbol_name = "book.fill"

    accent_hue = (sum(ord(char) for char in topic) % 100) / 100.0
    has_video = any(source.get("kind") == "video" for source in sources_list)

    core_source: dict[str, Any] | None = None
    for source in sources_list:
        if source.get("isCore"):
            core_source = source
            break
    if core_source is None and sources_list:
        core_source = sources_list[0]

    first_video: dict[str, Any] | None = None
    for source in sources_list:
        if source.get("kind") == "video":
            first_video = source
            break

    core_parts: list[Any] = _as_list(core_source.get("parts")) if core_source else []
    ref_counter = 0
    modules: list[dict[str, Any]] = []

    for module_index, (cluster_name, cluster_objectives) in enumerate(groups, start=1):
        is_capstone = module_index == len(groups)
        lessons: list[dict[str, Any]] = []
        objective_ids: list[str] = []
        for lesson_index, objective in enumerate(cluster_objectives, start=1):
            objective_id = _text(objective.get("id"), f"obj-{module_index}-{lesson_index}")
            objective_ids.append(objective_id)
            objective_text = _text(objective.get("text"), f"Learn about {cluster_name}.")
            if is_capstone:
                kind = "project"
            elif lesson_index == 1:
                kind = "read"
            elif lesson_index == 2:
                kind = "practice"
            elif lesson_index == 3 and has_video:
                kind = "watch"
            else:
                kind = "read"

            source_refs: list[dict[str, Any]] = []
            if core_source is not None:
                core_id = _text(core_source.get("id"), "")
                if core_id:
                    locator = ""
                    if core_parts:
                        part = core_parts[ref_counter % len(core_parts)]
                        locator = part if isinstance(part, str) else ""
                    ref_counter += 1
                    source_refs.append({"sourceId": core_id, "locator": locator})
            if kind == "watch" and first_video is not None:
                video_id = _text(first_video.get("id"), "")
                if video_id and (not source_refs or source_refs[0].get("sourceId") != video_id):
                    video_parts = _as_list(first_video.get("parts"))
                    video_locator = ""
                    if video_parts and isinstance(video_parts[0], str):
                        video_locator = video_parts[0]
                    source_refs.append({"sourceId": video_id, "locator": video_locator})

            lessons.append(
                {
                    "id": f"m{module_index}-l{lesson_index}",
                    "kind": kind,
                    "title": objective_text,
                    "summary": (f"Cover the objective: {objective_text} in the context of {topic}."),
                    "estMinutes": 15,
                    "objectiveIds": [objective_id],
                    "sourceRefs": source_refs,
                }
            )
        modules.append(
            {
                "id": f"m{module_index}",
                "title": cluster_name,
                "summary": (
                    f"This module covers {cluster_name} with {len(cluster_objectives)} lessons for {topic}."
                ),
                "objectiveIds": objective_ids,
                "lessons": lessons,
                "isCapstone": is_capstone,
            }
        )

    title = f"{topic} Essentials" if topic != "the subject" else "Course Essentials"
    return {
        "title": title,
        "subject": topic,
        "symbolName": symbol_name,
        "accentHue": accent_hue,
        "modules": modules,
        "hoursWarning": None,
    }


SENTENCES = [
    "This part of {course} looks closely at {title}.",
    "The goal is simple to state: {objective}",
    "Start with the plain meaning of each term before you combine them.",
    "A careful reader notices which ideas depend on earlier ones and which stand alone.",
    "When an example seems to break the rule, check the conditions the rule assumes.",
    "At this stage a small, concrete case usually makes the general idea clear.",
    "Write down what you expect to happen before you work through the details.",
    "Comparing two similar cases side by side shows which feature actually matters.",
    "Most mistakes here come from skipping a step that looks obvious.",
    "Each idea in {course} connects to something you can observe, try or calculate.",
    "Keep a short list of the terms you meet, with one example for each of them.",
    "If a step feels unclear, go back to the definition and try a simpler case first.",
    "The cited source works through the same idea with more examples and figures.",
    "By the end of this section you should be able to explain the idea in your own words.",
    "Practice is what turns a definition you recognize into a skill you can use.",
]
DISTRACTORS = [
    "Recall a term without ever applying it",
    "Skip the worked example and guess",
    "Judge the idea from its title alone",
]


def _fence(kind: str, fields: list[tuple[str, str]]) -> list[str]:
    return [f"```{kind}", *(f"{key}: {value}" for key, value in fields), "```", ""]


def _flow(items: list[str]) -> str:
    return "[" + ", ".join(_yaml_quote(item) for item in items) + "]"


def lesson_writer(req: CompletionRequest) -> dict[str, Any]:
    """A lesson that passes the lesson-format validator: an objective line, three sections of about 230
    words with citations, a check, an exercise for hands-on kinds and a video for watch lessons; a 3-question
    quiz and six cards."""
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    lesson = _as_dict(inputs.get("lesson"))
    lesson_id = _text(lesson.get("id"), "lesson")
    kind = _text(lesson.get("kind"), "read")
    title = _text(lesson.get("title"), "This lesson")
    objective_ids = [str(o) for o in _as_list(lesson.get("objectiveIds"))] or ["obj-1-1"]
    objective_id = objective_ids[0]
    objectives = {o.get("id"): o for o in (_as_dict(i) for i in _as_list(inputs.get("objectives")))}
    goal = _text(_as_dict(objectives.get(objective_id)).get("text"), f"Understand {title}.")
    course = _text(inputs.get("course_title"), "this course")
    sources = [_as_dict(s) for s in _as_list(inputs.get("sources"))]
    known = {s.get("id") for s in sources}
    refs: list[tuple[str, str]] = []
    for ref in (_as_dict(r) for r in _as_list(lesson.get("sourceRefs"))):
        if ref.get("sourceId") in known:
            refs.append((str(ref["sourceId"]), _text(ref.get("locator"), "overview")))
    if not refs and sources:
        parts = [p for p in _as_list(sources[0].get("parts")) if isinstance(p, str) and p.strip()]
        refs.append((str(sources[0].get("id")), parts[0] if parts else "overview"))
    context = {"title": title, "objective": goal, "course": course}

    lines = [f"Objective: {goal}", ""]
    at = _append_section(lines, "What this lesson covers", SENTENCES, 0, context, refs, 0)
    if kind == "watch" and (video := _find_youtube_id(sources, [r[0] for r in refs])) is not None:
        lines += _fence(
            "video",
            [
                ("youtubeId", video),
                ("start", "0"),
                ("end", "60"),
                ("caption", _yaml_quote(f"A short video on {title}")),
            ],
        )
    at = _append_section(lines, "A worked example", SENTENCES, 5, context, refs, at)
    lines += _fence(
        "check",
        [
            ("type", "mcq"),
            ("prompt", _yaml_quote("Which statement matches this lesson's goal?")),
            ("options", _flow([goal, *DISTRACTORS[:2]])),
            ("answer", _yaml_quote(goal)),
            ("explanation", _yaml_quote(f"The lesson's goal is: {goal}")),
            ("objective", _yaml_quote(objective_id)),
        ],
    )
    _append_section(lines, "Putting it to use", SENTENCES, 10, context, refs, at)
    if kind in ("practice", "project"):
        lines += _fence(
            "exercise",
            [
                ("prompt", _yaml_quote(f"Work through one example of {title} on your own.")),
                ("hints", _flow(["Start from the definition.", "Check each step before the next."])),
                ("solution", _yaml_quote(f"A complete answer shows each step and ends with: {goal}")),
            ],
        )

    def question(
        n: int, qtype: str, prompt: str, options: list[str] | None, answer: str | list[str]
    ) -> dict[str, Any]:
        return {
            "id": f"{lesson_id}-q{n}",
            "type": qtype,
            "prompt": prompt,
            "options": options,
            "answer": answer,
            "explanation": f"The lesson's goal is: {goal}",
            "objectiveId": objective_id,
            "difficulty": ["easy", "medium", "hard"][(n - 1) % 3],
        }

    habits = [
        "Work through a small example",
        "Check each step against the definition",
        "Skip steps that look obvious",
        "Guess without reading",
    ]
    quiz = {
        "id": f"{lesson_id}-quiz",
        "kind": "lesson",
        "passThreshold": 0.8,
        "questionCount": None,
        "questions": [
            question(1, "mcq", f"What is the goal of '{title}'?", [goal, *DISTRACTORS[:2]], goal),
            question(2, "multiSelect", "Which habits help with this lesson?", habits, habits[:2]),
            question(3, "shortAnswer", "In a few words, what does this lesson help you do?", None, goal),
        ],
    }
    fronts = [
        (f"What is the goal of '{title}'?", goal),
        (f"Which course is '{title}' part of?", course),
        ("What should you do before working through the details?", "Write down what you expect to happen."),
        ("Where do most mistakes in this lesson come from?", "Skipping a step that looks obvious."),
        ("What helps when a step feels unclear?", "Going back to the definition and a simpler case."),
    ]
    cards = [
        {
            "id": f"{lesson_id}-c{n}",
            "type": "basic",
            "front": front,
            "back": back,
            "tags": [objective_id],
            "imageUrl": None,
        }
        for n, (front, back) in enumerate(fronts, start=1)
    ]
    cards.append(
        {
            "id": f"{lesson_id}-c6",
            "type": "cloze",
            "front": f"This lesson's goal: {{{{c1::{goal}}}}}",
            "back": goal,
            "tags": [objective_id],
            "imageUrl": None,
        }
    )
    rubric = None
    if kind == "critique":
        rubric = [
            {"id": f"{lesson_id}-r{n}", "name": name, "description": text, "objectiveId": objective_id}
            for n, (name, text) in enumerate(
                [
                    ("Technique", "Uses the methods the module taught, accurately."),
                    ("Intent", "The work's purpose is clear and every choice serves it."),
                    ("Finish", "The work is complete and carefully presented."),
                ],
                start=1,
            )
        ]
    return {
        "lessonId": lesson_id,
        "bodyMarkdown": "\n".join(lines).rstrip() + "\n",
        "quiz": quiz,
        "cards": cards,
        "rubric": rubric,
    }


def gate_quiz(req: CompletionRequest) -> dict[str, Any]:
    """The pool size asked for, cycling over the module's objectives, each an mcq with the answer moving."""
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    count = _parse_int(inputs.get("question_count"), 8)
    pool = _parse_int(inputs.get("pool_size"), 2 * count)
    objectives = [_as_dict(o) for o in _as_list(inputs.get("objectives"))] or [{"id": "obj", "text": "Learn"}]
    questions = []
    for n in range(pool):
        objective = objectives[n % len(objectives)]
        text = _text(objective.get("text"), "the module's goal")
        options = list(DISTRACTORS)
        options.insert(n % 4, text)
        questions.append(
            {
                "id": f"g{n + 1}",
                "type": "mcq",
                "prompt": f"Question {n + 1}: which of these does the module teach you to do?",
                "options": options,
                "answer": text,
                "explanation": f"The module's objective is: {text}",
                "objectiveId": _text(objective.get("id"), "obj"),
                "difficulty": "medium",
            }
        )
    return {
        "id": "gate",
        "kind": "gate",
        "passThreshold": 0.8,
        "questionCount": count,
        "questions": questions,
    }


def outline_revision(req: CompletionRequest) -> dict[str, Any]:
    """A patch that rewords the second module's summary, so module 1's lessons stay as they are."""
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    modules = [_as_dict(m) for m in _as_list(_as_dict(inputs.get("previous_outline")).get("modules"))]
    ops: list[dict[str, Any]] = []
    if len(modules) > 1:
        summary = _text(modules[1].get("summary"), "This module")
        change = dict.fromkeys(["title", "kind", "estMinutes", "objectiveIds", "sourceRefs"])
        change["summary"] = f"{summary} It follows the reviewer's notes."
        ops.append(
            {
                "op": "update_module",
                "targetId": _text(modules[1].get("id"), "m2"),
                "parentId": None,
                "afterId": None,
                "change": change,
                "reason": "Reviewer note",
            }
        )
    return {"ops": ops, "rewordedObjectives": [], "title": None}


def critic_followup(req: CompletionRequest) -> dict[str, Any]:
    """Every earlier issue fixed, nothing new."""
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    refs = [_text(_as_dict(i).get("ref"), "") for i in _as_list(inputs.get("previous_issues"))]
    return {"issues": [], "summary": "The fixes hold; no new problems.", "resolved": [r for r in refs if r]}


def lesson_patch(req: CompletionRequest) -> dict[str, Any]:
    """Adds a sentence at the end of the earlier draft's body: the lesson changes, nothing else does."""
    raw = _plain(req.inputs)
    inputs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    body = _text(_as_dict(inputs.get("previous_draft")).get("bodyMarkdown"), "(no draft)")
    replacement = body.rstrip("\n") + "\n\nIt is checked.\n"
    return {"replacements": [{"target": "body", "field": "body", "quote": body, "replacement": replacement}]}


def fact_check(req: CompletionRequest) -> dict[str, Any]:
    """Nothing wrong."""
    return {"issues": []}


def critic(req: CompletionRequest) -> dict[str, Any]:
    return {"issues": [], "summary": "The draft teaches and gates every objective; no blocking problems."}
