"""Saved model replies of a stage that hasn't finished yet, so a retry or a worker restart reuses the calls
that already succeeded instead of paying for them again (spec build-cost-reduction, Requirement 7).

A call is keyed by a hash of everything that decides its reply: the prompt and its version, the provider and
model, the stage and critic round, the rendered system prompt and messages, and the output schema. A retry
with different inputs (new reviewer notes, an earlier draft) gets a new key and a new call. Only the
validated output is saved, never the prompt, and a stage's calls are deleted once the stage's output is saved.
Saving is best effort: a database problem never fails the build, it only means the call is made again.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import JobCall
from app.providers.base import CompletionRequest, ImagePart

log = logging.getLogger("polymath.pipeline")


class CallStore(Protocol):
    async def get(self, stage: str, key: str) -> dict[str, Any] | None: ...

    async def put(self, stage: str, key: str, result: dict[str, Any]) -> None: ...

    async def clear(self, stage: str) -> None: ...


def call_key(req: CompletionRequest, provider: str, model: str) -> str:
    """A hash of everything that decides the call's reply."""
    messages = [
        [
            message.role,
            [
                hashlib.sha256(part.data).hexdigest() if isinstance(part, ImagePart) else part.text
                for part in message.parts
            ],
        ]
        for message in req.messages
    ]
    schema = req.response_schema.__name__ if req.response_schema is not None else ""
    identity = [req.prompt_name, req.prompt_version, provider, model, req.stage, req.round, schema]
    payload = json.dumps([identity, req.system, messages], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass
class MemoryCallStore:
    """For builds without a database (the eval harness): keeps calls across retries within one run."""

    saved: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)

    async def get(self, stage: str, key: str) -> dict[str, Any] | None:
        return self.saved.get((stage, key))

    async def put(self, stage: str, key: str, result: dict[str, Any]) -> None:
        self.saved[(stage, key)] = result

    async def clear(self, stage: str) -> None:
        self.saved = {k: v for k, v in self.saved.items() if k[0] != stage}


class JobCallStore:
    """Saves a job's calls in `job_calls`, so they outlive a worker restart. `lock` is the run's write lock
    (`JobStore.lock`), so these writes never interleave with the job's own, even on a shared connection."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        job_id: str,
        lock: asyncio.Lock | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.job_id = job_id
        self.lock = lock or asyncio.Lock()

    async def get(self, stage: str, key: str) -> dict[str, Any] | None:
        try:
            async with self.lock, self.sessionmaker() as session:
                row = await session.get(JobCall, (self.job_id, key))
                return row.result if row is not None and row.stage == stage else None
        except Exception:
            log.warning("couldn't read a saved call", extra={"job_id": self.job_id}, exc_info=True)
            return None

    async def put(self, stage: str, key: str, result: dict[str, Any]) -> None:
        try:
            async with self.lock, self.sessionmaker() as session:
                await session.merge(JobCall(job_id=self.job_id, key=key, stage=stage, result=result))
                await session.commit()
        except Exception:
            log.warning("couldn't save a call", extra={"job_id": self.job_id}, exc_info=True)

    async def clear(self, stage: str) -> None:
        try:
            async with self.lock, self.sessionmaker() as session:
                await session.execute(
                    delete(JobCall).where(JobCall.job_id == self.job_id, JobCall.stage == stage)
                )
                await session.commit()
        except Exception:
            log.warning("couldn't delete saved calls", extra={"job_id": self.job_id}, exc_info=True)
