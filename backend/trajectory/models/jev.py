"""Jev (TypeSafe), a specialized 'System One' decision model.

Routes: TypeSafe directly (POST https://api.typesafe.ai/v1/systemone, model `jev-latest`, key TYPESAFE_API_KEY)
or AI/ML API (POST https://api.aimlapi.com/v1/decisions, model `typesafe/jev`, key AIMLAPI_API_KEY).

A `choice` question takes `criteria` mapping option key → description, with at most 255 options.
Wiki pages often have more links than that, so larger candidate sets go through a two-round
tournament: each chunk of ≤255 picks a winner, then the winners compete in a final round.
Every request counts toward latency, tokens and cost.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import settings
from .base import ModelSpec, ProviderUnavailable, Usage

JEV_MAX_CHOICES = 255


@dataclass
class JevChoice:
    choice: str | None
    confidence: float | None
    usage: Usage
    model_version: str | None
    latency_ms: float
    calls: int


def _chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


class JevModel:
    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec
        if not settings.jev_api_key:
            raise ProviderUnavailable("TYPESAFE_API_KEY (or AIMLAPI_API_KEY) is not set")
        self.key = settings.jev_api_key
        self.url, default_model, self.route = settings.jev_route
        self.model_id = default_model if self.spec.model in (None, "", "typesafe/jev", "jev-latest") else self.spec.model

    async def _ask(self, client: httpx.AsyncClient, state: Any, instructions: str, options: list[str]) -> tuple[str | None, float | None, Usage, str | None]:
        # Option keys must be short and stable. Use indices and put the titles in the descriptions.
        criteria = {f"o{i}": title for i, title in enumerate(options)}
        r = await client.post(
            self.url,
            headers={"Authorization": f"Bearer {self.key}"},
            json={
                "model": self.model_id,
                "state": state,
                "questions": {"next_link": {"type": "choice", "instructions": instructions, "criteria": criteria}},
            },
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Jev {self.route} HTTP {r.status_code}: {r.text[:300]}")
        payload = r.json()
        ans = payload["answers"]["next_link"]
        key = ans.get("choice")
        chosen = options[int(key[1:])] if key and key.startswith("o") and key[1:].isdigit() and int(key[1:]) < len(options) else None
        u = payload.get("usage") or {}
        meta_usage = (payload.get("meta") or {}).get("usage") or {}
        usage = Usage(u.get("input_tokens"), u.get("output_tokens"), meta_usage.get("usd_spent"), cost_is_estimate=False)
        if usage.cost_usd is None:
            usage = self.spec.estimate_cost(usage)
        return chosen, ans.get("confidence"), usage, payload.get("model")

    async def choose(self, current: str, target: str, candidates: list[str], history: list[str]) -> JevChoice:
        state = {"current_page": current, "target_page": target, "pages_visited_so_far": history}
        instructions = (
            f"In a Wikipedia race we must reach the article '{target}' by clicking links. "
            f"We are on '{current}'. Which link should we click next to get closest to '{target}'?"
        )
        total = Usage(0, 0, None, cost_is_estimate=False)
        calls = 0
        version = None
        confidence = None
        t0 = time.perf_counter()

        def add(u: Usage) -> None:
            total.input_tokens = (total.input_tokens or 0) + (u.input_tokens or 0)
            total.output_tokens = (total.output_tokens or 0) + (u.output_tokens or 0)
            if u.cost_usd is not None:
                total.cost_usd = (total.cost_usd or 0) + u.cost_usd
                total.cost_is_estimate = total.cost_is_estimate or u.cost_is_estimate

        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=15.0)) as client:
            pool = candidates
            while len(pool) > JEV_MAX_CHOICES:
                winners = []
                for chunk in _chunks(pool, JEV_MAX_CHOICES):
                    pick, _, u, version = await self._ask(client, state, instructions, chunk)
                    calls += 1
                    add(u)
                    if pick:
                        winners.append(pick)
                pool = winners
            choice, confidence, u, version = await self._ask(client, state, instructions, pool)
            calls += 1
            add(u)
        return JevChoice(choice, confidence, total, version, (time.perf_counter() - t0) * 1000, calls)
