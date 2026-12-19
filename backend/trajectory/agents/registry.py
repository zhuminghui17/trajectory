"""Catalog of agent architectures and preset configurations, plus the factory."""

from __future__ import annotations

from typing import Any

from ..config import settings
from .base import Agent
from .browser_use_agent import BrowserUseAgent
from .computer_use import AnthropicComputerUseAgent
from .decision import JevAgent, LLMDecisionAgent, RandomAgent

ARCHITECTURES: dict[str, type[Agent]] = {
    "random": RandomAgent,
    "llm_decision": LLMDecisionAgent,
    "jev": JevAgent,
    "computer_use_anthropic": AnthropicComputerUseAgent,
    "browser_use": BrowserUseAgent,
}

# Presets are only defaults. Any model id the provider serves can be passed in `config.model.model`.
PRESETS: list[dict[str, Any]] = [
    {"id": "random", "label": "Random baseline (no AI)", "architecture": "random", "track": "decision", "config": {}, "requires": None},
    {"id": "claude-decision", "label": "Claude Sonnet 5.5 · decision", "architecture": "llm_decision", "track": "decision",
     "config": {"model": {"provider": "anthropic", "model": "claude-sonnet-5-5", "extra": {"effort": "low"}}}, "requires": "anthropic"},
    {"id": "claude-haiku-decision", "label": "Claude Haiku 5.5 · decision", "architecture": "llm_decision", "track": "decision",
     "config": {"model": {"provider": "anthropic", "model": "claude-haiku-5-5", "extra": {"effort": "low"}}}, "requires": "anthropic"},
    {"id": "openai-decision", "label": "GPT-5.4 mini · decision", "architecture": "llm_decision", "track": "decision",
     "config": {"model": {"provider": "openai", "model": "gpt-5.4-mini", "temperature": None}}, "requires": "openai"},
    {"id": "gemini-decision", "label": "Gemini Flash · decision", "architecture": "llm_decision", "track": "decision",
     "config": {"model": {"provider": "gemini", "model": "gemini-2.5-flash"}}, "requires": "gemini"},
    {"id": "jev", "label": "Jev · decision", "architecture": "jev", "track": "decision",
     "config": {"model": {"provider": "jev", "model": "jev-latest"}}, "requires": "jev"},
    {"id": "claude-computer-use", "label": "Claude Sonnet 5.5 · computer use", "architecture": "computer_use_anthropic", "track": "vision",
     "config": {"model": {"provider": "anthropic", "model": "claude-sonnet-5-5", "extra": {"effort": "medium"}}}, "requires": "anthropic"},
    {"id": "browser-use-claude", "label": "Browser Use · Claude", "architecture": "browser_use", "track": "browser",
     "config": {"model": {"provider": "anthropic", "model": "claude-sonnet-5-5"}}, "requires": "anthropic+browser_use"},
]


def provider_available(requires: str | None) -> bool:
    if requires is None:
        return True
    ok = True
    for part in requires.split("+"):
        if part == "anthropic":
            ok &= bool(settings.anthropic_api_key)
        elif part == "openai":
            ok &= bool(settings.openai_api_key)
        elif part == "gemini":
            ok &= bool(settings.gemini_api_key)
        elif part == "jev":
            ok &= bool(settings.jev_api_key)
        elif part == "browser_use":
            try:
                import browser_use  # noqa: F401
            except ImportError:
                ok = False
    return ok


def build_agent(architecture: str, label: str, config: dict[str, Any]) -> Agent:
    cls = ARCHITECTURES.get(architecture)
    if cls is None:
        raise ValueError(f"Unknown architecture '{architecture}'")
    return cls(label, config)  # type: ignore[call-arg]
