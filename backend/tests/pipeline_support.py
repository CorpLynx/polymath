"""Shared setup for build tests: a mock-mode API with an in-memory queue and event bus, and the services a worker
run uses (FakeProvider, fixed sources, no network)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin import create_token
from app.config import Settings
from app.events import MemoryEventBus
from app.main import create_app
from app.pipeline.build import BuildServices
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.queue import MemoryQueue
from app.sources.cache import MemoryCache

BRIEF: dict[str, Any] = {
    "topic": "Intro chemistry",
    "scope": "From atoms to balancing reactions",
    "goal": "Pass my first-year chemistry exam",
    "level": "beginner",
    "dailyMinutes": 20,
    "formats": ["read", "watch", "practice"],
}


def refuse_network(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"a mock build made a network request: {request.url}")


@dataclass
class Harness:
    client: httpx.AsyncClient
    services: BuildServices
    queue: MemoryQueue
    bus: MemoryEventBus
    provider: FakeProvider
    settings: Settings
    sessionmaker: async_sessionmaker[AsyncSession]
    auth: dict[str, str]

    async def start(self, brief: dict[str, Any] | None = None, **extra: Any) -> str:
        response = await self.client.post(
            "/v1/builds", json={"brief": brief or BRIEF, **extra}, headers=self.auth
        )
        assert response.status_code == 202, response.text
        job_id: str = response.json()["jobId"]
        return job_id

    async def job(self, job_id: str) -> dict[str, Any]:
        response = await self.client.get(f"/v1/builds/{job_id}", headers=self.auth)
        assert response.status_code == 200, response.text
        data: dict[str, Any] = response.json()
        return data

    async def events(
        self, job_id: str, last_event_id: str | None = None
    ) -> list[tuple[str, str, dict[str, Any]]]:
        headers = dict(self.auth)
        if last_event_id is not None:
            headers["Last-Event-ID"] = last_event_id
        response = await self.client.get(f"/v1/builds/{job_id}/events", headers=headers)
        assert response.status_code == 200, response.text
        return parse_sse(response.text)

    async def token(self, name: str) -> dict[str, str]:
        token = await create_token(self.sessionmaker, self.settings, name)
        return {"Authorization": f"Bearer {token}"}


def parse_sse(text: str) -> list[tuple[str, str, dict[str, Any]]]:
    """(id, event, data) for each event; comments (pings) are skipped."""
    events = []
    for block in text.strip().split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if line.startswith(":"):
                continue
            key, _, value = line.partition(": ")
            fields[key] = value
        if "event" in fields:
            events.append((fields.get("id", ""), fields["event"], json.loads(fields["data"])))
    return events


async def harness(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> AsyncIterator[Harness]:
    queue, bus, provider = MemoryQueue(), MemoryEventBus(), FakeProvider()
    app = create_app(settings, sessionmaker, queue=queue, bus=bus)
    http = httpx.AsyncClient(transport=httpx.MockTransport(refuse_network))
    services = BuildServices(
        sessionmaker=sessionmaker,
        settings=settings,
        providers=ProviderRegistry.from_settings(settings),
        bus=bus,
        queue=queue,
        http=http,
        cache=MemoryCache(),
        adapters=[],
        mock_provider=provider,
    )
    token = await create_token(sessionmaker, settings, "iphone")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield Harness(
            client,
            services,
            queue,
            bus,
            provider,
            settings,
            sessionmaker,
            {"Authorization": f"Bearer {token}"},
        )
    await http.aclose()
