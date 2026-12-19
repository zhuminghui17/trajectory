"""OpenAI, Anthropic and Gemini JSON-output adapters over plain HTTPS (httpx).

Plain HTTP keeps the dependency surface small and makes request and response capture explicit.
Model ids are configuration: pass any id the provider serves.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from ..config import settings
from .base import JsonCompletion, JsonModel, ModelSpec, ProviderUnavailable, Usage

TIMEOUT = httpx.Timeout(90.0, connect=15.0)


def _raise_for_status(r: httpx.Response, provider: str) -> None:
    if r.status_code >= 400:
        raise RuntimeError(f"{provider} HTTP {r.status_code}: {r.text[:400]}")


def _require(key: str | None, name: str) -> str:
    if not key:
        raise ProviderUnavailable(f"{name} is not set")
    return key


class OpenAIModel(JsonModel):
    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec
        self.key = _require(settings.openai_api_key, "OPENAI_API_KEY")

    async def complete_json(self, system: str, user: str, schema: dict[str, Any], schema_name: str) -> JsonCompletion:
        body: dict[str, Any] = {
            "model": self.spec.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": schema_name, "schema": schema, "strict": True}},
        }
        if self.spec.temperature is not None and not self.spec.extra.get("no_temperature"):
            body["temperature"] = self.spec.temperature
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json=body,
            )
        latency = (time.perf_counter() - t0) * 1000
        _raise_for_status(r, "OpenAI")
        payload = r.json()
        text = payload["choices"][0]["message"].get("content") or "{}"
        u = payload.get("usage") or {}
        usage = self.spec.estimate_cost(Usage(u.get("prompt_tokens"), u.get("completion_tokens")))
        return JsonCompletion(json.loads(text), usage, payload.get("model"), latency, text)


class AnthropicModel(JsonModel):
    """Claude through the official SDK, with structured outputs (`output_config.format`).

    Current Claude models reject forced `tool_choice` and non-default `temperature`, so neither is sent.
    `extra.effort` (low|medium|high|xhigh|max) sets how much the model thinks before choosing.
    Refusals are reported as errors. Server-side fallbacks are deliberately not enabled: a silent
    switch to another model would make the benchmark result describe the wrong model.
    """

    def __init__(self, spec: ModelSpec) -> None:
        import anthropic

        self.spec = spec
        key = _require(settings.anthropic_api_key, "ANTHROPIC_API_KEY")
        # Pin the base URL so a stray ANTHROPIC_BASE_URL in the shell can't redirect benchmark traffic.
        self.client = anthropic.AsyncAnthropic(api_key=key, base_url="https://api.anthropic.com", max_retries=2)

    async def complete_json(self, system: str, user: str, schema: dict[str, Any], schema_name: str) -> JsonCompletion:
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": schema}}
        if self.spec.extra.get("effort"):
            output_config["effort"] = self.spec.extra["effort"]
        t0 = time.perf_counter()
        resp = await self.client.messages.create(
            model=self.spec.model,
            max_tokens=int(self.spec.extra.get("max_tokens", 8000)),  # thinking counts toward this
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config=output_config,
        )
        latency = (time.perf_counter() - t0) * 1000
        usage = self.spec.estimate_cost(Usage(resp.usage.input_tokens, resp.usage.output_tokens))
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"Model declined (refusal{': ' + resp.stop_details.category if resp.stop_details and resp.stop_details.category else ''})")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Hit max_tokens before answering")
        text = next((b.text for b in resp.content if b.type == "text"), "{}")
        return JsonCompletion(json.loads(text), usage, resp.model, latency, text)


class GeminiModel(JsonModel):
    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec
        self.key = _require(settings.gemini_api_key, "GEMINI_API_KEY")

    async def complete_json(self, system: str, user: str, schema: dict[str, Any], schema_name: str) -> JsonCompletion:
        gemini_schema = {k: v for k, v in schema.items() if k != "additionalProperties"}
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": gemini_schema},
        }
        if self.spec.temperature is not None:
            body["generationConfig"]["temperature"] = self.spec.temperature
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.spec.model}:generateContent",
                headers={"x-goog-api-key": self.key},
                json=body,
            )
        latency = (time.perf_counter() - t0) * 1000
        _raise_for_status(r, "Gemini")
        payload = r.json()
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        u = payload.get("usageMetadata") or {}
        usage = self.spec.estimate_cost(Usage(u.get("promptTokenCount"), u.get("candidatesTokenCount")))
        return JsonCompletion(json.loads(text), usage, payload.get("modelVersion"), latency, text)


def build_json_model(spec: ModelSpec) -> JsonModel:
    if spec.provider == "openai":
        return OpenAIModel(spec)
    if spec.provider == "anthropic":
        return AnthropicModel(spec)
    if spec.provider == "gemini":
        return GeminiModel(spec)
    raise ValueError(f"Unknown JSON model provider: {spec.provider}")
