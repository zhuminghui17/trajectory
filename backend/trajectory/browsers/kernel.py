"""Optional Kernel cloud browsers, attached over CDP.

Kernel creates a remote Chromium and returns a CDP websocket URL. We connect with
Playwright's `connect_over_cdp`, so the rest of the platform is unchanged.
The REST call below follows Kernel's public API (`POST /browsers` → `cdp_ws_url`, `DELETE /browsers/{id}`).
It has not been verified here because no KERNEL_API_KEY is configured.
"""

from __future__ import annotations

import httpx
from playwright.async_api import Playwright, async_playwright

from .base import BrowserProvider, BrowserSession, Viewport, install_domain_guard

KERNEL_API = "https://api.onkernel.com"


class KernelProvider(BrowserProvider):
    name = "kernel"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key
        self._pw: Playwright | None = None
        self._remote: dict[int, tuple[str, object]] = {}

    async def start(self) -> None:
        if self._pw is None:
            self._pw = await async_playwright().start()

    async def new_session(self, viewport: Viewport, allowed_hosts: tuple[str, ...], cdp: bool = False) -> BrowserSession:
        await self.start()
        assert self._pw is not None
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{KERNEL_API}/browsers",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"headless": True, "viewport": {"width": viewport.width, "height": viewport.height}},
            )
            resp.raise_for_status()
            info = resp.json()
        ws_url = info["cdp_ws_url"]
        browser = await self._pw.chromium.connect_over_cdp(ws_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        await install_domain_guard(context, allowed_hosts)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.set_viewport_size({"width": viewport.width, "height": viewport.height})
        session = BrowserSession(context=context, page=page, cdp_url=ws_url, provider=self.name)
        self._remote[id(session)] = (info.get("session_id") or info.get("id"), browser)
        return session

    async def close_session(self, session: BrowserSession) -> None:
        remote_id, browser = self._remote.pop(id(session), (None, None))
        try:
            if browser is not None:
                await browser.close()  # type: ignore[attr-defined]
        finally:
            if remote_id:
                async with httpx.AsyncClient(timeout=30) as client:
                    await client.delete(
                        f"{KERNEL_API}/browsers/{remote_id}", headers={"Authorization": f"Bearer {self.api_key}"}
                    )

    async def stop(self) -> None:
        if self._pw is not None:
            await self._pw.stop()
            self._pw = None
