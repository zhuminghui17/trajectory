from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from ..config import settings

_SSL_MODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}


def engine_options(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Turn a hosted-Postgres URL (Supabase, Railway, Neon) into what SQLAlchemy + asyncpg accept.

    - libpq's `sslmode=...` is not an asyncpg argument: it becomes `ssl=...`.
    - Supabase hosts get `ssl=require` when the URL doesn't say otherwise.
    - Transaction-mode poolers (Supabase on port 6543, PgBouncer) can't keep prepared statements
      across transactions, so asyncpg's statement cache is turned off and statement names are unique.
    """
    url = make_url(raw_url)
    connect_args: dict[str, Any] = {}
    if not url.drivername.startswith("postgresql"):
        return raw_url, connect_args

    query = dict(url.query)
    sslmode = query.pop("sslmode", None)
    host = url.host or ""
    if isinstance(sslmode, str) and sslmode in _SSL_MODES:
        connect_args["ssl"] = sslmode
    elif host.endswith((".supabase.com", ".supabase.co")):
        connect_args["ssl"] = "require"

    pgbouncer = str(query.pop("pgbouncer", "")).lower() == "true"
    if pgbouncer or (host.endswith(".pooler.supabase.com") and url.port == 6543):
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_name_func"] = lambda: f"__asyncpg_{uuid4()}__"

    return url.set(query=query).render_as_string(hide_password=False), connect_args


def make_engine(**kwargs: Any) -> AsyncEngine:
    url, connect_args = engine_options(settings.database_url)
    return create_async_engine(url, connect_args=connect_args, pool_pre_ping=not url.startswith("sqlite"), **kwargs)


engine = make_engine()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
