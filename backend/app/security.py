"""Bearer-token auth. Tokens are random, shown once at creation, and stored as HMAC-SHA256 digests."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import ApiToken, get_session, utcnow
from app.errors import ProblemError

TOKEN_PREFIX = "pm_"  # noqa: S105  # a prefix, not a secret


def generate_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str, secret: str) -> str:
    return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Principal:
    token_id: uuid.UUID
    name: str
    is_admin: bool


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        raise ProblemError("unauthorized", 401, headers={"WWW-Authenticate": "Bearer"})
    return value.strip()


async def require_token(
    request: Request, session: Annotated[AsyncSession, Depends(get_session)]
) -> Principal:
    settings: Settings = request.app.state.settings
    digest = hash_token(_bearer(request), settings.token_hash_secret.get_secret_value())
    row = await session.scalar(
        select(ApiToken).where(ApiToken.token_hash == digest, ApiToken.revoked_at.is_(None))
    )
    if row is None:
        raise ProblemError("unauthorized", 401, headers={"WWW-Authenticate": "Bearer"})
    row.last_used_at = utcnow()
    await session.commit()
    return Principal(token_id=row.id, name=row.name, is_admin=row.is_admin)


async def require_admin(principal: Annotated[Principal, Depends(require_token)]) -> Principal:
    if not principal.is_admin:
        raise ProblemError("unauthorized", 403, "This endpoint needs an admin token.")
    return principal


CurrentToken = Annotated[Principal, Depends(require_token)]
