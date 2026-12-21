"""Admin commands.

    python -m app.admin create-token --name <device> [--qr] [--server-url URL] [--admin]
    python -m app.admin list-tokens
    python -m app.admin revoke-token --name <device>

The token is printed once and only its HMAC is stored. With --qr, a QR code encodes
polymath://connect?server=<url>&token=<token> for the app's onboarding scanner.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.db import ApiToken, make_engine, make_sessionmaker, utcnow
from app.security import generate_token, hash_token


class AdminError(Exception):
    pass


def connect_url(server_url: str, token: str) -> str:
    return "polymath://connect?" + urlencode({"server": server_url.rstrip("/"), "token": token})


async def create_token(
    sm: async_sessionmaker[AsyncSession], settings: Settings, name: str, *, admin: bool = False
) -> str:
    token = generate_token()
    async with sm() as session:
        digest = hash_token(token, settings.token_hash_secret.get_secret_value())
        session.add(ApiToken(name=name, token_hash=digest, is_admin=admin))
        try:
            await session.commit()
        except IntegrityError as exc:
            msg = f"a token named {name!r} already exists; revoke it or pick another name"
            raise AdminError(msg) from exc
    return token


async def list_tokens(sm: async_sessionmaker[AsyncSession]) -> list[ApiToken]:
    async with sm() as session:
        return list(await session.scalars(select(ApiToken).order_by(ApiToken.created_at)))


async def revoke_token(sm: async_sessionmaker[AsyncSession], name: str) -> None:
    async with sm() as session:
        row = await session.scalar(select(ApiToken).where(ApiToken.name == name))
        if row is None:
            raise AdminError(f"no token named {name!r}")
        if row.revoked_at is None:
            row.revoked_at = utcnow()
            # Free the name for a replacement token while keeping the revoked row for the record.
            row.name = f"{name}#revoked-{row.revoked_at:%Y%m%d%H%M%S}"
            await session.commit()


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.admin", description="Polymath backend admin")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("create-token", help="create an access token for a device")
    c.add_argument("--name", required=True, help="device name, e.g. iphone")
    c.add_argument("--qr", action="store_true", help="also print a QR code for the app to scan")
    c.add_argument("--server-url", help="URL the app should use (default: PUBLIC_BASE_URL)")
    c.add_argument("--admin", action="store_true", help="allow admin endpoints such as /v1/admin/usage")
    sub.add_parser("list-tokens", help="list tokens (never shows token values)")
    r = sub.add_parser("revoke-token", help="revoke a device's token")
    r.add_argument("--name", required=True)
    return p


async def _run(args: argparse.Namespace, settings: Settings) -> None:
    engine = make_engine(settings.database_url)
    sm = make_sessionmaker(engine)
    try:
        if args.command == "create-token":
            server = args.server_url or settings.public_base_url
            if args.qr and not server:
                raise AdminError("--qr needs --server-url or PUBLIC_BASE_URL")
            token = await create_token(sm, settings, args.name, admin=args.admin)
            print(f"Token for {args.name} (shown once, store it now):\n{token}")
            if args.qr and server:
                import segno

                url = connect_url(server, token)
                print(f"\nScan in Polymath onboarding, or open: {url}\n")
                segno.make(url, error="m").terminal(compact=True)
        elif args.command == "list-tokens":
            rows = await list_tokens(sm)
            if not rows:
                print("no tokens")
            for t in rows:
                status = f"revoked {t.revoked_at:%Y-%m-%d}" if t.revoked_at else "active"
                used = f"{t.last_used_at:%Y-%m-%d %H:%M}" if t.last_used_at else "never"
                role = "admin" if t.is_admin else "device"
                print(f"{t.name:40} {role:6} {status:18} created {t.created_at:%Y-%m-%d}  last used {used}")
        elif args.command == "revoke-token":
            await revoke_token(sm, args.name)
            print(f"revoked {args.name}")
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        asyncio.run(_run(args, get_settings()))
    except AdminError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
