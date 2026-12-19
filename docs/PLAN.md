# Trajectory — implementation plan

## 1. What the Wiki Race environment actually is (inspected 2026-12-18)

Inspected `https://arcade.weidnerluke.com/wiki-race` in a real browser and read its shipped JS bundle (`assets/Game-*.js`).

| Aspect | Finding | Consequence for Trajectory |
|---|---|---|
| Architecture | Fully client-side Svelte app. Article HTML comes straight from `en.wikipedia.org/w/api.php` (`action=parse`, `redirects=1`). The only POSTs are Cloudflare RUM beacons. | **No server-side game state or human leaderboard exists to contaminate.** Agents still play only via the real UI. |
| Daily race | `/wiki-race` shows one race per UTC day, deterministically derived from the date (hashed word lists). | Today's race can be read from the home page and replayed as a custom race. |
| Custom race | `/wiki-race?own` shows a *From* / *To* form with Shuffle and Go. | **Reproducible initialization exists**: any (start, target) pair can be set through the form. No test mode is needed. |
| Game state | Stored in `localStorage["wiki-race.own"]` as `{race:{start,target}, run:{path, times, stopped, ended}}`. | A fresh browser context starts clean. The env **reads** this as the authoritative record of transitions and never writes it. |
| Valid links | `article a[data-page]`. Links to other namespaces (File:, Category:, Help:, …) and red links are stripped, and so are References, External links, navboxes and similar sections. | Decision-track candidates are exactly the clickable `data-page` titles. |
| Transition | Clicking a link fetches the page, then calls `step(resolvedTitle, loadMs)`. Clicking a link back to the current page does nothing. | Redirects are resolved, so the path holds canonical titles. |
| Win | `ended` is set when `resolvedTitle === race.target` (exact string match). | **The target must be the canonical title.** A race to a redirect title can never be won. Challenges are canonicalized through the Wikipedia API at creation. |
| Loss | `ended` is also set once the path grows past 50 pages (more than 49 clicks). There is a "Give up" button. | The run fails with `game_hop_limit`. Our own action, time and cost budgets apply on top. |
| Timer | The game's clock excludes page-load time (`stopped`). | We report both our wall clock and the game's in-game time. |

Other constraints found locally: system Python is 3.9 (we use uv-managed 3.12), Docker is not installed and Postgres is not running. So local development defaults to SQLite through the same SQLAlchemy models, and Docker Compose provides Postgres. No model API keys are set in this environment, so LLM, Jev and computer-use integrations are implemented but cannot be verified here until keys are added.

## 2. Architecture (six components)

```
Environment (WikiRaceEnvironment) ─ owns a BrowserSession, exposes observe/act/transitions/completion
Agent harness (agents/*)          ─ observation→decision→action loop, per track
Model provider (models/*)          ─ OpenAI / Anthropic / Gemini / Jev behind one interface
Browser provider (browsers/*)      ─ LocalPlaywright (one Chromium, one isolated context per run), Kernel (CDP)
Experiment runner (experiments/*)  ─ asyncio tasks, semaphore, deadlines, cancellation, event bus → DB + SSE
Trajectory analyzer (analytics/*)  ─ pure metric functions + semantic embeddings, run after the race
```

Tracks: **decision** (structured link list), **browser** (DOM/browser tools, Browser Use), **vision** (screenshots only, computer use).

## 3. Build order

1. Environment + local browser + random agent → a real race in Chromium. *(Milestone 1)*
2. Runner, event model, persistence, SSE, analytics with deterministic tests. *(the smallest end-to-end slice)*
3. Minimal dashboard: setup, live panels, trajectory graph and the four charts.
4. LLM decision agent (OpenAI, Anthropic, Gemini), Jev, Anthropic computer use, and Browser Use. Implemented behind keys and verified once keys are present.
5. Kernel provider, Docker Compose, README.
