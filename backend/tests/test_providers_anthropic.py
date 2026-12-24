"""The Claude adapter against a respx-mocked Messages API (no network, no key)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import httpx
import pytest
import respx

from app.providers.anthropic import AnthropicProvider, _messages
from app.providers.base import (
    CompletionRequest,
    ImagePart,
    Message,
    ModelRefused,
    ProviderUnavailable,
    StreamEvent,
    StructuredOutputInvalid,
    TextPart,
)
from app.providers.structured import complete_structured
from app.schemas.intake import IntakeTurn
from app.schemas.providers import ModelRole
from tests.httpx2_respx import client_for, error, message, request_body, sse

pytestmark = pytest.mark.anyio

MESSAGES = "https://api.anthropic.com/v1/messages"
MODELS: dict[ModelRole, str] = {
    "planner": "claude-sonnet-5-5",
    "writer": "claude-sonnet-5-5",
    "fast": "claude-haiku-5-5",
    "vision": "claude-sonnet-5-5",
}
TURN = {
    "message": "How much do you know about chemistry already?",
    "suggestedReplies": ["Complete beginner", "I know the basics"],
    "briefPatch": {"topic": "Chemistry"},
    "done": False,
    "offerPlacement": False,
    "declined": None,
}


@pytest.fixture
def router() -> respx.MockRouter:
    return respx.MockRouter(assert_all_called=False)


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def claude(router: respx.MockRouter, sleeps: list[float]) -> AnthropicProvider:
    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    return AnthropicProvider(MODELS, api_key="sk-ant-test", http_client=client_for(router), sleep=sleep)


BASE = CompletionRequest(
    role="planner",
    system="You interview learners.",
    messages=[Message.user("I want to learn chemistry")],
    prompt_name="intake_turn",
    prompt_version="1",
)


def turn_request(**overrides: Any) -> CompletionRequest:
    return replace(BASE, **overrides)


async def test_structured_output_uses_json_outputs_with_a_cached_system_prompt(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    route = router.post(MESSAGES).respond(json=message(json.dumps(TURN), cache_read=40, cache_write=7))
    turn, result = await complete_structured(claude, turn_request(), IntakeTurn)

    assert turn.brief_patch.topic == "Chemistry" and turn.suggested_replies == [
        "Complete beginner",
        "I know the basics",
    ]
    assert result.provider == "anthropic" and result.model == "claude-sonnet-5-5"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (100, 20)
    assert (result.usage.cache_read_tokens, result.usage.cache_write_tokens) == (40, 7)
    assert result.usage.total == 167

    body = request_body(route)
    assert body["model"] == "claude-sonnet-5-5"
    assert body["system"] == [
        {"type": "text", "text": "You interview learners.", "cache_control": {"type": "ephemeral"}}
    ]
    assert "temperature" not in body and "tool_choice" not in body and "tools" not in body
    assert "timeout" not in body  # a client option, not part of the request
    schema = body["output_config"]["format"]["schema"]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "message",
        "suggestedReplies",
        "briefPatch",
        "done",
        "offerPlacement",
        "declined",
    }
    assert route.calls[0].request.headers["authorization"] == "Bearer sk-ant-test"


async def test_invalid_json_gets_one_repair_call_with_the_errors(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    route = router.post(MESSAGES).mock(
        side_effect=[
            httpx.Response(
                200, json=message('{"message": "Hi", "suggestedReplies": ["a", "b", "c", "d", "e"]')
            ),
            httpx.Response(200, json=message(json.dumps(TURN), input_tokens=150, output_tokens=30)),
        ]
    )
    turn, result = await complete_structured(claude, turn_request(), IntakeTurn)

    assert turn.message == TURN["message"]
    assert route.call_count == 2
    repair = request_body(route, 1)["messages"]
    assert [m["role"] for m in repair] == ["user", "assistant", "user"]
    assert repair[1]["content"][0]["text"].startswith('{"message": "Hi"')
    assert "Invalid JSON" in repair[2]["content"][0]["text"]
    assert (result.usage.input_tokens, result.usage.output_tokens) == (250, 50)  # both calls


async def test_a_second_invalid_reply_raises(router: respx.MockRouter, claude: AnthropicProvider) -> None:
    too_many = {**TURN, "suggestedReplies": ["a", "b", "c", "d", "e"]}
    route = router.post(MESSAGES).mock(
        side_effect=[
            httpx.Response(200, json=message(json.dumps(too_many))),
            httpx.Response(200, json=message(json.dumps(too_many))),
        ]
    )
    with pytest.raises(StructuredOutputInvalid) as info:
        await complete_structured(claude, turn_request(), IntakeTurn)
    assert route.call_count == 2
    assert "suggestedReplies" in request_body(route, 1)["messages"][2]["content"][0]["text"]
    assert "suggestedReplies" in info.value.errors


async def test_retries_429_and_529_honoring_retry_after_then_succeeds(
    router: respx.MockRouter, claude: AnthropicProvider, sleeps: list[float]
) -> None:
    route = router.post(MESSAGES).mock(
        side_effect=[
            error(429, "rate_limit_error", "slow down", headers={"retry-after": "3"}),
            error(529, "overloaded_error", "Overloaded"),
            httpx.Response(200, json=message("Hello")),
        ]
    )
    result = await claude.complete(turn_request())
    assert result.text == "Hello" and route.call_count == 3
    assert sleeps[0] == 3.0  # the server's retry-after
    assert 1.0 <= sleeps[1] <= 2.0  # second backoff step, with jitter


async def test_gives_up_after_three_tries(
    router: respx.MockRouter, claude: AnthropicProvider, sleeps: list[float]
) -> None:
    route = router.post(MESSAGES).mock(return_value=error(503, "api_error", "Internal details"))
    with pytest.raises(ProviderUnavailable) as info:
        await claude.complete(turn_request())
    assert route.call_count == 3 and len(sleeps) == 2
    assert 0.5 <= sleeps[0] <= 1.0
    assert "Internal details" not in str(info.value)


async def test_connection_errors_are_retried(router: respx.MockRouter, claude: AnthropicProvider) -> None:
    route = router.post(MESSAGES).mock(
        side_effect=[httpx.ConnectError("refused"), httpx.Response(200, json=message("ok"))]
    )
    assert (await claude.complete(turn_request())).text == "ok"
    assert route.call_count == 2


async def test_a_long_retry_after_is_passed_up_instead_of_waited_for(
    router: respx.MockRouter, claude: AnthropicProvider, sleeps: list[float]
) -> None:
    router.post(MESSAGES).mock(
        return_value=error(429, "rate_limit_error", "busy", headers={"retry-after": "90"})
    )
    with pytest.raises(ProviderUnavailable) as info:
        await claude.complete(turn_request())
    assert info.value.retry_after == 90.0 and sleeps == []


async def test_x_should_retry_false_is_respected(router: respx.MockRouter, claude: AnthropicProvider) -> None:
    route = router.post(MESSAGES).mock(
        return_value=error(500, "api_error", "nope", headers={"x-should-retry": "false"})
    )
    with pytest.raises(ProviderUnavailable):
        await claude.complete(turn_request())
    assert route.call_count == 1


async def test_400_maps_to_provider_unavailable_without_leaking_text(
    router: respx.MockRouter, claude: AnthropicProvider, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "messages.0: the learner wrote SECRET-PROMPT-TEXT"
    route = router.post(MESSAGES).mock(return_value=error(400, "invalid_request_error", secret))
    with caplog.at_level(logging.INFO), pytest.raises(ProviderUnavailable) as info:
        await claude.complete(turn_request(messages=[Message.user("SECRET-PROMPT-TEXT")]))
    assert route.call_count == 1  # not retried
    assert str(info.value) == "Claude API returned 400 (invalid_request_error)"
    assert info.value.__cause__ is not None  # the SDK error is kept for debugging, not shown
    assert "SECRET-PROMPT-TEXT" not in caplog.text
    calls = [r for r in caplog.records if r.getMessage() == "model_call"]
    assert len(calls) == 1
    assert calls[0].__dict__["status"] == "ProviderUnavailable" and calls[0].__dict__["attempts"] == 1


async def test_one_log_line_per_call_with_tokens_and_no_bodies(
    router: respx.MockRouter, claude: AnthropicProvider, caplog: pytest.LogCaptureFixture
) -> None:
    router.post(MESSAGES).respond(json=message("A private reply", cache_read=5))
    with caplog.at_level(logging.INFO, logger="polymath.ai"):
        await claude.complete(turn_request(messages=[Message.user("A private question")]))
    [record] = [r for r in caplog.records if r.getMessage() == "model_call"]
    fields = record.__dict__
    assert fields["provider"] == "anthropic" and fields["model"] == "claude-sonnet-5-5"
    assert (
        fields["role"] == "planner"
        and fields["prompt_name"] == "intake_turn"
        and fields["prompt_version"] == "1"
    )
    assert (
        fields["input_tokens"] == 100 and fields["output_tokens"] == 20 and fields["cache_read_tokens"] == 5
    )
    assert fields["latency_ms"] >= 0 and fields["status"] == "ok" and fields["stop_reason"] == "end_turn"
    assert "private" not in caplog.text


async def test_images_are_sent_as_base64_blocks_before_the_text(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    route = router.post(MESSAGES).respond(json=message("A nice photo"))
    req = turn_request(
        role="vision",
        messages=[Message("user", [ImagePart(b"\x89PNG", "image/png"), TextPart("Critique this")])],
    )
    await claude.complete(req)
    content = request_body(route)["messages"][0]["content"]
    assert content[0] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw=="},
    }
    assert content[1] == {"type": "text", "text": "Critique this"}


async def test_web_search_uses_the_server_tool_continues_paused_turns_and_reads_the_last_text_block(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    search = {
        "type": "server_tool_use",
        "id": "srvtoolu_1",
        "name": "web_search",
        "input": {"query": "openstax chemistry"},
    }
    paused = message("", stop_reason="pause_turn", content=[{"type": "text", "text": "Searching."}, search])
    final = message(
        "",
        content=[
            {"type": "text", "text": "Here is what I found."},
            {"type": "text", "text": json.dumps(TURN)},
        ],
    )
    final["usage"]["server_tool_use"] = {"web_search_requests": 2}
    route = router.post(MESSAGES).mock(
        side_effect=[httpx.Response(200, json=paused), httpx.Response(200, json=final)]
    )
    turn, result = await complete_structured(claude, turn_request(web_search=True), IntakeTurn)

    assert turn.message == TURN["message"]
    first, second = request_body(route, 0), request_body(route, 1)
    assert first["tools"] == [{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}]
    assert second["messages"][-1]["role"] == "assistant"
    assert second["messages"][-1]["content"][1]["type"] == "server_tool_use"
    assert result.usage.web_search_requests == 2 and result.usage.input_tokens == 200


async def test_a_refusal_is_not_repaired(router: respx.MockRouter, claude: AnthropicProvider) -> None:
    route = router.post(MESSAGES).respond(json=message("", stop_reason="refusal"))
    with pytest.raises(ModelRefused):
        await complete_structured(claude, turn_request(), IntakeTurn)
    assert route.call_count == 1


async def collect(events: AsyncIterator[StreamEvent]) -> list[StreamEvent]:
    return [event async for event in events]


STREAM: list[dict[str, Any]] = [
    {
        "type": "message_start",
        "message": {
            "id": "msg_s",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 1, "cache_read_input_tokens": 600},
        },
    },
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Try "}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a hint."}},
    {"type": "content_block_stop", "index": 0},
    {
        "type": "message_delta",
        "delta": {"stop_reason": "end_turn", "stop_sequence": None},
        "usage": {"output_tokens": 9},
    },
    {"type": "message_stop"},
]


async def test_streaming_yields_deltas_then_usage(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    route = router.post(MESSAGES).mock(return_value=sse(*STREAM))
    events = await collect(claude.stream(turn_request(role="writer", prompt_name="tutor")))
    assert [e.text for e in events if e.kind == "delta"] == ["Try ", "a hint."]
    done = events[-1]
    assert done.kind == "done" and done.usage is not None
    assert (done.usage.input_tokens, done.usage.output_tokens, done.usage.cache_read_tokens) == (12, 9, 600)
    assert request_body(route)["stream"] is True


async def test_streaming_retries_before_the_first_delta(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    route = router.post(MESSAGES).mock(side_effect=[error(529, "overloaded_error", "busy"), sse(*STREAM)])
    events = await collect(claude.stream(turn_request()))
    assert route.call_count == 2 and events[-1].kind == "done"


async def test_streaming_errors_become_provider_unavailable(
    router: respx.MockRouter, claude: AnthropicProvider
) -> None:
    router.post(MESSAGES).mock(return_value=error(401, "authentication_error", "bad key sk-ant-test"))
    with pytest.raises(ProviderUnavailable) as info:
        await collect(claude.stream(turn_request()))
    assert "sk-ant" not in str(info.value)


def test_cache_marked_parts_get_breakpoints_and_only_the_last_three_keep_them() -> None:
    one = Message("user", [TextPart("shared", cache=True), TextPart("this call only")])
    (converted,) = _messages([one])
    assert converted["content"] == [
        {"type": "text", "text": "shared", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "this call only"},
    ]
    many = [Message("user", [TextPart(f"p{i}", cache=True)]) for i in range(5)]
    marked = [b for m in _messages(many) for b in m["content"] if "cache_control" in b]
    assert [b["text"] for b in marked] == ["p2", "p3", "p4"]
