"""Dollar costs per call and a job's breakdown by stage, prompt and critic round."""

from __future__ import annotations

from typing import Any

import pytest

from app.costs import Price, cost, estimated_thinking, summarize
from app.db import ModelUsage

MODELS = {"sonnet": Price(input=2, cache_write=2.5, cache_read=0.1, output=10)}
SEARCHES = {"anthropic": 10.0}


def row(**values: Any) -> ModelUsage:
    defaults: dict[str, Any] = {
        "provider": "anthropic",
        "model": "sonnet",
        "prompt_name": "lesson_writer",
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "web_search_requests": 0,
        "stage": "write_module",
        "round": 0,
        "attempt": "first",
        "reply_chars": None,
        "batch": False,
        "problem_categories": None,
    }
    return ModelUsage(**{**defaults, **values})


def test_cost_prices_every_kind_of_token_and_halves_batches() -> None:
    call = row(
        input_tokens=1_000_000,
        cache_write_tokens=1_000_000,
        cache_read_tokens=1_000_000,
        output_tokens=1_000_000,
        web_search_requests=100,
    )
    assert cost(call, MODELS, SEARCHES) == pytest.approx(2 + 2.5 + 0.1 + 10 + 1)
    call.batch = True  # tokens at half price; web searches aren't discounted
    assert cost(call, MODELS, SEARCHES) == pytest.approx((2 + 2.5 + 0.1 + 10) / 2 + 1)
    assert cost(row(model="unpriced", output_tokens=10**6), MODELS, SEARCHES) == 0


def test_thinking_is_output_beyond_the_visible_reply() -> None:
    assert estimated_thinking(row(output_tokens=7600)) is None  # recorded before reply sizes were kept
    assert estimated_thinking(row(output_tokens=7600, reply_chars=11_200)) == 4400
    assert estimated_thinking(row(output_tokens=100, reply_chars=7000)) == 0


def test_summarize_groups_by_stage_prompt_and_round() -> None:
    rows = [
        row(stage="outline", prompt_name="outline", output_tokens=10_000),
        row(output_tokens=5000, reply_chars=3500),
        row(output_tokens=5000, attempt="repair", problem_categories=["#: answer isn't an option"]),
        row(stage="critic", prompt_name="critic", round=1, input_tokens=100_000, output_tokens=12_000),
        row(stage="critic", prompt_name="critic", round=1, output_tokens=24_000, attempt="cutoff_retry"),
        row(
            stage="critic",
            round=1,
            output_tokens=5000,
            attempt="repair",
            problem_categories=["#: answer isn't an option"],
        ),
        row(stage="critic", prompt_name="critic", round=2, input_tokens=100_000, output_tokens=8000),
    ]
    usage = summarize("j1", rows, MODELS, SEARCHES)
    assert usage.total.calls == 7 and usage.total.repairs == 2 and usage.total.cutoff_retries == 1
    assert usage.total.estimated_cost_usd == pytest.approx(0.69 + 0.4)
    assert [g.name for g in usage.stages] == ["outline", "write_module", "critic"]
    assert [g.name for g in usage.prompts] == ["critic", "lesson_writer", "outline"]  # most expensive first
    assert [(g.name, g.calls) for g in usage.rounds] == [("round 1", 3), ("round 2", 1)]
    assert usage.stages[1].estimated_thinking_tokens == 4000  # only the call with a known reply size
    assert [(p.problem, p.count) for p in usage.repair_problems] == [("#: answer isn't an option", 2)]
