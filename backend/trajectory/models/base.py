"""Model provider interface. Agents depend on this, never on a vendor SDK."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None  # None means not measurable
    cost_is_estimate: bool = True


@dataclass
class JsonCompletion:
    data: dict[str, Any]
    usage: Usage
    model_version: str | None
    latency_ms: float
    raw_text: str | None = None


@dataclass
class ModelSpec:
    provider: str  # openai | anthropic | gemini | jev
    model: str
    temperature: float | None = 0.0
    # Optional prices (USD per 1M tokens) used for *estimated* cost. Leave unset to report no cost.
    price_input_per_m: float | None = None
    price_output_per_m: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def estimate_cost(self, usage: Usage) -> Usage:
        if usage.cost_usd is None and self.price_input_per_m is not None and usage.input_tokens is not None:
            usage.cost_usd = (usage.input_tokens * self.price_input_per_m + (usage.output_tokens or 0) * (self.price_output_per_m or 0)) / 1e6
            usage.cost_is_estimate = True
        return usage


class ProviderUnavailable(RuntimeError):
    """Raised when a provider has no API key or optional dependency configured."""


class JsonModel(abc.ABC):
    """A general-purpose LLM that can return a JSON object matching a schema."""

    spec: ModelSpec

    @abc.abstractmethod
    async def complete_json(self, system: str, user: str, schema: dict[str, Any], schema_name: str) -> JsonCompletion: ...
