"""Runtime configuration, read from environment variables (API keys never live in code)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    """Read .env at the repo root (then backend/.env) so keys work without `source .env`.

    Variables already set to a non-empty value in the environment take precedence.
    """
    try:
        from dotenv import dotenv_values
    except ImportError:  # pragma: no cover
        return
    for path in (REPO_DIR / ".env", BACKEND_DIR / ".env"):
        if path.is_file():
            for key, value in dotenv_values(path).items():
                if value and not os.environ.get(key):
                    os.environ[key] = value


_load_dotenv()


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _database_url() -> str:
    """DATABASE_URL, rewritten for the async drivers (Railway and others hand out postgres:// URLs)."""
    url = _env("DATABASE_URL", f"sqlite+aiosqlite:///{BACKEND_DIR / 'trajectory.db'}")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=_database_url)
    # Password for anything that spends money or launches a browser (starting experiments, daily race, ...).
    # Unset is allowed only for local SQLite development; on any other database those endpoints are closed.
    run_password: str | None = field(default_factory=lambda: _env("RUN_PASSWORD"))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip() for o in (_env("CORS_ORIGINS") or "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()
        )
    )
    # Optional regex for extra origins, e.g. Vercel preview URLs: https://trajectory-.*\.vercel\.app
    cors_origin_regex: str | None = field(default_factory=lambda: _env("CORS_ORIGIN_REGEX"))
    data_dir: Path = field(default_factory=lambda: Path(_env("TRAJECTORY_DATA_DIR", str(BACKEND_DIR / "data"))))
    wiki_race_url: str = field(
        default_factory=lambda: _env("WIKI_RACE_URL", "https://arcade.weidnerluke.com/wiki-race")
    )
    # Agents may only load pages on these hosts. Everything else is aborted at the network layer.
    allowed_hosts: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            (_env("ALLOWED_HOSTS") or "arcade.weidnerluke.com,en.wikipedia.org,upload.wikimedia.org").split(",")
        )
    )
    headless: bool = field(default_factory=lambda: _env("HEADLESS", "true").lower() != "false")
    browser_provider: str = field(default_factory=lambda: _env("BROWSER_PROVIDER", "local"))
    max_concurrency: int = field(default_factory=lambda: int(_env("MAX_CONCURRENCY", "4")))
    embedding_model: str = field(
        default_factory=lambda: _env("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    )
    # Generic client name only: no personal details go to Wikipedia.
    http_user_agent: str = "Trajectory-benchmark/0.1 (open-source agent evaluation)"

    openai_api_key: str | None = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    anthropic_api_key: str | None = field(default_factory=lambda: _env("TRAJECTORY_ANTHROPIC_API_KEY") or _env("ANTHROPIC_API_KEY"))
    gemini_api_key: str | None = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    # Jev: a direct TypeSafe key (api.typesafe.ai/v1/systemone) is preferred; AI/ML API is the alternative route.
    typesafe_api_key: str | None = field(default_factory=lambda: _env("TYPESAFE_API_KEY"))
    aimlapi_api_key: str | None = field(default_factory=lambda: _env("AIMLAPI_API_KEY"))
    kernel_api_key: str | None = field(default_factory=lambda: _env("KERNEL_API_KEY"))
    # Optional Supabase Storage for screenshots. Without these, screenshots stay on local disk only.
    supabase_url: str | None = field(default_factory=lambda: (_env("SUPABASE_URL") or "").rstrip("/") or None)
    supabase_secret_key: str | None = field(default_factory=lambda: _env("SUPABASE_SECRET_KEY"))
    screenshot_bucket: str = field(default_factory=lambda: _env("SCREENSHOT_BUCKET", "screenshots"))

    @property
    def jev_api_key(self) -> str | None:
        return self.typesafe_api_key or self.aimlapi_api_key

    @property
    def jev_route(self) -> tuple[str, str, str]:
        """(url, default model, provider) for whichever Jev key is configured."""
        if self.typesafe_api_key:
            return ("https://api.typesafe.ai/v1/systemone", "jev-latest", "typesafe")
        return ("https://api.aimlapi.com/v1/decisions", "typesafe/jev", "aimlapi")

    @property
    def screenshot_dir(self) -> Path:
        return self.data_dir / "screenshots"


settings = Settings()
