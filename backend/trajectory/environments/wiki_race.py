"""Adapter for Luke's Wiki Race (https://arcade.weidnerluke.com/wiki-race).

How the real site works (see docs/PLAN.md §1):
- `/wiki-race?own` is a custom race form. The From and To fields only commit a page when one of
  the autocomplete suggestions is clicked. Suggestions are Wikipedia `opensearch` results with
  redirects resolved, so a committed value is a canonical title.
- Game state lives in `localStorage["wiki-race.own"]` = {race:{start,target}, run:{path,times,stopped,ended}}.
  We only READ it; it is the authoritative record of page transitions.
- Clickable article links are `article a[data-page]`. The game wins when the resolved title equals
  the target, and ends as a loss once the path is longer than 50 pages.

The adapter never writes game state, never injects navigation, and only clicks real links.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from playwright.async_api import Page

from ..browsers.base import BrowserSession
from .base import Challenge, Environment, GameOutcome, Observation

STATE_KEY = "wiki-race.own"
GAME_MAX_PATH = 50  # the game ends a run once its path has more than 50 pages


class ChallengeInitError(RuntimeError):
    pass


class WikiRaceEnvironment(Environment):
    def __init__(self, session: BrowserSession, challenge: Challenge, base_url: str) -> None:
        self.session = session
        self.challenge = challenge
        self.base_url = base_url.rstrip("/")

    @property
    def page(self) -> Page:
        return self.session.page

    # ---------- initialization ----------
    async def reset(self) -> Observation:
        page = self.page
        await page.goto(f"{self.base_url}?own", wait_until="networkidle")
        await page.wait_for_selector("input", timeout=20_000)
        inputs = page.locator("main input")
        await self._commit_field(inputs.nth(0), self.challenge.start)
        await self._commit_field(inputs.nth(1), self.challenge.target)
        go = page.get_by_role("button", name="Go", exact=True)
        await go.click()
        await page.wait_for_function(
            f"() => {{ const s = JSON.parse(localStorage.getItem('{STATE_KEY}') || 'null'); return s && s.run; }}",
            timeout=15_000,
        )
        state = await self.read_state()
        race = (state or {}).get("race") or {}
        if race.get("start") != self.challenge.start or race.get("target") != self.challenge.target:
            raise ChallengeInitError(f"Game started a different race: {race}")
        await self._wait_for_page(self.challenge.start)
        return await self.observe()

    async def _commit_field(self, field, title: str) -> None:
        """Type the title and click the exactly matching autocomplete suggestion, as a person would."""
        await field.click()
        await field.fill(title)
        suggestion = self.page.locator("main button.pop", has_text=title)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            count = await suggestion.count()
            for i in range(count):
                button = suggestion.nth(i)
                if (await button.inner_text()).strip() == title:
                    await button.click()
                    await asyncio.sleep(0.2)
                    if (await field.input_value()) == title:
                        return
            await asyncio.sleep(0.25)
        raise ChallengeInitError(
            f"'{title}' was not offered as a suggestion. Use the canonical Wikipedia title."
        )

    # ---------- observation ----------
    async def read_state(self) -> dict[str, Any] | None:
        raw = await self.page.evaluate(f"() => localStorage.getItem('{STATE_KEY}')")
        return json.loads(raw) if raw else None

    async def current_path(self) -> list[str]:
        state = await self.read_state()
        return list(((state or {}).get("run") or {}).get("path") or [])

    async def _wait_for_page(self, title: str, timeout_ms: int = 20_000) -> None:
        """Wait until the article for `title` is rendered and clickable."""
        await self.page.wait_for_function(
            """(title) => {
                const h = document.querySelector('main h1');
                const art = document.querySelector('main article');
                return h && h.innerText.trim() === title && art && !art.classList.contains('busy');
            }""",
            arg=title,
            timeout=timeout_ms,
        )

    async def candidate_links(self) -> list[str]:
        titles: list[str] = await self.page.eval_on_selector_all(
            "main article a[data-page]", "els => els.map(e => e.dataset.page)"
        )
        seen: set[str] = set()
        ordered: list[str] = []
        for t in titles:
            if t not in seen:
                seen.add(t)
                ordered.append(t)
        return ordered

    async def observe(self, with_candidates: bool = True) -> Observation:
        outcome = await self.outcome()
        path = outcome.path or [self.challenge.start]
        candidates: list[str] = []
        if with_candidates and not outcome.finished:
            candidates = await self.candidate_links()
        return Observation(
            current_page=path[-1],
            target_page=self.challenge.target,
            path=path,
            candidates=candidates,
            done=outcome.finished,
            success=outcome.success,
        )

    async def outcome(self) -> GameOutcome:
        state = await self.read_state()
        run = (state or {}).get("run") or {}
        path = list(run.get("path") or [])
        ended = run.get("ended")
        finished = ended is not None
        success = finished and bool(path) and path[-1] == self.challenge.target
        reason = None
        if finished:
            if success:
                reason = "reached_target"
            elif len(path) > GAME_MAX_PATH:
                reason = "game_hop_limit"
            else:
                reason = "gave_up"
        game_time = None
        if finished and run.get("times"):
            game_time = int(ended - run["times"][0])
        return GameOutcome(finished, success, reason, path, game_time, state)

    # ---------- structured action (decision track) ----------
    async def click_link(self, title: str, timeout_ms: int = 25_000) -> tuple[bool, str | None]:
        """Click the in-article link with data-page == title, then wait for the game to record it.

        Returns (transitioned, error).
        """
        before = await self.current_path()
        link = self.page.locator(f"main article a[data-page={json.dumps(title)}]").first
        if await link.count() == 0:
            return False, f"No link to '{title}' on the current page"
        try:
            await link.scroll_into_view_if_needed(timeout=5_000)
            await link.click(timeout=5_000)
        except Exception as exc:  # noqa: BLE001
            return False, f"Click failed: {exc.__class__.__name__}"
        return await self.wait_for_transition(len(before), timeout_ms)

    async def wait_for_transition(self, prev_len: int, timeout_ms: int = 25_000) -> tuple[bool, str | None]:
        deadline = time.monotonic() + timeout_ms / 1000
        while time.monotonic() < deadline:
            path = await self.current_path()
            if len(path) > prev_len:
                try:
                    if not (await self.outcome()).finished:
                        await self._wait_for_page(path[-1], timeout_ms=15_000)
                except Exception:  # noqa: BLE001
                    pass
                return True, None
            failed = await self.page.evaluate(
                "() => (document.querySelector('main')?.innerText || '').includes('Couldn’t open that page')"
            )
            if failed:
                return False, "Game could not open that page"
            await asyncio.sleep(0.1)
        return False, "Timed out waiting for navigation"

    async def close(self) -> None:
        # Browser session cleanup is owned by the BrowserProvider.
        return None
