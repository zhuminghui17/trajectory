"""Deleting an experiment removes its rows and screenshots, needs the run password, and refuses running races."""

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import trajectory.api.app as app_module
import trajectory.storage as storage
from trajectory.config import Settings
from trajectory.database.models import AgentRun, AnalysisResult, Challenge, Experiment, NavigationEvent
from trajectory.database.session import SessionLocal


async def _seed() -> tuple[str, str]:
    async with SessionLocal() as db:
        ch = Challenge(start_page="A", target_page="B", source="custom")
        db.add(ch)
        await db.flush()
        exp = Experiment(name="A → B", challenge_id=ch.id, params={}, status="completed")
        db.add(exp)
        await db.flush()
        run = AgentRun(experiment_id=exp.id, position=0, label="r", architecture="random", track="decision", config={})
        db.add(run)
        await db.flush()
        db.add(NavigationEvent(experiment_id=exp.id, run_id=run.id, seq=1, step_index=0, kind="transition",
                                timestamp=datetime.now(timezone.utc)))
        db.add(AnalysisResult(experiment_id=exp.id, version="1", data={}))
        await db.commit()
        return exp.id, run.id


async def _count(model, exp_id: str) -> int:  # type: ignore[no-untyped-def]
    col = model.id if model is Experiment else model.experiment_id
    async with SessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(model).where(col == exp_id))).scalar_one()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path):  # type: ignore[no-untyped-def]
    s = Settings()
    object.__setattr__(s, "data_dir", tmp_path)
    object.__setattr__(s, "run_password", "secret")
    object.__setattr__(s, "supabase_url", None)
    monkeypatch.setattr(app_module, "settings", s)
    monkeypatch.setattr(storage, "settings", s)
    with TestClient(app_module.app) as c:
        yield c, s


def test_delete_removes_rows_and_local_screenshots(client) -> None:  # type: ignore[no-untyped-def]
    c, s = client
    exp_id, run_id = asyncio.run(_seed())
    shot = s.screenshot_dir / exp_id / run_id / "hop-000.jpg"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"jpeg")

    assert c.delete(f"/api/experiments/{exp_id}").status_code == 401
    r = c.delete(f"/api/experiments/{exp_id}", headers={"X-Run-Password": "secret"})
    assert r.status_code == 200, r.text
    for model in (Experiment, AgentRun, NavigationEvent, AnalysisResult):
        assert asyncio.run(_count(model, exp_id)) == 0
    assert not (s.screenshot_dir / exp_id).exists()
    assert c.get(f"/api/experiments/{exp_id}").status_code == 404
    assert c.delete(f"/api/experiments/{exp_id}", headers={"X-Run-Password": "secret"}).status_code == 404


def test_running_experiment_cannot_be_deleted(client, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    c, _ = client
    monkeypatch.setattr(app_module.app.state.runner, "is_running", lambda _id: True)
    r = c.delete("/api/experiments/whatever", headers={"X-Run-Password": "secret"})
    assert r.status_code == 409
