"""BrowserProvider interface: hands each agent run its own isolated browser session."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from urllib.parse import urlparse

from playwright.async_api import BrowserContext, Page, Route


@dataclass
class Viewport:
    width: int = 1280
    height: int = 800


@dataclass
class BrowserSession:
    """One isolated browsing session (own cookies, localStorage, history)."""

    context: BrowserContext
    page: Page
    cdp_url: str | None = None  # set when an external framework (e.g. Browser Use) must attach
    provider: str = "local"

    async def screenshot(self, path: str | None = None, quality: int = 60) -> bytes:
        return await self.page.screenshot(path=path, type="jpeg", quality=quality)


class BrowserProvider(abc.ABC):
    name: str

    @abc.abstractmethod
    async def start(self) -> None: ...

    @abc.abstractmethod
    async def new_session(self, viewport: Viewport, allowed_hosts: tuple[str, ...], cdp: bool = False) -> BrowserSession: ...

    @abc.abstractmethod
    async def close_session(self, session: BrowserSession) -> None: ...

    @abc.abstractmethod
    async def stop(self) -> None: ...


def host_allowed(url: str, allowed_hosts: tuple[str, ...]) -> bool:
    parsed = urlparse(url)
    if parsed.scheme in ("data", "blob", "about"):
        return True
    host = parsed.hostname or ""
    return any(host == h or host.endswith("." + h) for h in allowed_hosts)


async def install_domain_guard(context: BrowserContext, allowed_hosts: tuple[str, ...]) -> None:
    """Abort any request outside the benchmark domains (page content is untrusted input)."""

    async def guard(route: Route) -> None:
        if host_allowed(route.request.url, allowed_hosts):
            await route.continue_()
        else:
            await route.abort("blockedbyclient")

    await context.route("**/*", guard)
