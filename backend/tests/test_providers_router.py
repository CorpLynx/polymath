"""Provider selection, the fallback chain, structured-output checks and the per-job usage meter."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.providers.anthropic import AnthropicProvider
from app.providers.base import (
    BudgetExceeded,
    CapabilityMissing,
    CompletionRequest,
    CompletionResult,
    ImagePart,
    Message,
    ProviderUnavailable,
    StructuredOutputInvalid,
    TextPart,
    Usage,
)
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry, ProviderRouter
from app.providers.structured import complete_structured, problem_categories
from app.providers.usage import MeteredProvider, UsageMeter
from app.schemas.learning import GradeResult
from app.schemas.providers import Capabilities
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio

GOOD = {"score": 1, "correct": True, "feedback": "Correct.", "misconception": None}


def req(prompt: str = "grade", max_tokens: int = 4096) -> CompletionRequest:
    return CompletionRequest(
        role="fast", system="", messages=[Message.user("x")], prompt_name=prompt, max_tokens=max_tokens
    )


def fake(name: str, *outputs: object, **capabilities: bool) -> FakeProvider:
    provider = FakeProvider(name=name, display_name=name.title(), script={"grade": list(outputs)})
    if capabilities:
        provider.capabilities = Capabilities(**{"streaming": True, "json_schema": True, **capabilities})
    return provider


def registry(*providers: FakeProvider, default: str, chain: list[str] | None = None) -> ProviderRegistry:
    return ProviderRegistry({p.name: p for p in providers}, default, chain)


def routed(reg: ProviderRegistry, preferred: str | None) -> str:
    router = reg.router(preferred)
    assert router is not None
    return router.name


async def test_preferred_provider_is_validated_and_falls_back_to_the_default() -> None:
    reg = registry(fake("a"), fake("b"), default="a")
    assert (routed(reg, "b"), routed(reg, "unknown"), routed(reg, None)) == ("b", "a", "a")
    assert routed(registry(fake("b"), default="gone"), None) == "b"
    assert ProviderRegistry({}, "a").router(None) is None


async def test_unavailable_provider_falls_back_along_the_chain() -> None:
    a = fake("a", ProviderUnavailable("down"))
    b = fake("b", GOOD)
    router = registry(a, b, default="a", chain=["b", "a", "missing"]).router(None)
    assert router is not None and [p.name for p in router.chain] == ["a", "b"]
    parsed, result = await complete_structured(router, req(), GradeResult)
    assert parsed.correct and result.provider == "b"
    assert len(a.calls) == 1 and len(b.calls) == 1


async def test_no_chain_means_no_fallback() -> None:
    a, b = fake("a", ProviderUnavailable("down", retry_after=7)), fake("b", GOOD)
    router = registry(a, b, default="a").router(None)
    assert router is not None
    with pytest.raises(ProviderUnavailable) as info:
        await router.complete(req())
    assert info.value.retry_after == 7 and not b.calls


async def test_last_failure_is_raised_when_every_provider_is_down() -> None:
    router = ProviderRouter(
        [fake("a", ProviderUnavailable("a down")), fake("b", ProviderUnavailable("b down"))]
    )
    with pytest.raises(ProviderUnavailable, match="b down"):
        await router.complete(req())


async def test_capabilities_decide_who_can_take_the_call() -> None:
    image = Message("user", [ImagePart(b"x", "image/png"), TextPart("critique")])
    blind = fake("blind", GOOD, vision=False)
    router = ProviderRouter([blind])
    with pytest.raises(CapabilityMissing) as info:
        await router.complete(
            CompletionRequest(role="vision", system="", messages=[image], prompt_name="grade")
        )
    assert (info.value.capability, info.value.provider) == ("vision", "blind")
    # A fallback without the capability is skipped.
    primary = fake("primary", ProviderUnavailable("down"))
    router = ProviderRouter([primary, blind])
    with pytest.raises(ProviderUnavailable):
        await router.complete(
            CompletionRequest(role="vision", system="", messages=[image], prompt_name="grade")
        )
    assert not blind.calls


async def test_streams_fall_back_before_the_first_event() -> None:
    a = FakeProvider(name="a", script={"tutor": [ProviderUnavailable("down")]})
    b = FakeProvider(name="b", script={"tutor": ["a hint from b"]})
    events = [e async for e in ProviderRouter([a, b]).stream(req("tutor"))]
    assert "".join(e.text for e in events if e.kind == "delta") == "a hint from b"


async def test_structured_check_failures_get_the_repair_call() -> None:
    wrong = {**GOOD, "feedback": "Correct. Correct. Correct."}
    provider = fake("a", wrong, GOOD)

    def short_feedback(result: GradeResult) -> list[str]:
        return ["feedback: two sentences or fewer"] if result.feedback.count(".") > 2 else []

    parsed, _ = await complete_structured(provider, req(), GradeResult, check=short_feedback)
    assert parsed.feedback == "Correct."
    assert "two sentences or fewer" in provider.calls[1].messages[-1].text
    assert [c.attempt for c in provider.calls] == ["first", "repair"]
    assert provider.calls[1].problems == ("feedback: two sentences or fewer",)

    provider = fake("a", wrong, wrong)
    with pytest.raises(StructuredOutputInvalid, match="two sentences"):
        await complete_structured(provider, req(), GradeResult, check=short_feedback)
    assert len(provider.calls) == 2


async def test_a_cut_off_reply_is_asked_again_with_more_room_not_repaired() -> None:
    cut = CompletionResult('{"score": 0.5, "corr', None, Usage(10, 100), "a", "m", stop_reason="max_tokens")
    provider = fake("a", cut, GOOD)
    request = replace(req(), max_tokens=1000)
    parsed, result = await complete_structured(provider, request, GradeResult)
    assert parsed.feedback == GOOD["feedback"]
    assert [c.max_tokens for c in provider.calls] == [1000, 2000]
    assert [c.attempt for c in provider.calls] == ["first", "cutoff_retry"]
    assert len(provider.calls[1].messages) == len(request.messages)  # the same request, not a repair turn
    assert result.usage.output_tokens > 100  # both calls are counted


async def test_fenced_json_is_accepted() -> None:
    provider = fake(
        "a", '```json\n{"score": 0.5, "correct": false, "feedback": "Half.", "misconception": null}\n```'
    )
    parsed, _ = await complete_structured(provider, req(), GradeResult)
    assert parsed.score == 0.5


def test_registry_reads_the_fallback_chain_and_claude_settings() -> None:
    config = {
        "anthropic": {
            "models": {"planner": "p", "writer": "w", "fast": "f", "vision": "v"},
            "web_search_tool": "web_search_20250305",
        },
        "fallback_chain": ["anthropic", "gemini"],
    }
    reg = ProviderRegistry.from_settings(make_settings(), config)
    assert reg.names() == ["anthropic"] and reg.fallback_chain == ["anthropic"]  # unconfigured names dropped
    claude = reg.resolve(None)
    assert isinstance(claude, AnthropicProvider)
    assert claude.models["fast"] == "f" and claude.web_search_tool == "web_search_20250305"
    with pytest.raises(ValueError, match="fallback_chain must be a list"):
        ProviderRegistry.from_settings(make_settings(), {"fallback_chain": "anthropic"})


def test_shipped_providers_yaml_has_the_claude_defaults() -> None:
    claude = ProviderRegistry.from_settings(make_settings()).resolve(None)
    assert isinstance(claude, AnthropicProvider)
    assert claude.models == {
        "planner": "claude-sonnet-5-5",
        "writer": "claude-sonnet-5-5",
        "fast": "claude-haiku-5-5",
        "vision": "claude-sonnet-5-5",
    }
    assert claude.web_search_tool == "web_search_20260318"


def test_mock_mode_serves_only_the_fake_provider() -> None:
    reg = ProviderRegistry.from_settings(make_settings(mock_mode=True))
    assert reg.names() == ["fake"] and reg.default_name == "fake"


def test_usage_meter_enforces_the_budget() -> None:
    meter = UsageMeter(limit=1000)
    meter.add(Usage(input_tokens=300, output_tokens=100, cache_read_tokens=100))
    assert meter.used == 500 and meter.remaining == 500 and meter.calls == 1
    meter.ensure_room(500)
    with pytest.raises(BudgetExceeded) as info:
        meter.ensure_room(501)
    assert (info.value.used, info.value.needed, info.value.limit) == (500, 501, 1000)
    with pytest.raises(BudgetExceeded):
        meter.add(Usage(input_tokens=600))
    unlimited = UsageMeter.from_settings(make_settings())
    unlimited.ensure_room(10**9)
    assert unlimited.remaining is None
    assert UsageMeter.from_settings(make_settings(max_build_tokens=5000)).limit == 5000


async def test_metered_provider_checks_before_and_records_after() -> None:
    meter = UsageMeter(limit=10_000)
    provider = MeteredProvider(fake("a", GOOD, GOOD), meter)
    await provider.complete(req(max_tokens=2000))
    assert meter.calls == 1 and 0 < meter.used < 200
    with pytest.raises(BudgetExceeded):
        await provider.complete(req(max_tokens=9_990))  # estimate + max_tokens would pass the limit
    assert meter.calls == 1
    events = [e async for e in MeteredProvider(FakeProvider(), meter).stream(req("tutor"))]
    assert events[-1].kind == "done" and meter.calls == 2


def test_problem_categories_drop_ids_numbers_and_quoted_text() -> None:
    errors = [
        "m1-l9: objective obj-3 isn't one of m1's objectiveIds",
        "m1-l2: objective obj-7 isn't one of m1's objectiveIds",
        'm1-l4: the answer "2, 1, 2" is not one of the options',
        "modules.0.lessons.3.estMinutes: Input should be greater than or equal to 10",
    ]
    assert problem_categories(errors) == (
        "#: objective # isn't one of #'s objectiveIds",
        '#: the answer "…" is not one of the options',
        "#: Input should be greater than or equal to #",
    )
    assert len(problem_categories([f"problem {chr(97 + i)}" for i in range(15)])) == 10
