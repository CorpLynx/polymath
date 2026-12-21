"""RFC 9457 problem responses (`application/problem+json`) with the spec's fixed `type` slugs."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("polymath.errors")

PROBLEM_JSON = "application/problem+json"

# Slugs from the spec, plus three generic ones for cases it doesn't name (see DECISIONS.md).
TITLES: dict[str, str] = {
    "unauthorized": "Missing, wrong or revoked access token",
    "client_outdated": "This app version is too old",
    "schema_unsupported": "Course package version not supported",
    "invalid_brief": "The brief has invalid fields",
    "topic_declined": "This course can't be built",
    "capability_missing": "The provider can't do this",
    "rate_limited": "Too many requests",
    "budget_exceeded": "Build would exceed its token budget",
    "job_not_found": "Build not found",
    "provider_unavailable": "AI provider unavailable",
    "stage_failed": "A build stage failed",
    "invalid_request": "The request is invalid",
    "not_found": "Not found",
    "internal_error": "Something went wrong on the server",
}


class ProblemError(Exception):
    def __init__(
        self,
        type_: str,
        status: int,
        detail: str | None = None,
        *,
        errors: list[dict[str, Any]] | None = None,
        retry_after: int | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        if type_ not in TITLES:
            raise ValueError(f"unknown problem type {type_!r}")
        super().__init__(detail or TITLES[type_])
        self.type = type_
        self.status = status
        self.detail = detail
        self.errors = errors
        self.retry_after = retry_after
        self.headers = headers or {}


def problem_response(
    type_: str,
    status: int,
    detail: str | None = None,
    *,
    errors: list[dict[str, Any]] | None = None,
    retry_after: int | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {"type": type_, "title": TITLES[type_], "status": status}
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    if retry_after is not None:
        body["retryAfter"] = retry_after
        headers = {**(headers or {}), "Retry-After": str(retry_after)}
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemError)
    async def _problem(_: Request, exc: ProblemError) -> JSONResponse:
        return problem_response(
            exc.type,
            exc.status,
            exc.detail,
            errors=exc.errors,
            retry_after=exc.retry_after,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return problem_response("invalid_request", 422, errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        type_ = "not_found" if exc.status_code == 404 else "invalid_request"
        detail = exc.detail if isinstance(exc.detail, str) and exc.status_code != 404 else None
        return problem_response(type_, exc.status_code, detail)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Never leak stack traces, provider text or keys; the log has the details.
        log.exception("unhandled error", extra={"path": request.url.path})
        return problem_response("internal_error", 500)
