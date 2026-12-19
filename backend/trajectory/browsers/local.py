"""Local Chromium via Playwright. One shared browser, one isolated context per run.

Runs that need a CDP endpoint (Browser Use) get their own dedicated Chromium process instead,
so the external framework cannot see other agents' tabs.
"""

from __future__ import annotations

import asyncio
import socket

from playwright.async_api import Browser, Playwright, async_playwright

from .base import BrowserProvider, BrowserSession, Viewport, install_domain_guard


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalPlaywrightProvider(BrowserProvider):
    name = "local"

    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._dedicated: dict[int, Browser] = {}
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._lock:
            if self._pw is None:
                self._pw = await async_playwright().start()
            if self._browser is None or not self._browser.is_connected():
                self._browser = await self._pw.chromium.launch(headless=self.headless)

    async def new_session(self, viewport: Viewport, allowed_hosts: tuple[str, ...], cdp: bool = False) -> BrowserSession:
        await self.start()
        assert self._pw is not None and self._browser is not None
        cdp_url = None
        if cdp:
            port = _free_port()
            browser = await self._pw.chromium.launch(
                headless=self.headless, args=[f"--remote-debugging-port={port}"]
            )
            cdp_url = f"http://127.0.0.1:{port}"
        else:
            browser = self._browser
        context = await browser.new_context(
            viewport={"width": viewport.width, "height": viewport.height}, device_scale_factor=1
        )
        await install_domain_guard(context, allowed_hosts)
        page = await context.new_page()
        session = BrowserSession(context=context, page=page, cdp_url=cdp_url, provider=self.name)
        if cdp:
            self._dedicated[id(session)] = browser
        return session

    async def close_session(self, session: BrowserSession) -> None:
        try:
            await session.context.close()
        except Exception:
            pass
        browser = self._dedicated.pop(id(session), None)
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                pass

    async def stop(self) -> None:
        for browser in list(self._dedicated.values()):
            try:
                await browser.close()
            except Exception:
                pass
        self._dedicated.clear()
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._pw is not None:
            await self._pw.stop()
            self._pw = None
