# Trajectory

**One goal. Different paths.**

Trajectory is an open-source platform for benchmarking how AI agents *navigate*. Several agents race the same goal at once, each in its own isolated browser. Every action and page transition is recorded, and the platform then compares the complete paths they took, not just whether they arrived.

The first environment is [Luke's Wiki Race](https://arcade.weidnerluke.com/wiki-race). Agents play the real site: they click real links in a real Chromium browser.

## Status

| Area | State |
|---|---|
| Wiki Race environment adapter (real site, real clicks) | ✅ verified against the live site |
| Local Playwright browser provider (one isolated context per run, domain allow-list) | ✅ verified |
| Random baseline agent | ✅ verified (seeded and reproducible) |
| Concurrent runner: deadlines, action, time and cost budgets, cancellation, error isolation | ✅ verified with 4 concurrent agents |
| Event collection and persistence (SQLite locally, Postgres via Alembic/Compose) | ✅ verified (SQLite); migration verified on SQLite |
| Analytics: temporal, path length, observed efficiency, revisits and cycles, semantic progress, pairwise similarity | ✅ unit-tested; semantic verified with `all-MiniLM-L6-v2` |
| FastAPI + SSE live stream | ✅ verified |
| Dashboard: setup, live arena, trajectory graph, 4 charts, comparison, similarity, timeline, history | ✅ verified in browser |
| LLM decision agent: Claude (SDK + structured outputs) | ✅ single decision verified (Sonnet 5.5, Haiku 5.5) |
| LLM decision agent: OpenAI / Gemini | ⚠️ implemented; OpenAI request reached the API (account out of credit), Gemini not run |
| Jev decision agent (TypeSafe `/v1/systemone`; tournament over the 255-option limit) | ✅ single decision verified |
| Claude computer-use agent (vision track, `computer_toolset_20260801`) | ⚠️ request format verified; full race not yet run |
| Browser Use agent (browser track) | ⚠️ implemented against Browser Use's documented API, **not yet run** |
| Kernel cloud browser provider (CDP) | ⚠️ implemented, **not yet run** |
| OpenAI computer-use agent | ❌ not started (planned second vision provider) |
| Docker Compose | ⚠️ written, not run here (Docker isn't installed on the dev machine) |

No benchmark numbers in this repository are fabricated. The only measured runs so far use the random baseline.

## Quick start (local)

Requirements: [uv](https://docs.astral.sh/uv/) (it provides Python 3.12) and Node 20+.

```bash
cp .env.example .env            # add whichever API keys you have
cd backend
uv venv --python 3.12 && uv pip install -e ".[semantic,dev]"
.venv/bin/playwright install chromium
set -a && source ../.env && set +a
.venv/bin/uvicorn trajectory.api.app:app --port 8000
```

```bash
cd frontend && npm install && npm run dev     # http://localhost:3000
```

Tests:

```bash
cd backend && .venv/bin/pytest -q
```

With Docker (Postgres + backend + frontend):

```bash
cp .env.example .env && docker compose up --build
```

## Architecture

Six components, each independently configurable. None is coupled to a specific model, framework or game.

```
backend/trajectory/
  environments/   Environment interface + WikiRaceEnvironment (observe, act, transitions, completion)
  agents/         Agent interface, harness context (budgets, events, screenshots), Random / LLM / Jev /
                  computer use / Browser Use, registry of presets
  models/         Model providers over HTTPS: OpenAI, Anthropic, Gemini (JSON output), Jev (/v1/decisions)
  browsers/       BrowserProvider: LocalPlaywrightProvider, KernelProvider (CDP)
  experiments/    ExperimentRunner (asyncio), TrajectoryEvent model, in-process event bus (SSE fan-out)
  analytics/      Pure metric functions, semantic embeddings (cached), analysis service
  database/       SQLAlchemy models: Challenge, Experiment, AgentRun, NavigationEvent, PageEmbedding, AnalysisResult
  api/            FastAPI app
frontend/
  app/            Setup, live experiment and analysis, history
  visualizations/ TrajectoryGraph (React Flow + ELK.js), Recharts charts
  components/     Comparison table, path similarity table, action timeline
```

### How an experiment runs

1. The challenge is resolved to canonical Wikipedia titles. The game only declares a win on an exact canonical-title match, so a redirect target could never be won.
2. Each agent run gets its own browser context, with its own cookies and localStorage. Agents that need CDP, such as Browser Use, get their own Chromium process. Every request outside the benchmark domains is aborted.
3. The environment opens `/wiki-race?own`, types the start and target into the game's own form and picks the matching autocomplete suggestion, then presses **Go**. It confirms that the game's state holds the requested race.
4. The agent loop runs under a per-run deadline (`asyncio.wait_for`), an action budget and an optional cost budget. A slow or failing agent never blocks the others.
5. **Transitions come from the game's own state** (`localStorage["wiki-race.own"].run.path`), which the harness reads and never writes. Browser actions are recorded separately, so several mouse actions leading to one hop are visible as such.
6. After every run finishes, the analysis runs: metrics, embeddings and pairwise similarity. It never adds to measured time.

### Evaluation tracks

| Track | Observation | Agents |
|---|---|---|
| **Decision** | current page, target, visited path and the list of valid link titles (`article a[data-page]`) | Random, LLM decision, Jev |
| **Browser** | browser structure and browser tools | Browser Use |
| **Vision** | screenshots only. No DOM, link list or titles are ever passed | Anthropic computer use |

An experiment that mixes tracks is labelled **cross-track exploratory** in the API (`params.comparison`) and in the UI. Within a track, every agent shares the same challenge, viewport, time limit and action budget.

## Methodology and metrics

All metric functions live in `backend/trajectory/analytics/metrics.py` and are tested with deterministic example paths.

- **Temporal**: wall-clock completion time, measured from the first observation after setup. Also total model inference time, total browser execution time, overhead (the rest), average decision latency, average navigation latency and time per hop. The game's own in-game clock, which leaves out page loads, is stored separately.
- **Path length**: page transitions, unique pages and browser actions.
- **Observed path efficiency** = best successful path length recorded for this challenge ÷ this run's path length, for successful runs only. This is *observed* efficiency, not the theoretical shortest path. Recompute the analysis to pick up a better path found later.
- **Semantic progress**: each page is represented as `"<title>. <first three intro sentences>"` (Wikipedia API) and embedded with Sentence Transformers (`all-MiniLM-L6-v2` by default). Embeddings are cached in `page_embeddings`. The analysis records cosine similarity to the target at every step, the deltas between steps, the maximum, the number of regressions and average progress per hop. This is a proxy for topical relevance, **not** graph distance.
- **Revisits and cycles**: revisit count and rate, cycles (from a page back to the same page), and repeated directed edges.
- **Path similarity** (every pair of agents): Jaccard over page sets, normalized LCS over ordered paths, shared nodes and edges, the divergence page and the convergence pages. Each is computed with and without the common start and target pages.

### Reproducibility

Each experiment stores its budgets, viewport, concurrency, environment URL, Python version and browser provider. Each run stores its agent configuration, its prompts and tool schemas, and the model versions the provider reported. The random baseline takes a `seed`, and the same seed reproduces the same path as long as the live Wikipedia page has not changed.

### Data policy

The harness stores observable actions, model responses and one-sentence decision summaries that the model was asked for. It never requests or stores private chain-of-thought.

## Wiki Race: findings and constraints

Found by inspecting the live site and its JS bundle (details in [docs/PLAN.md](docs/PLAN.md)):

- The game runs entirely in the browser. Articles come straight from the Wikipedia API, and there is **no server-side score or human leaderboard** that agents could touch.
- `?own` provides reproducible custom races. No test mode was needed.
- Game state is kept in `localStorage`, so a fresh browser context starts clean.
- The game ends a run once the path passes 50 pages (49 clicks). Trajectory reports that as `game_hop_limit`.
- **Limitation:** articles are live Wikipedia, so pages and links can change between experiments. Two runs are strictly comparable only when they run close together, ideally in the same experiment.
- **Limitation:** the daily race (`/api/challenges/daily`) is read from the home page heading. It is replayed as a custom race, so it never changes the visitor's own daily progress.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/agents` | presets, with availability based on the configured keys |
| GET/POST | `/api/challenges` | list challenges, or create one (titles are canonicalized) |
| GET | `/api/challenges/daily` | today's race |
| POST | `/api/experiments` | create (and by default start) an experiment |
| GET | `/api/experiments`, `/api/experiments/{id}` | history and detail |
| POST | `/api/experiments/{id}/start`, `/cancel` | start or cancel |
| GET | `/api/experiments/{id}/events` | navigation events |
| GET | `/api/experiments/{id}/analysis[?refresh=true]` | analysis |
| GET | `/api/experiments/{id}/stream` | SSE: `snapshot`, `event`, `experiment`, `analysis` |

## Security

- API keys are read from environment variables only.
- Agents can reach only `arcade.weidnerluke.com`, `en.wikipedia.org` and `upload.wikimedia.org`. Everything else is blocked at the network layer.
- Page content is untrusted. LLM prompts state that link titles are data, and vision agents are told to ignore any instructions shown on screen.
- Outbound requests to Wikipedia use a generic client User-Agent.
- Starting or cancelling experiments needs the run password (`RUN_PASSWORD`, sent as the `X-Run-Password` header). Viewing results is public. Without a password, runs are open only on local SQLite; on any other database they are refused.

## Deploying

Backend on Railway (with Postgres and a volume), frontend on Vercel: see [docs/DEPLOY.md](docs/DEPLOY.md).

## Roadmap

OpenAI computer-use agent · verify LLM, Jev, Browser Use and computer-use runs once keys are available · pairwise similarity heatmap · replay scrubber using the stored screenshots · verified shortest-path reference as an extra metric.
