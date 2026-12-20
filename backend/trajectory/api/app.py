"""FastAPI application: agents catalog, challenges, experiments, events, analysis, SSE."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import shutil
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sse_starlette.sse import EventSourceResponse

from ..agents.registry import ARCHITECTURES, PRESETS, provider_available
from ..browsers.base import BrowserProvider
from ..browsers.kernel import KernelProvider
from ..browsers.local import LocalPlaywrightProvider
from .. import storage
from ..config import settings
from ..database.models import AgentRun, AnalysisResult, Base, Challenge, Experiment, NavigationEvent
from ..database.session import SessionLocal, engine
from ..experiments.events import bus
from ..experiments.runner import ExperimentRunner

log = logging.getLogger("trajectory.api")
WIKI_API = "https://en.wikipedia.org/w/api.php"


def make_provider() -> BrowserProvider:
    if settings.browser_provider == "kernel":
        if not settings.kernel_api_key:
            raise RuntimeError("BROWSER_PROVIDER=kernel requires KERNEL_API_KEY")
        return KernelProvider(settings.kernel_api_key)
    return LocalPlaywrightProvider(headless=settings.headless)


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    settings.screenshot_dir.mkdir(parents=True, exist_ok=True)
    if settings.database_url.startswith("sqlite"):
        async with engine.begin() as conn:  # dev convenience; Postgres uses `alembic upgrade head`
            await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:  # runs interrupted by a restart cannot resume
        await db.execute(update(Experiment).where(Experiment.status == "running").values(status="failed"))
        await db.execute(update(AgentRun).where(AgentRun.status.in_(["pending", "starting", "running"]))
                         .values(status="failed", outcome_reason="server_restart"))
        await db.commit()
    await storage.ensure_bucket()
    provider = make_provider()
    app.state.provider = provider
    app.state.runner = ExperimentRunner(provider)
    yield
    for exp_id in list(app.state.runner._tasks):
        await app.state.runner.cancel(exp_id)
    await provider.stop()
    await storage.drain()


app = FastAPI(title="Trajectory", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_origin_regex=settings.cors_origin_regex,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _password_required() -> bool:
    return bool(settings.run_password) or not settings.database_url.startswith("sqlite")


async def require_run_password(x_run_password: str | None = Header(default=None)) -> None:
    """Guard for endpoints that spend API credit or launch browsers. Viewing results stays public."""
    if settings.run_password:
        if not x_run_password or not hmac.compare_digest(x_run_password.encode(), settings.run_password.encode()):
            raise HTTPException(401, "Wrong or missing run password")
    elif not settings.database_url.startswith("sqlite"):
        raise HTTPException(503, "Runs are disabled: RUN_PASSWORD is not set on the server")


Guarded = Depends(require_run_password)
settings.screenshot_dir.mkdir(parents=True, exist_ok=True)


@app.get("/media/screenshots/{key:path}", include_in_schema=False)
async def screenshot_file(key: str):  # type: ignore[no-untyped-def]
    """Serve from local disk; otherwise redirect to the Supabase bucket (if configured)."""
    root = settings.screenshot_dir.resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(404)
    if path.is_file():
        return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})
    if storage.enabled():
        return RedirectResponse(storage.public_url(key), status_code=302)
    raise HTTPException(404)


# ------------------------------------------------------------------ schemas
class ChallengeIn(BaseModel):
    start: str
    target: str
    source: str = "custom"


class AgentSpecIn(BaseModel):
    preset_id: str | None = None
    architecture: str | None = None
    label: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class ExperimentIn(BaseModel):
    name: str = ""
    challenge_id: str | None = None
    start: str | None = None
    target: str | None = None
    agents: list[AgentSpecIn]
    max_actions: int = Field(60, ge=1, le=500)
    time_limit_s: float = Field(300, gt=0, le=3600)
    max_cost_usd: float | None = Field(None, ge=0)
    concurrency: int = Field(4, ge=1, le=16)
    viewport: dict[str, int] = Field(default_factory=lambda: {"width": 1280, "height": 800})
    autostart: bool = True


def run_out(r: AgentRun) -> dict[str, Any]:
    return {c.name: getattr(r, c.name) for c in AgentRun.__table__.columns}


def exp_out(e: Experiment, with_runs: bool = True) -> dict[str, Any]:
    d = {c.name: getattr(e, c.name) for c in Experiment.__table__.columns}
    d["challenge"] = {"id": e.challenge.id, "start": e.challenge.start_page, "target": e.challenge.target_page, "source": e.challenge.source}
    if with_runs:
        d["runs"] = [run_out(r) for r in e.runs]
    else:
        d["run_count"] = len(e.runs)
        d["success_count"] = sum(1 for r in e.runs if r.success)
    return d


# ------------------------------------------------------------------ catalog
@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "browser_provider": settings.browser_provider, "run_password_required": _password_required()}


@app.post("/api/auth/check", dependencies=[Guarded])
async def check_password() -> dict[str, Any]:
    return {"ok": True}


@app.get("/api/agents")
async def list_agents() -> dict[str, Any]:
    return {
        "presets": [{**p, "available": provider_available(p["requires"])} for p in PRESETS],
        "architectures": [{"id": k, "track": v.track} for k, v in ARCHITECTURES.items()],
    }


# ------------------------------------------------------------------ challenges
async def canonical_title(title: str) -> str:
    """Resolve redirects/normalization. The game only counts a win on an exact canonical title."""
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": settings.http_user_agent}) as client:
        r = await client.get(WIKI_API, params={"action": "query", "format": "json", "formatversion": "2", "redirects": "1", "titles": title})
        r.raise_for_status()
        pages = r.json().get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or pages[0].get("invalid") or pages[0].get("ns") != 0:
        raise HTTPException(422, f"'{title}' is not a Wikipedia article")
    return pages[0]["title"]


async def get_or_create_challenge(start: str, target: str, source: str = "custom") -> Challenge:
    start_c, target_c = await asyncio.gather(canonical_title(start), canonical_title(target))
    if start_c == target_c:
        raise HTTPException(422, "Start and target must differ")
    async with SessionLocal() as db:
        ch = (await db.execute(select(Challenge).where(Challenge.start_page == start_c, Challenge.target_page == target_c))).scalar_one_or_none()
        if ch is None:
            ch = Challenge(start_page=start_c, target_page=target_c, source=source)
            db.add(ch)
            await db.commit()
            await db.refresh(ch)
        return ch


@app.get("/api/challenges")
async def list_challenges() -> list[dict[str, Any]]:
    async with SessionLocal() as db:
        rows = (await db.execute(select(Challenge).order_by(Challenge.created_at.desc()))).scalars().all()
    return [{"id": c.id, "start": c.start_page, "target": c.target_page, "source": c.source} for c in rows]


@app.post("/api/challenges", dependencies=[Guarded])
async def create_challenge(body: ChallengeIn) -> dict[str, Any]:
    c = await get_or_create_challenge(body.start, body.target, body.source)
    return {"id": c.id, "start": c.start_page, "target": c.target_page, "source": c.source}


@app.get("/api/challenges/daily", dependencies=[Guarded])
async def daily_challenge() -> dict[str, Any]:
    """Read today's race from the game's home page heading ('<start> to <target>')."""
    provider: BrowserProvider = app.state.provider
    from ..browsers.base import Viewport

    session = await provider.new_session(Viewport(), settings.allowed_hosts)
    try:
        await session.page.goto(settings.wiki_race_url, wait_until="networkidle")
        # The heading is "<start> <small>to</small> <target>": split on the <small> element, not on text,
        # so titles that contain " to " still parse.
        heading_el = session.page.locator("main section h2, main h2").first
        parts_by_markup: list[str] = await heading_el.evaluate(
            """el => {
                const parts = []; let cur = '';
                for (const n of el.childNodes) {
                    if (n.nodeName === 'SMALL') { parts.push(cur); cur = ''; } else { cur += n.textContent; }
                }
                parts.push(cur);
                return parts.map(p => p.replace(/\\s+/g, ' ').trim()).filter(Boolean);
            }"""
        )
        heading = " ".join((await heading_el.inner_text()).split())
    finally:
        await provider.close_session(session)
    if len(parts_by_markup) == 2:
        c = await get_or_create_challenge(parts_by_markup[0], parts_by_markup[1], "daily")
        return {"id": c.id, "start": c.start_page, "target": c.target_page, "source": "daily", "heading": heading}
    parts = heading.split(" to ")  # fallback if the markup changes
    for i in range(1, len(parts)):  # titles may themselves contain " to "
        start, target = " to ".join(parts[:i]), " to ".join(parts[i:])
        try:
            c = await get_or_create_challenge(start, target, "daily")
            return {"id": c.id, "start": c.start_page, "target": c.target_page, "source": "daily", "heading": heading}
        except HTTPException:
            continue
    raise HTTPException(502, f"Could not parse today's race from '{heading}'")


# ------------------------------------------------------------------ experiments
@app.post("/api/experiments", dependencies=[Guarded])
async def create_experiment(body: ExperimentIn) -> dict[str, Any]:
    if not body.agents:
        raise HTTPException(422, "Select at least one agent")
    if body.challenge_id:
        async with SessionLocal() as db:
            ch = await db.get(Challenge, body.challenge_id)
        if ch is None:
            raise HTTPException(404, "Challenge not found")
    elif body.start and body.target:
        ch = await get_or_create_challenge(body.start, body.target)
    else:
        raise HTTPException(422, "Provide challenge_id or start/target")

    presets = {p["id"]: p for p in PRESETS}
    runs: list[AgentRun] = []
    labels: dict[str, int] = {}
    for i, spec in enumerate(body.agents):
        if spec.preset_id:
            p = presets.get(spec.preset_id)
            if p is None:
                raise HTTPException(422, f"Unknown preset {spec.preset_id}")
            arch, label, cfg = p["architecture"], spec.label or p["label"], {**p["config"], **spec.config}
        elif spec.architecture in ARCHITECTURES:
            arch, label, cfg = spec.architecture, spec.label or spec.architecture, spec.config
        else:
            raise HTTPException(422, f"Unknown architecture {spec.architecture}")
        labels[label] = labels.get(label, 0) + 1
        if labels[label] > 1:
            label = f"{label} #{labels[label]}"
        runs.append(AgentRun(position=i, label=label, architecture=arch, track=ARCHITECTURES[arch].track, config=cfg))

    tracks = sorted({r.track for r in runs})
    params = {
        "max_actions": body.max_actions, "time_limit_s": body.time_limit_s, "max_cost_usd": body.max_cost_usd,
        "concurrency": body.concurrency, "viewport": body.viewport, "tracks": tracks,
        "comparison": "controlled" if len(tracks) == 1 else "cross_track_exploratory",
        "environment": {"name": "wiki_race", "url": settings.wiki_race_url, "game_max_path": 50},
    }
    async with SessionLocal() as db:
        exp = Experiment(name=body.name or f"{ch.start_page} → {ch.target_page}", challenge_id=ch.id, params=params)
        db.add(exp)
        await db.flush()
        for r in runs:
            r.experiment_id = exp.id
            db.add(r)
        await db.commit()
        exp_id = exp.id
    if body.autostart:
        app.state.runner.start(exp_id)
    return await get_experiment(exp_id)


@app.get("/api/experiments")
async def list_experiments() -> list[dict[str, Any]]:
    async with SessionLocal() as db:
        rows = (await db.execute(select(Experiment).order_by(Experiment.created_at.desc()).limit(200))).unique().scalars().all()
        return [exp_out(e, with_runs=False) for e in rows]


@app.get("/api/experiments/{exp_id}")
async def get_experiment(exp_id: str) -> dict[str, Any]:
    async with SessionLocal() as db:
        e = (await db.execute(select(Experiment).where(Experiment.id == exp_id))).unique().scalar_one_or_none()
        if e is None:
            raise HTTPException(404, "Experiment not found")
        return exp_out(e)


@app.post("/api/experiments/{exp_id}/start", dependencies=[Guarded])
async def start_experiment(exp_id: str) -> dict[str, Any]:
    e = await get_experiment(exp_id)
    if e["status"] != "created":
        raise HTTPException(409, f"Experiment is {e['status']}")
    app.state.runner.start(exp_id)
    return {"ok": True}


@app.post("/api/experiments/{exp_id}/cancel", dependencies=[Guarded])
async def cancel_experiment(exp_id: str) -> dict[str, Any]:
    return {"cancelled": await app.state.runner.cancel(exp_id)}


@app.delete("/api/experiments/{exp_id}", dependencies=[Guarded])
async def delete_experiment(exp_id: str) -> dict[str, Any]:
    """Delete an experiment with its runs, events, analysis and screenshots. Not while it runs."""
    if app.state.runner.is_running(exp_id):
        raise HTTPException(409, "Cancel the experiment before deleting it")
    async with SessionLocal() as db:
        exp = await db.get(Experiment, exp_id)
        if exp is None:
            raise HTTPException(404, "Experiment not found")
        run_ids = list((await db.execute(select(AgentRun.id).where(AgentRun.experiment_id == exp_id))).scalars())
        # Explicit deletes, so this doesn't depend on foreign-key cascades being enabled.
        await db.execute(delete(NavigationEvent).where(NavigationEvent.experiment_id == exp_id))
        await db.execute(delete(AnalysisResult).where(AnalysisResult.experiment_id == exp_id))
        await db.execute(delete(AgentRun).where(AgentRun.experiment_id == exp_id))
        await db.execute(delete(Experiment).where(Experiment.id == exp_id))
        await db.commit()

    root = settings.screenshot_dir.resolve()
    local = (root / exp_id).resolve()
    if local.is_relative_to(root) and local != root and local.is_dir():
        shutil.rmtree(local, ignore_errors=True)
    screenshots_removed: bool | None = None
    if storage.enabled():
        try:
            await storage.delete_folders([f"{exp_id}/{r}" for r in run_ids])
            screenshots_removed = True
        except Exception as exc:  # noqa: BLE001 - the rows are gone either way
            log.warning("Could not delete screenshots for %s: %s", exp_id, exc)
            screenshots_removed = False
    return {"deleted": exp_id, "screenshots_removed": screenshots_removed}


@app.get("/api/experiments/{exp_id}/events")
async def list_events(exp_id: str, run_id: str | None = None) -> list[dict[str, Any]]:
    async with SessionLocal() as db:
        q = select(NavigationEvent).where(NavigationEvent.experiment_id == exp_id)
        if run_id:
            q = q.where(NavigationEvent.run_id == run_id)
        rows = (await db.execute(q.order_by(NavigationEvent.timestamp, NavigationEvent.id))).scalars().all()
    return [{c.name: getattr(r, c.name) for c in NavigationEvent.__table__.columns} for r in rows]


@app.get("/api/experiments/{exp_id}/analysis")
async def get_analysis(exp_id: str, refresh: bool = False, x_run_password: str | None = Header(default=None)) -> dict[str, Any]:
    if refresh:
        await require_run_password(x_run_password)
        from ..analytics.service import analyze_experiment

        return await analyze_experiment(exp_id)
    async with SessionLocal() as db:
        row = (await db.execute(select(AnalysisResult).where(AnalysisResult.experiment_id == exp_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Analysis not ready")
    return row.data


@app.get("/api/experiments/{exp_id}/stream")
async def stream(exp_id: str):  # type: ignore[no-untyped-def]
    """SSE: sends a snapshot first, then live events. Clients reconcile against the snapshot."""
    q = bus.subscribe(exp_id)

    async def gen():  # type: ignore[no-untyped-def]
        try:
            snapshot = await get_experiment(exp_id)
            yield {"event": "snapshot", "data": json.dumps(snapshot, default=str)}
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                yield {"event": msg["type"], "data": json.dumps(msg, default=str)}
        finally:
            bus.unsubscribe(exp_id, q)

    return EventSourceResponse(gen())
