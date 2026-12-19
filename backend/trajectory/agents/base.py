"""Unified agent interface and the harness context every agent runs inside.

The harness, not the agent, enforces budgets, records events, captures screenshots and
detects page transitions from the game's own state. Agents only decide and act.
"""

from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from .. import storage
from ..environments.base import Observation
from ..environments.wiki_race import WikiRaceEnvironment

Track = Literal["decision", "browser", "vision"]


class BudgetExceeded(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Budget:
    max_actions: int = 60
    time_limit_s: float = 300.0
    max_cost_usd: float | None = None


@dataclass
class AgentStats:
    actions: int = 0
    transitions: int = 0
    inference_ms: float = 0.0
    browser_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    cost_known: bool = False


@dataclass
class AgentContext:
    env: WikiRaceEnvironment
    budget: Budget
    emit: Callable[..., Awaitable[None]]  # emit(kind, **fields)
    screenshot_dir: Path
    media_prefix: str
    started: float = field(default_factory=time.monotonic)
    stats: AgentStats = field(default_factory=AgentStats)
    _known_path_len: int = 1
    screenshots_enabled: bool = True

    def elapsed_ms(self) -> float:
        return (time.monotonic() - self.started) * 1000

    def check_budget(self) -> None:
        if self.stats.actions >= self.budget.max_actions:
            raise BudgetExceeded("max_actions")
        if self.budget.max_cost_usd is not None and self.stats.cost_known and self.stats.cost_usd >= self.budget.max_cost_usd:
            raise BudgetExceeded("max_cost")

    def add_usage(self, inference_ms: float | None, input_tokens: int | None, output_tokens: int | None, cost: float | None) -> None:
        self.stats.inference_ms += inference_ms or 0
        self.stats.input_tokens += input_tokens or 0
        self.stats.output_tokens += output_tokens or 0
        if cost is not None:
            self.stats.cost_usd += cost
            self.stats.cost_known = True

    async def capture(self, label: str) -> str | None:
        if not self.screenshots_enabled:
            return None
        try:
            self.screenshot_dir.mkdir(parents=True, exist_ok=True)
            name = f"{label}.jpg"
            data = await self.env.session.screenshot(path=str(self.screenshot_dir / name))
            media_path = f"{self.media_prefix}/{name}"
            storage.upload_in_background(media_path.removeprefix("/media/screenshots/"), data)
            return media_path
        except Exception:  # noqa: BLE001
            return None

    async def record_action(self, action: dict[str, Any], *, current_page: str | None, browser_ms: float | None,
                            inference_ms: float | None = None, candidate_count: int | None = None,
                            usage: tuple[int | None, int | None, float | None, bool | None] | None = None,
                            result: str | None = None, error: str | None = None, summary: str | None = None,
                            screenshot: str | None = None) -> None:
        self.stats.actions += 1
        self.stats.browser_ms += browser_ms or 0
        in_tok, out_tok, cost, est = usage or (None, None, None, None)
        await self.emit(
            "action",
            step_index=self.stats.actions,
            current_page=current_page,
            action=action,
            candidate_count=candidate_count,
            inference_ms=inference_ms,
            browser_ms=browser_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            cost_is_estimate=est,
            result=result,
            error=error,
            summary=summary,
            screenshot=screenshot,
        )

    async def sync_transitions(self) -> list[str]:
        """Read the game's path and emit a transition event for each newly recorded hop."""
        path = await self.env.current_path()
        new_hops = []
        while self._known_path_len < len(path):
            i = self._known_path_len
            self.stats.transitions += 1
            shot = await self.capture(f"hop-{i:03d}") if i == len(path) - 1 else None
            await self.emit(
                "transition",
                step_index=i,
                current_page=path[i - 1],
                destination_page=path[i],
                result="target" if path[i] == self.env.challenge.target else "page",
                screenshot=shot,
            )
            new_hops.append(path[i])
            self._known_path_len += 1
        return new_hops

    async def observe(self, with_candidates: bool = True) -> Observation:
        return await self.env.observe(with_candidates=with_candidates)


class Agent(abc.ABC):
    """Base class. Subclasses declare their track and implement `run`."""

    track: Track
    architecture: str

    def __init__(self, label: str, config: dict[str, Any] | None = None) -> None:
        self.label = label
        self.config = config or {}

    def describe(self) -> dict[str, Any]:
        return {"label": self.label, "track": self.track, "architecture": self.architecture, "config": self.config}

    def prompt_record(self) -> dict[str, Any] | None:
        """Prompts and templates used, stored with the run for reproducibility."""
        return None

    @property
    def needs_cdp(self) -> bool:
        return False

    @abc.abstractmethod
    async def run(self, ctx: AgentContext) -> None:
        """Act until the game is finished. Raise BudgetExceeded to stop early."""
