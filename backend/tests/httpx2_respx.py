"""respx for the Anthropic SDK. The SDK (2.x) sends HTTP through httpx2, the maintained fork of httpx, which respx
doesn't patch. This transport converts each httpx2 request to an httpx one, answers it from a respx router (so
tests use respx routes, side effects and call records as usual) and converts the response back.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import httpx2
import respx


class RespxTransport(httpx2.AsyncBaseTransport):
    def __init__(self, router: respx.MockRouter) -> None:
        self.router = router

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body = await request.aread()
        mirrored = httpx.Request(
            request.method, str(request.url), headers=list(request.headers.multi_items()), content=body
        )
        try:
            response = await self.router.async_handler(mirrored)
        except httpx.ConnectError as exc:
            raise httpx2.ConnectError(str(exc), request=request) from exc
        content = await response.aread()
        return httpx2.Response(
            response.status_code,
            headers=list(response.headers.multi_items()),
            content=content,
            request=request,
        )


def client_for(router: respx.MockRouter) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=RespxTransport(router))


def message(
    text: str,
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 100,
    output_tokens: int = 20,
    cache_read: int = 0,
    cache_write: int = 0,
    content: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A Messages API response body."""
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": content if content is not None else [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_write,
        },
    }


def error(status: int, type_: str, text: str, headers: dict[str, str] | None = None) -> httpx.Response:
    body = {"type": "error", "error": {"type": type_, "message": text}, "request_id": "req_test"}
    return httpx.Response(status, json=body, headers=headers)


def sse(*events: dict[str, Any]) -> httpx.Response:
    """A streamed Messages API response."""
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def request_body(route: respx.Route, index: int = -1) -> dict[str, Any]:
    call = route.calls[index]
    body: dict[str, Any] = json.loads(call.request.content)
    return body
