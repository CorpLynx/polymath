"""FastAPI application factory and routers."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api import health, intake, providers
from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker
from app.errors import install_handlers, problem_response
from app.logs import configure_logging
from app.providers.registry import ProviderRegistry
from app.ratelimit import SlidingWindowLimiter
from app.versioning import is_outdated

log = logging.getLogger("polymath.api")


def create_app(
    settings: Settings | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    engine = None
    if sessionmaker is None:
        engine = make_engine(settings.database_url)
        sessionmaker = make_sessionmaker(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title="Polymath", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker
    app.state.providers = ProviderRegistry.from_settings(settings)
    app.state.ai_limiter = SlidingWindowLimiter(settings.ai_requests_per_minute, 60.0)
    install_handlers(app)

    @app.middleware("http")
    async def client_version_gate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        version = request.headers.get("x-client-version")
        # Only the app sends X-Client-Version; curl and admin tools without it are let through.
        if version is not None and request.url.path.startswith("/v1/"):
            try:
                outdated = is_outdated(version, settings.min_client_version)
            except ValueError:
                return problem_response("invalid_request", 400, "X-Client-Version must look like 1.2.3.")
            if outdated:
                return problem_response(
                    "client_outdated",
                    426,
                    f"This server needs app version {settings.min_client_version} or later. "
                    "Update Polymath from TestFlight.",
                )
        return await call_next(request)

    @app.middleware("http")
    async def access_log(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": round((time.perf_counter() - start) * 1000, 1),
            },
        )
        return response

    app.include_router(health.router)
    app.include_router(providers.router)
    app.include_router(intake.router)
    return app
