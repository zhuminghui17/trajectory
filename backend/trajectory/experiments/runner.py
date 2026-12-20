"""Asynchronous experiment runner.

Each agent run is its own asyncio task with its own isolated browser session, deadline and action
budget. A slow, failing or cancelled agent never blocks the others. Analysis runs only after every
run has finished, so it never affects measured execution time.

Database writes never sit on an agent's timed path. Events go to the live stream at once and are
queued for one background writer, which commits whatever has piled up in a single transaction.
Against a hosted Postgres every commit is several network round trips; awaiting them inside the
agent loop showed up as seconds of "overhead" per step in production.
"""

from __future__ import annotations

import asyncio
import logging
import platform
import time
import traceback
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from ..agents.base import AgentContext, Budget, BudgetExceeded
from ..agents.registry import build_agent
from ..browsers.base import BrowserProvider, Viewport
from ..config import settings
from ..database.models import AgentRun, Experiment, NavigationEvent
from ..database.session import SessionLocal
from ..environments.base import Challenge
from ..environments.wiki_race import WikiRaceEnvironment
from .events import EventBus, TrajectoryEvent, bus as default_bus

log = logging.getLogger("trajectory.runner")

TERMINAL = {"completed", "failed", "timed_out", "cancelled"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ExperimentRunner:
    def __init__(self, provider: BrowserProvider, bus: EventBus = default_bus) -> None:
        self.provider = provider
        self.bus = bus
        self._tasks: dict[str, asyncio.Task[None]] = {}
        # One writer for every experiment: SQLite allows one writer at a time, and on Postgres a
        # batch per commit keeps round trips down.
        self._writes: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        self._writer: asyncio.Task[None] | None = None

    def is_running(self, experiment_id: str) -> bool:
        t = self._tasks.get(experiment_id)
        return t is not None and not t.done()

    def start(self, experiment_id: str) -> None:
        if self.is_running(experiment_id):
            raise RuntimeError("Experiment already running")
        self._tasks[experiment_id] = asyncio.create_task(self._run_experiment(experiment_id), name=f"exp-{experiment_id}")

    async def cancel(self, experiment_id: str) -> bool:
        t = self._tasks.get(experiment_id)
        if t is None or t.done():
            return False
        t.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(t), timeout=30)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass
        return True

    async def wait(self, experiment_id: str) -> None:
        t = self._tasks.get(experiment_id)
        if t:
            await asyncio.gather(t, return_exceptions=True)

    # ------------------------------------------------------------------
    def _enqueue(self, op: str, payload: Any) -> None:
        if self._writer is None or self._writer.done():
            self._writer = asyncio.create_task(self._write_loop(), name="db-writer")
        self._writes.put_nowait((op, payload))

    async def _flush(self) -> None:
        """Wait until every queued write is committed (or has failed and been logged)."""
        await self._writes.join()

    async def _write_loop(self) -> None:
        while True:
            batch = [await self._writes.get()]
            while not self._writes.empty():
                batch.append(self._writes.get_nowait())
            try:
                try:
                    await self._apply(batch)
                except Exception:  # noqa: BLE001 - retry one by one so one bad row doesn't drop the rest
                    for item in batch:
                        try:
                            await self._apply([item])
                        except Exception:  # noqa: BLE001
                            log.exception("could not write %s", item[0])
            finally:
                for _ in batch:
                    self._writes.task_done()

    @staticmethod
    async def _apply(batch: list[tuple[str, Any]]) -> None:
        async with SessionLocal() as db:
            for op, payload in batch:
                if op == "event":
                    ev: TrajectoryEvent = payload
                    db.add(NavigationEvent(**ev.model_dump()))
                    if ev.screenshot:
                        run = await db.get(AgentRun, ev.run_id)
                        if run:
                            run.last_screenshot = ev.screenshot
                else:
                    model, id_, fields = payload
                    obj = await db.get(model, id_)
                    if obj is not None:
                        for k, v in fields.items():
                            setattr(obj, k, v)
            await db.commit()

    async def _update(self, model: type, id_: str, **fields: Any) -> None:
        """Queue a row update. Ordered with events; await _flush() when it must be in the database."""
        self._enqueue("update", (model, id_, fields))

    async def _persist_event(self, ev: TrajectoryEvent) -> None:
        self.bus.publish(ev.experiment_id, {"type": "event", "event": ev.model_dump(mode="json")})
        self._enqueue("event", ev)

    async def _run_experiment(self, experiment_id: str) -> None:
        async with SessionLocal() as db:
            exp = (await db.execute(select(Experiment).where(Experiment.id == experiment_id))).unique().scalar_one()
            runs = list(exp.runs)
            challenge = Challenge(exp.challenge.start_page, exp.challenge.target_page, exp.challenge.id)
            params = dict(exp.params or {})
        params.setdefault("runtime", {})
        params["runtime"].update({"python": platform.python_version(), "browser_provider": self.provider.name})
        await self._update(Experiment, experiment_id, status="running", started_at=_now(), params=params)
        self.bus.publish(experiment_id, {"type": "experiment", "status": "running"})

        sem = asyncio.Semaphore(int(params.get("concurrency") or settings.max_concurrency))
        budget = Budget(
            max_actions=int(params.get("max_actions", 60)),
            time_limit_s=float(params.get("time_limit_s", 300)),
            max_cost_usd=params.get("max_cost_usd"),
        )
        viewport = Viewport(**(params.get("viewport") or {}))
        tasks = [
            asyncio.create_task(self._run_agent(experiment_id, run.id, run.architecture, run.label, run.config, challenge, budget, viewport, sem))
            for run in runs
        ]
        final_status = "completed"
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        except asyncio.CancelledError:
            final_status = "cancelled"
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._update(Experiment, experiment_id, status=final_status, finished_at=_now())
        await self._flush()  # analysis and clients reloading the page read these rows
        self.bus.publish(experiment_id, {"type": "experiment", "status": final_status})

        # Post-race analysis (semantic embeddings etc.), outside the measured window.
        try:
            from ..analytics.service import analyze_experiment

            await analyze_experiment(experiment_id)
            self.bus.publish(experiment_id, {"type": "analysis", "status": "ready"})
        except Exception as exc:  # noqa: BLE001
            log.exception("analysis failed")
            self.bus.publish(experiment_id, {"type": "analysis", "status": "failed", "error": str(exc)[:300]})

    async def _run_agent(self, experiment_id: str, run_id: str, architecture: str, label: str, config: dict[str, Any],
                         challenge: Challenge, budget: Budget, viewport: Viewport, sem: asyncio.Semaphore) -> None:
        seq = 0

        async def emit(kind: str, **fields: Any) -> None:
            nonlocal seq
            seq += 1
            ev = TrajectoryEvent(experiment_id=experiment_id, run_id=run_id, seq=seq, kind=kind,  # type: ignore[arg-type]
                                 elapsed_ms=(time.monotonic() - t_start) * 1000 if t_start else None, **fields)
            await self._persist_event(ev)

        async def set_status(status: str, **fields: Any) -> None:
            await self._update(AgentRun, run_id, status=status, **fields)
            await emit("status", status=status, error=fields.get("error"), result=fields.get("outcome_reason"))

        t_start: float | None = None
        session = None
        ctx: AgentContext | None = None
        agent = None
        status, reason, error = "failed", None, None
        try:
            async with sem:
                try:
                    agent = build_agent(architecture, label, config)
                    await self._update(AgentRun, run_id, prompts=agent.prompt_record())
                except Exception as exc:  # noqa: BLE001 (e.g. missing API key)
                    error = f"{exc.__class__.__name__}: {exc}"
                    reason = "agent_unavailable"
                    await set_status("failed", error=error, outcome_reason="agent_unavailable", finished_at=_now())
                    return
                await self._update(AgentRun, run_id, status="starting", started_at=_now())
                session = await self.provider.new_session(viewport, settings.allowed_hosts, cdp=agent.needs_cdp)
                env = WikiRaceEnvironment(session, challenge, settings.wiki_race_url)
                setup0 = time.perf_counter()
                await env.reset()
                setup_ms = (time.perf_counter() - setup0) * 1000
                t_start = time.monotonic()
                ctx = AgentContext(
                    env=env, budget=budget, emit=emit,
                    screenshot_dir=settings.screenshot_dir / experiment_id / run_id,
                    media_prefix=f"/media/screenshots/{experiment_id}/{run_id}",
                    started=t_start,
                )
                await set_status("running")
                shot = await ctx.capture("hop-000")
                await emit("transition", step_index=0, destination_page=challenge.start, result="start",
                           screenshot=shot, browser_ms=setup_ms)
                try:
                    await asyncio.wait_for(agent.run(ctx), timeout=budget.time_limit_s)
                    await ctx.sync_transitions()
                    outcome = await env.outcome()
                    if outcome.success:
                        status, reason = "completed", "reached_target"
                    else:
                        status, reason = "failed", outcome.reason or "agent_stopped"
                except asyncio.TimeoutError:
                    status, reason = "timed_out", "time_limit"
                except BudgetExceeded as be:
                    status, reason = "failed", be.reason
                await ctx.sync_transitions()
        except asyncio.CancelledError:
            status, reason = "cancelled", "cancelled"
        except Exception as exc:  # noqa: BLE001
            status, reason = "failed", "error"
            error = f"{exc.__class__.__name__}: {exc}"[:2000]
            log.warning("run %s failed: %s", run_id, traceback.format_exc())
            if ctx is not None:
                try:
                    await emit("error", error=error)
                except Exception:  # noqa: BLE001
                    pass
        finally:
            fields: dict[str, Any] = {"finished_at": _now(), "outcome_reason": reason, "error": error}
            if ctx is not None:
                try:
                    out = await asyncio.shield(ctx.env.outcome())
                    fields.update(path=out.path, game_time_ms=out.game_time_ms, success=out.success)
                except BaseException:  # noqa: BLE001
                    pass
                s = ctx.stats
                fields.update(
                    wall_time_ms=(time.monotonic() - ctx.started) * 1000,
                    actions=s.actions, transitions=s.transitions, inference_ms=s.inference_ms, browser_ms=s.browser_ms,
                    input_tokens=s.input_tokens, output_tokens=s.output_tokens, cost_usd=s.cost_usd if s.cost_known else None,
                )
            if agent is not None and getattr(agent, "model_versions", None):
                fields["model_versions"] = sorted(agent.model_versions)
            if session is not None:
                try:
                    await asyncio.shield(self.provider.close_session(session))
                except BaseException:  # noqa: BLE001
                    pass
            if status != "failed" or reason != "agent_unavailable":
                try:
                    await asyncio.shield(self._finish(run_id, status, fields, emit))
                except BaseException:  # noqa: BLE001
                    pass

    async def _finish(self, run_id: str, status: str, fields: dict[str, Any], emit: Any) -> None:
        if fields.get("success") is None:
            fields["success"] = False
        await self._update(AgentRun, run_id, status=status, **fields)
        await emit("status", status=status, result=fields.get("outcome_reason"), error=fields.get("error"))
