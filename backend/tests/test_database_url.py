"""Hosted-Postgres URL handling (Supabase poolers, sslmode)."""

from trajectory.database.session import engine_options

POOLER = "aws-0-us-east-1.pooler.supabase.com"


def test_supabase_session_pooler_gets_ssl_and_keeps_statement_cache() -> None:
    url, args = engine_options(f"postgresql+asyncpg://postgres.abc:p%40ss@{POOLER}:5432/postgres")
    assert args == {"ssl": "require"}
    assert url == f"postgresql+asyncpg://postgres.abc:p%40ss@{POOLER}:5432/postgres"  # password escaping kept


def test_supabase_transaction_pooler_disables_prepared_statement_cache() -> None:
    _, args = engine_options(f"postgresql+asyncpg://postgres.abc:pw@{POOLER}:6543/postgres")
    assert args["statement_cache_size"] == 0
    a, b = args["prepared_statement_name_func"](), args["prepared_statement_name_func"]()
    assert a != b


def test_sslmode_query_becomes_asyncpg_ssl() -> None:
    url, args = engine_options("postgresql+asyncpg://u:pw@db.example.com/db?sslmode=verify-full&application_name=x")
    assert args == {"ssl": "verify-full"}
    assert "sslmode" not in url and "application_name=x" in url


def test_pgbouncer_flag_and_sqlite_untouched() -> None:
    _, args = engine_options("postgresql+asyncpg://u:pw@h:6432/db?pgbouncer=true")
    assert args["statement_cache_size"] == 0
    assert engine_options("sqlite+aiosqlite:///x.db") == ("sqlite+aiosqlite:///x.db", {})
