"""Run-password guard: viewing is public, anything that spends credit needs the password."""

import pytest
from fastapi.testclient import TestClient

import trajectory.api.app as app_module
from trajectory.config import Settings


def _client(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> TestClient:
    s = Settings()
    for k, v in overrides.items():
        object.__setattr__(s, k, v)
    monkeypatch.setattr(app_module, "settings", s)
    return TestClient(app_module.app)


def test_wrong_or_missing_password_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(monkeypatch, run_password="secret")
    assert c.post("/api/auth/check").status_code == 401
    assert c.post("/api/auth/check", headers={"X-Run-Password": "nope"}).status_code == 401
    assert c.post("/api/auth/check", headers={"X-Run-Password": "secret"}).status_code == 200
    assert c.post("/api/experiments/x/cancel").status_code == 401
    assert c.get("/api/health").json()["run_password_required"] is True


def test_postgres_without_password_closes_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(monkeypatch, run_password=None, database_url="postgresql+asyncpg://u:p@h/db")
    assert c.post("/api/auth/check").status_code == 503


def test_local_sqlite_without_password_is_open(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(monkeypatch, run_password=None, database_url="sqlite+aiosqlite:///x.db")
    assert c.post("/api/auth/check").status_code == 200


def test_railway_database_url_is_rewritten(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host:5432/railway")
    assert Settings().database_url == "postgresql+asyncpg://u:p@host:5432/railway"
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@host/db")
    assert Settings().database_url == "postgresql+asyncpg://u:p@host/db"
