"""Turns persisted runs and events into an AnalysisResult. Kept separate from agent execution."""

from __future__ import annotations

import logging
from itertools import combinations
from typing import Any

from sqlalchemy import select

from ..config import settings
from ..database.models import AgentRun, AnalysisResult, Experiment, NavigationEvent
from ..database.session import SessionLocal
from . import metrics as m

log = logging.getLogger("trajectory.analysis")
ANALYSIS_VERSION = "1"


async def best_observed_for_challenge(challenge_id: str) -> int | None:
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(AgentRun.path).join(Experiment, AgentRun.experiment_id == Experiment.id)
            .where(Experiment.challenge_id == challenge_id, AgentRun.success.is_(True))
        )).scalars().all()
    lengths = [len(p) - 1 for p in rows if p and len(p) > 1]
    return min(lengths) if lengths else None


async def analyze_experiment(experiment_id: str, semantic: bool = True) -> dict[str, Any]:
    async with SessionLocal() as db:
        exp = (await db.execute(select(Experiment).where(Experiment.id == experiment_id))).unique().scalar_one()
        runs = list(exp.runs)
        start, target = exp.challenge.start_page, exp.challenge.target_page
        events = (await db.execute(
            select(NavigationEvent).where(NavigationEvent.experiment_id == experiment_id).order_by(NavigationEvent.run_id, NavigationEvent.seq)
        )).scalars().all()
        challenge_id = exp.challenge_id

    actions_by_run: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        if ev.kind == "action":
            actions_by_run.setdefault(ev.run_id, []).append(
                {"inference_ms": ev.inference_ms, "browser_ms": ev.browser_ms, "result": ev.result}
            )

    best = await best_observed_for_challenge(challenge_id)

    # Semantic similarity (optional: degrades gracefully).
    sims: dict[str, list[float]] = {}
    semantic_error = None
    if semantic:
        try:
            from .semantic import embed_pages, similarity_series

            pages = {target} | {p for r in runs for p in (r.path or [])}
            vecs = await embed_pages(sorted(pages))
            for r in runs:
                if r.path:
                    sims[r.id] = similarity_series(r.path, target, vecs)
        except Exception as exc:  # noqa: BLE001
            semantic_error = f"{exc.__class__.__name__}: {exc}"[:300]
            log.warning("semantic analysis unavailable: %s", semantic_error)

    per_run: dict[str, Any] = {}
    for r in runs:
        path = r.path or []
        hops = max(0, len(path) - 1)
        acts = actions_by_run.get(r.id, [])
        entry: dict[str, Any] = {
            "run_id": r.id, "label": r.label, "track": r.track, "architecture": r.architecture,
            "status": r.status, "success": bool(r.success), "outcome_reason": r.outcome_reason,
            "path": path, "game_time_ms": r.game_time_ms, "cost_usd": r.cost_usd,
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "temporal": m.to_dict(m.temporal_metrics(r.wall_time_ms, acts, hops)),
            "length": m.to_dict(m.path_length(path, r.actions)),
            "observed_efficiency": m.observed_path_efficiency(hops, best) if r.success else None,
            "revisits": m.to_dict(m.revisit_metrics(path)),
            "semantic": m.to_dict(m.semantic_metrics(sims[r.id])) if r.id in sims else None,
        }
        per_run[r.id] = entry

    pairs = []
    with_paths = [r for r in runs if r.path]
    for a, b in combinations(with_paths, 2):
        full = m.path_similarity(a.path, b.path)
        inner = m.path_similarity(a.path, b.path, exclude_endpoints=True, endpoints=(start, target))
        pairs.append({"a": a.id, "b": b.id, "all_pages": m.to_dict(full), "excluding_endpoints": m.to_dict(inner)})

    data = {
        "version": ANALYSIS_VERSION,
        "experiment_id": experiment_id,
        "start": start,
        "target": target,
        "best_observed_path_length": best,
        "efficiency_note": "Observed efficiency = best successful path length recorded for this challenge / this run's path length. It is not the theoretical shortest path.",
        "semantic_model": None if semantic_error else settings.embedding_model,
        "semantic_error": semantic_error,
        "semantic_note": "Cosine similarity between page summaries and the target summary is a proxy for topical relevance, not graph distance.",
        "runs": per_run,
        "pairs": pairs,
    }
    async with SessionLocal() as db:
        existing = (await db.execute(select(AnalysisResult).where(AnalysisResult.experiment_id == experiment_id))).scalar_one_or_none()
        if existing:
            existing.data = data
            existing.version = ANALYSIS_VERSION
        else:
            db.add(AnalysisResult(experiment_id=experiment_id, version=ANALYSIS_VERSION, data=data))
        await db.commit()
    return data
