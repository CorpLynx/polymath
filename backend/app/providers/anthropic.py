"""Claude adapter (the default provider), on the official SDK's AsyncAnthropic client.

- Structured output uses Claude's native JSON outputs (`output_config.format`), which is GA. Forced tool use
  isn't an option: Claude Sonnet and Opus 5.5 and later reject `tool_choice` "tool"/"any" with a 400.
- The system prompt carries a `cache_control` breakpoint, and so does the end of a prompt's shared input (its
  `@cache` line), so a prefix reused within five minutes is read from the cache (prefixes under the model's
  minimum, 512 tokens on 5.x models, are simply not cached).
- Web search is Claude's server-side tool; a turn the server pauses (`pause_turn`) is continued.
- Sampling parameters aren't sent: API version 2026-10-21 (the SDK's) rejects `temperature`.
- The SDK's own retries are off. Retries here: 3 tries in all on 408, 409, 429, 5xx (529 overloaded included)
  and connection errors, exponential backoff with jitter, honoring `retry-after` and `x-should-retry`.
- Every SDK error becomes ProviderUnavailable with a message built from status and error type only; the
  provider's error text never leaves this module.
"""

from __future__ import annotations

import asyncio
import base64
import functools
import json
import logging
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, NoReturn, cast

import anthropic
import httpx2
from anthropic.types import Message as SDKMessage

from app.providers.base import (
    CapabilityMissing,
    CompletionRequest,
    CompletionResult,
    ImagePart,
    Message,
    ProviderUnavailable,
    StreamEvent,
    ToolCall,
    Usage,
    missing_capability,
)
from app.providers.schema import strict_json_schema
from app.providers.usage import log_model_call
from app.schemas.providers import Capabilities, ModelRole

log = logging.getLogger("polymath.ai")

WEB_SEARCH_TOOL = "web_search_20260318"
RETRYABLE_STATUS = {408, 409, 429}
MAX_PAUSE_CONTINUATIONS = 3
# A non-streamed reply arrives only when it's finished, so the timeout grows with max_tokens (thinking
# included): 40 tokens a second is slower than Claude writes, and 10 minutes is the SDK's own limit.
TOKENS_PER_SECOND = 40
MAX_TIMEOUT = 600.0


class AnthropicProvider:
    name = "anthropic"
    display_name = "Claude"

    def __init__(
        self,
        models: dict[ModelRole, str],
        *,
        api_key: str,
        max_context: int = 200_000,
        web_search_tool: str = WEB_SEARCH_TOOL,
        web_search_max_uses: int = 5,
        timeout: float = 120.0,
        max_attempts: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 20.0,
        http_client: httpx2.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.models = models
        self.max_context = max_context
        # Claude supports images, server-side web search, JSON schema output, tools and streaming.
        self.capabilities = Capabilities(
            vision=True,
            web_search=True,
            json_schema=True,
            tools=True,
            streaming=True,
            max_context=max_context,
        )
        self.timeout = timeout
        self.web_search_tool = web_search_tool
        self.web_search_max_uses = web_search_max_uses
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._sleep = sleep
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=0, timeout=timeout, http_client=http_client
        )

    async def complete(self, req: CompletionRequest) -> CompletionResult:
        model = self.models[req.role]
        start = time.perf_counter()
        usage = Usage()
        tally = _Tally()
        try:
            params = self._params(req, model)
            for _ in range(MAX_PAUSE_CONTINUATIONS + 1):
                create = functools.partial(self._client.messages.create, **params)
                message = await self._with_retries(create, tally)
                usage.add(_usage(message.usage))
                if message.stop_reason != "pause_turn":
                    break
                # A server-tool loop (web search) hit its iteration limit: send the turn back to continue it.
                content = [block.model_dump(mode="json", exclude_none=True) for block in message.content]
                params = {
                    **params,
                    "messages": [*params["messages"], {"role": "assistant", "content": content}],
                }
        except (ProviderUnavailable, CapabilityMissing) as exc:
            log_model_call(
                req,
                provider=self.name,
                model=model,
                latency_ms=_ms(start),
                usage=usage,
                status=type(exc).__name__,
                attempts=tally.attempts,
            )
            raise
        result = _result(message, req, usage, self.name, model)
        log_model_call(
            req,
            provider=self.name,
            model=model,
            latency_ms=_ms(start),
            usage=usage,
            attempts=tally.attempts,
            stop_reason=result.stop_reason,
        )
        return result

    async def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]:
        """Text deltas, then one `done` with the usage. Retries happen only before the first delta."""
        model = self.models[req.role]
        start = time.perf_counter()
        usage = Usage()
        stop_reason = ""
        status = "ok"
        tally = _Tally()
        try:
            params = self._params(req, model)
            events = await self._with_retries(
                lambda: self._client.messages.create(**params, stream=True), tally
            )
            try:
                async for event in events:
                    if event.type == "message_start":
                        usage = _usage(event.message.usage)
                    elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield StreamEvent("delta", text=event.delta.text)
                    elif event.type == "message_delta":
                        # Counts in message_delta are cumulative for the message.
                        usage.output_tokens = event.usage.output_tokens
                        if event.usage.input_tokens is not None:
                            usage.input_tokens = event.usage.input_tokens
                        if event.usage.cache_read_input_tokens is not None:
                            usage.cache_read_tokens = event.usage.cache_read_input_tokens
                        if event.usage.cache_creation_input_tokens is not None:
                            usage.cache_write_tokens = event.usage.cache_creation_input_tokens
                        stop_reason = event.delta.stop_reason or stop_reason
            except Exception as exc:  # mid-stream errors arrive as SDK errors; never retried
                _raise_unavailable(exc)
            finally:
                await events.close()
        except (ProviderUnavailable, CapabilityMissing) as exc:
            status = type(exc).__name__
            raise
        finally:
            log_model_call(
                req,
                provider=self.name,
                model=model,
                latency_ms=_ms(start),
                usage=usage,
                status=status,
                attempts=tally.attempts,
                stop_reason=stop_reason,
                stream=True,
            )
        yield StreamEvent("done", usage=usage)

    def _params(self, req: CompletionRequest, model: str) -> dict[str, Any]:
        if (capability := missing_capability(self.capabilities, req)) is not None:
            raise CapabilityMissing(capability, self.name)
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": req.max_tokens,
            "messages": _messages(req.messages),
            "timeout": min(max(self.timeout, req.max_tokens / TOKENS_PER_SECOND), MAX_TIMEOUT),
        }
        if req.system:
            params["system"] = [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}]
        if req.response_schema is not None:
            schema = strict_json_schema(req.response_schema)
            params["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
        tools: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in req.tools
        ]
        if req.web_search:
            tools.append(
                {"type": self.web_search_tool, "name": "web_search", "max_uses": self.web_search_max_uses}
            )
        if tools:
            params["tools"] = tools
        return params

    async def _with_retries[R](self, call: Callable[[], Awaitable[R]], tally: _Tally) -> R:
        """Run `call`, retrying transient failures; `tally` counts the attempts."""
        for attempt in range(1, self.max_attempts + 1):
            tally.attempts += 1
            try:
                return await call()
            except anthropic.APIStatusError as exc:
                retryable = exc.status_code in RETRYABLE_STATUS or exc.status_code >= 500
                if exc.response.headers.get("x-should-retry") == "false":
                    retryable = False
                wait = _retry_after(exc.response.headers)
                if not retryable or attempt == self.max_attempts or (wait or 0) > self.max_delay:
                    _raise_unavailable(exc, retry_after=wait)
            except anthropic.APIConnectionError as exc:  # includes timeouts
                wait = None
                if attempt == self.max_attempts:
                    _raise_unavailable(exc)
            except Exception as exc:
                _raise_unavailable(exc)
            delay = wait if wait is not None else self._backoff(attempt)
            log.warning("provider_retry", extra={"provider": self.name, "attempt": attempt, "delay_s": delay})
            await self._sleep(delay)
        raise AssertionError("unreachable")  # the last attempt returns or raises

    def _backoff(self, attempt: int) -> float:
        """Exponential backoff with jitter: about 1 s, then 2 s, between half and all of each step."""
        step = min(self.max_delay, self.base_delay * 2 ** (attempt - 1))
        return step / 2 + random.uniform(0, step / 2)  # noqa: S311  # jitter, not security


@dataclass
class _Tally:
    attempts: int = 0


def _raise_unavailable(exc: Exception, *, retry_after: float | None = None) -> NoReturn:
    """Re-raise any SDK error as ProviderUnavailable, logging only safe details (no provider text)."""
    if isinstance(exc, ProviderUnavailable):
        raise exc
    details: dict[str, Any] = {"provider": "anthropic", "error": type(exc).__name__}
    if isinstance(exc, anthropic.APIStatusError):
        details.update(
            status=exc.status_code, error_type=exc.type, error_code=exc.error_code, request_id=exc.request_id
        )
        message = f"Claude API returned {exc.status_code} ({exc.type or 'error'})"
    elif isinstance(exc, anthropic.APITimeoutError):
        message = "Claude API timed out"
    elif isinstance(exc, anthropic.APIConnectionError):
        message = "Claude API unreachable"
    else:
        message = f"Claude API call failed ({type(exc).__name__})"
    log.warning("provider_error", extra=details)
    raise ProviderUnavailable(message, retry_after=retry_after) from exc


def _retry_after(headers: httpx2.Headers) -> float | None:
    """Seconds to wait from `retry-after-ms` or `retry-after` (seconds or an HTTP date), if sent."""
    if (ms := headers.get("retry-after-ms")) is not None:
        try:
            return max(float(ms) / 1000, 0.0)
        except ValueError:
            pass
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        return max(parsedate_to_datetime(value).timestamp() - time.time(), 0.0)
    except (TypeError, ValueError):
        return None


# The API allows 4 cache breakpoints per request; the system prompt uses one.
MAX_MESSAGE_BREAKPOINTS = 3


def _messages(messages: list[Message]) -> list[dict[str, Any]]:
    """The messages as the API takes them. Parts marked `cache` get a breakpoint; past the limit, only the
    last ones keep theirs (the latest shared prefix is the one worth reading)."""
    converted = [_message(m) for m in messages]
    marked = [block for m in converted for block in m["content"] if block.pop("_cache", False)]
    for block in marked[-MAX_MESSAGE_BREAKPOINTS:]:
        block["cache_control"] = {"type": "ephemeral"}
    return converted


def _message(message: Message) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    for part in message.parts:
        if isinstance(part, ImagePart):
            data = base64.b64encode(part.data).decode()
            content.append(
                {"type": "image", "source": {"type": "base64", "media_type": part.media_type, "data": data}}
            )
        elif part.text:
            block: dict[str, Any] = {"type": "text", "text": part.text}
            if part.cache:
                block["_cache"] = True
            content.append(block)
    return {"role": message.role, "content": content}


def _usage(usage: Any) -> Usage:
    server_tools = getattr(usage, "server_tool_use", None)
    return Usage(
        input_tokens=usage.input_tokens or 0,
        output_tokens=usage.output_tokens or 0,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
        web_search_requests=(getattr(server_tools, "web_search_requests", 0) or 0) if server_tools else 0,
    )


def _result(
    message: SDKMessage, req: CompletionRequest, usage: Usage, provider: str, model: str
) -> CompletionResult:
    texts = [block.text for block in message.content if block.type == "text"]
    tool_calls = [
        ToolCall(id=block.id, name=block.name, input=cast(dict[str, Any], block.input))
        for block in message.content
        if block.type == "tool_use"
    ]
    data: dict[str, Any] | None = None
    if req.response_schema is not None:
        # With server tools, text written around a search can come first; the JSON is the last text block.
        text = texts[-1] if texts else ""
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        data = parsed if isinstance(parsed, dict) else None
    else:
        text = "".join(texts)
    return CompletionResult(
        text=text,
        data=data,
        usage=usage,
        provider=provider,
        model=model,
        stop_reason=message.stop_reason or "",
        tool_calls=tool_calls,
    )


def _ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000
