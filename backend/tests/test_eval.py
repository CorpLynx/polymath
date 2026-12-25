"""The eval harness: the offline smoke run builds all five golden briefs, checks them, saves the results and
compares them with the previous run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.eval.__main__ import main
from app.eval.checks import check_craft, check_hours, check_order, lesson_texts, urls
from app.eval.golden import GOLDEN, by_name
from app.eval.run import compare
from app.schemas.course_package import CoursePackage
from tests.pipeline_support import BRIEF

SAMPLE = Path(__file__).resolve().parents[2] / "ios/Polymath/Resources/SampleCourse.json"


@pytest.fixture
def sample() -> CoursePackage:
    return CoursePackage.model_validate_json(SAMPLE.read_text())


def test_the_offline_smoke_run_passes_and_compares_with_the_last_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", "--no-network", "--rubric", "--out", str(tmp_path)]) == 0
    (saved,) = tmp_path.glob("*.json")
    report = json.loads(saved.read_text())
    assert report["passed"] and report["provider"] == "fake" and not report["network"]
    assert [c["name"] for c in report["courses"]] == [g.name for g in GOLDEN]
    for course in report["courses"]:
        outcomes = {c["name"]: c["outcome"] for c in course["checks"]}
        assert outcomes["package_check"] == "pass" and outcomes["denylist"] == "pass"
        assert outcomes["links"] == "skip" and outcomes["prerequisite_order"] == "skip"
        assert course["rubric"]["accuracy"] == 4
        assert course["cost_usd"] == 0  # the FakeProvider's models have no price
        assert {"outline", "write_module", "critic"} <= set(course["cost_by_stage"])
        assert course["critic_rounds"] and course["critic_rounds"][0]["round"] == 1
    assert "No previous run to compare with." in capsys.readouterr().out

    older = dict(report, date="2026-01-01")
    older["courses"] = [dict(report["courses"][0], status="failed", warnings=3), *report["courses"][1:]]
    (tmp_path / "2026-01-01.json").write_text(json.dumps(older))
    assert main(["run", "--no-network", "--only", "intro-chemistry", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Compared with 2026-01-01" in out and "intro-chemistry: status failed -> succeeded" in out


def test_unknown_golden_names_are_refused() -> None:
    with pytest.raises(SystemExit):
        by_name(["intro-chemistry", "underwater-basket-weaving"])


def test_prerequisite_order_checks_the_first_mentions(sample: CoursePackage) -> None:
    golden = by_name(["intro-chemistry"])[0]
    texts = lesson_texts(sample)
    assert texts and all(t == t.lower() for t in texts)
    assert check_order(sample, golden).outcome == "pass"
    reversed_rule = type(golden)(name="x", brief=golden.brief, order=[(("stoichiometr",), ("atom",))])
    assert check_order(sample, reversed_rule).outcome == "fail"
    missing = type(golden)(name="x", brief=golden.brief, order=[(("bb84",), ("atom",))])
    result = check_order(sample, missing)
    assert result.outcome == "fail" and "no lesson mentions bb84" in result.detail


def test_hours_craft_and_url_checks(sample: CoursePackage) -> None:
    assert check_hours(sample).outcome == "pass"
    off = sample.model_copy(update={"course": sample.course.model_copy(update={"estimated_hours": 40})})
    assert check_hours(off).outcome == "fail"
    craft = type(GOLDEN[0])(name="c", brief=GOLDEN[0].brief, craft=True)
    assert check_craft(sample, craft).outcome == "fail"  # chemistry has no critique lessons
    assert check_craft(sample, GOLDEN[0]).outcome == "skip"
    found = urls(sample)
    assert found and len(found) == len(set(found)) and all(u.startswith("https://") for u in found)


def test_compare_lists_what_changed() -> None:
    course = {
        "name": "a",
        "status": "succeeded",
        "warnings": 1,
        "checks": [{"name": "hours", "outcome": "pass"}],
        "rubric": {"accuracy": 4, "notes": []},
    }
    old = dict(course, warnings=2, checks=[{"name": "hours", "outcome": "fail"}], rubric={"accuracy": 3})
    lines = compare({"courses": [course]}, {"date": "d", "provider": "p", "courses": [old]})
    assert lines[1] == "  a: hours fail -> pass, warnings 2 -> 1, accuracy 3 -> 4"
    assert (
        compare({"courses": [course]}, {"date": "d", "provider": "p", "courses": [course]})[1]
        == "  a: no change"
    )
    assert BRIEF["topic"]  # the shared brief stays importable for other tests


def test_the_previous_run_skips_other_result_files(tmp_path: Path) -> None:
    from app.eval.run import previous_results

    (tmp_path / "2026-01-01.json").write_text(
        json.dumps({"date": "2026-01-01", "provider": "p", "courses": []})
    )
    (tmp_path / "2026-01-02-style.json").write_text(json.dumps({"style_bad_lesson": []}))
    previous = previous_results(tmp_path, tmp_path / "2026-01-03.json")
    assert previous is not None and previous["date"] == "2026-01-01"


def test_rubric_all_grades_every_written_module_one_lesson(tmp_path: Path) -> None:
    args = ["run", "--no-network", "--rubric", "all", "--only", "intro-chemistry", "--out", str(tmp_path)]
    assert main(args) == 0
    (saved,) = tmp_path.glob("*.json")
    (course,) = json.loads(saved.read_text())["courses"]
    assert course["rubric_lessons"] and len(course["rubric_lessons"]) > 1
    assert set(course["rubric_mean"]) == {"accuracy", "levelFit", "clarity", "sourceQuality", "plainStyle"}
    assert course["rubric"] == next(iter(course["rubric_lessons"].values()))


def test_compare_shows_cost_and_rubric_mean_changes() -> None:
    course = {
        "name": "a",
        "status": "succeeded",
        "warnings": 0,
        "checks": [],
        "cost_usd": 2.5,
        "cost_by_stage": {"outline": 0.4, "critic": 0.9},
        "rubric_mean": {"accuracy": 4.1, "clarity": 4.0},
    }
    old = dict(
        course,
        cost_usd=4.15,
        cost_by_stage={"outline": 0.8, "critic": 0.9},
        rubric_mean={"accuracy": 4.2, "clarity": 4.0},
    )
    lines = compare({"courses": [course]}, {"date": "d", "provider": "p", "courses": [old]})
    assert lines[1] == "  a: cost $4.15 -> $2.50 (-40%), outline $0.80 -> $0.40, mean accuracy 4.2 -> 4.1"
