"""arq worker entry: `arq app.worker.WorkerSettings`.

Course builds and later-module generation run here from M3 on. M0 registers a `ping` job so the
queue can be checked end to end.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.config import get_settings
from app.logs import configure_logging

log = logging.getLogger("polymath.worker")


async def ping(ctx: dict[str, Any]) -> str:
    return "pong"


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging(get_settings().log_level)
    log.info("worker started")


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
