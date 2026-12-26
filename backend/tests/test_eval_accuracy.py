"""The accuracy eval: planted mistakes must each be caught by a fact-check finding of any severity (the
pipeline fixes them all), and the correct lesson must get none."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.eval.__main__ import main
from app.eval.accuracy import LESSON_FILE, check_values, load_plants, plant, run_accuracy_eval
from app.eval.style import FIXTURES
from app.pipeline import prompts
from app.providers.fake import FakeProvider
from app.schemas.course_package import Lesson

pytestmark = pytest.mark.anyio


def issue(quote: str, severity: str = "blocker", item: str = "m1-l1") -> dict[str, Any]:
    return {
        "itemId": item,
        "severity": severity,
        "part": "body",
        "quote": quote,
        "problem": "Wrong.",
        "correction": "Right.",
    }


def catching(plant_: Any, severity: str = "blocker") -> dict[str, Any]:
    return issue(plant_.replace[:60], severity, plant_.items[0] if plant_.items else "m1-l1")


def test_every_plant_applies_once_and_the_planted_lesson_still_parses() -> None:
    text = (FIXTURES / LESSON_FILE).read_text()
    plants = load_plants(FIXTURES)
    assert len(plants) == 7 and len({p.id for p in plants}) == 7
    planted = plant(text, plants)
    for p in plants:
        assert p.find not in planted and p.replace in planted
        assert not any(marker.lower() in text.lower() for marker in p.markers)  # markers name only the plant
        assert p.markers or p.items
    clean, bad = check_values(text), check_values(planted)
    assert isinstance(clean["item"], Lesson) and isinstance(bad["item"], Lesson)
    assert "0.450 mol" in (bad["item"].body_markdown or "")
    prompts.load("fact_check").request(clean)  # renders with every input
    with pytest.raises(ValueError, match="occurs 0 times"):
        plant(planted, plants)


async def test_a_run_passes_only_when_every_plant_is_caught_and_the_clean_lesson_is_left_alone() -> None:
    plants = load_plants(FIXTURES)
    everything = [catching(p) for p in plants]
    provider = FakeProvider(script={"fact_check": [{"issues": []}, {"issues": everything}]})
    result = await run_accuracy_eval(provider, 1)
    assert result.passed and result.planted[0].caught == [p.id for p in plants]

    minor_ones = [catching(p, "minor") for p in plants]  # a minor finding still gets the mistake fixed
    provider = FakeProvider(script={"fact_check": [{"issues": []}, {"issues": minor_ones}]})
    assert (await run_accuracy_eval(provider, 1)).passed

    all_but_count = [catching(p) for p in plants if p.id != "count"]
    false_alarm = {"issues": [issue("18.02 g/mol", "minor")]}  # a minor false alarm still rewrites the lesson
    provider = FakeProvider(script={"fact_check": [false_alarm, {"issues": all_but_count}]})
    result = await run_accuracy_eval(provider, 1)
    assert not result.passed and result.planted[0].missed == ["count"] and result.clean[0].findings


def test_the_offline_run_writes_results_and_fails_without_a_real_checker(tmp_path: Path) -> None:
    assert main(["accuracy", "--no-network", "--runs", "1", "--out", str(tmp_path)]) == 1
    (saved,) = tmp_path.glob("*-accuracy.json")
    data = json.loads(saved.read_text())
    assert data["passed"] is False and len(data["planted"][0]["missed"]) == 7
    assert yaml.safe_load((FIXTURES / "accuracy_plants.yaml").read_text())[0]["id"] == "check-key"
