"""Environment interface. Game-agnostic: agents, runners and analytics only see these types."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any

from ..browsers.base import BrowserSession


@dataclass(frozen=True)
class Challenge:
    start: str
    target: str
    challenge_id: str | None = None


@dataclass
class Observation:
    current_page: str
    target_page: str
    path: list[str]
    candidates: list[str] = field(default_factory=list)  # structured actions (decision track only)
    done: bool = False
    success: bool = False


@dataclass
class TransitionRecord:
    from_page: str
    to_page: str
    hop_index: int
    game_elapsed_ms: int | None = None


@dataclass
class GameOutcome:
    finished: bool
    success: bool
    reason: str | None  # "reached_target", "game_hop_limit", "gave_up", None
    path: list[str]
    game_time_ms: int | None
    raw_state: dict[str, Any] | None = None


class Environment(abc.ABC):
    """Wraps one isolated browser session running one challenge."""

    session: BrowserSession
    challenge: Challenge

    @abc.abstractmethod
    async def reset(self) -> Observation: ...

    @abc.abstractmethod
    async def observe(self, with_candidates: bool = True) -> Observation: ...

    @abc.abstractmethod
    async def outcome(self) -> GameOutcome: ...

    @abc.abstractmethod
    async def close(self) -> None: ...
