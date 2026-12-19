"""Trajectory event model and in-process event bus (DB persistence plus SSE fan-out)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

EventKind = Literal["action", "transition", "status", "error"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TrajectoryEvent(BaseModel):
    """One structured event.

    Kinds:
    - "action": a browser action the agent took, such as a link click, mouse click, keypress or scroll.
    - "transition": the game recorded a page change. One transition may follow several actions.
    - "status": the run's lifecycle changed (running, completed, failed, timed_out, cancelled).
    - "error": a recoverable or fatal error.
    """

    experiment_id: str
    run_id: str
    seq: int = 0  # monotonically increasing within a run
    step_index: int = 0  # action index for actions, hop index for transitions
    kind: EventKind
    timestamp: datetime = Field(default_factory=utcnow)
    elapsed_ms: float | None = None  # since run start
    current_page: str | None = None
    action: dict[str, Any] | None = None
    destination_page: str | None = None
    candidate_count: int | None = None
    inference_ms: float | None = None
    browser_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    cost_is_estimate: bool | None = None
    screenshot: str | None = None  # path under /media
    result: str | None = None
    error: str | None = None
    summary: str | None = None  # concise, model-provided decision summary (never chain-of-thought)
    status: str | None = None


class EventBus:
    """Fan-out of live events to SSE subscribers, keyed by experiment id."""

    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, experiment_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=5000)
        self._subs[experiment_id].add(q)
        return q

    def unsubscribe(self, experiment_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subs[experiment_id].discard(q)

    def publish(self, experiment_id: str, message: dict[str, Any]) -> None:
        for q in list(self._subs.get(experiment_id, ())):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                pass


bus = EventBus()
