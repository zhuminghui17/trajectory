# Trajectory

**One goal. Different paths.**

Trajectory is an open-source platform for benchmarking how AI agents *navigate*. Several agents race to the same goal at once, each in its own isolated browser. Trajectory records every action and page transition, then compares the complete paths the agents took, not just whether they arrived.

The first environment is [Luke's Wiki Race](https://arcade.weidnerluke.com/wiki-race). Agents play the real site: they click real links in a real Chromium browser.

**Live:** [trajectory-bench.vercel.app](https://trajectory-bench.vercel.app). Anyone can browse experiments and results; starting new runs needs a password.

![Five agents' paths from Michael Jordan to Zeus, drawn on one trajectory graph](docs/images/trajectory-graph.png)

## Example: Michael Jordan → Zeus

One experiment with five agents, run on the same challenge at the same time ([view it live](https://trajectory-bench.vercel.app/experiments/69e2d60fbe60), or read the [full report as a PDF](docs/trajectory-michael-jordan-to-zeus.pdf)). All five reached Zeus, each by a different route:

| Agent | Track | Hops | Wall time | Path |
|---|---|---:|---:|---|
| Jev (TypeSafe) | decision | 3 | 3.1 s | Michael Jordan → Jupiter, Florida → Jupiter (god) → **Zeus** |
| Claude Haiku 5.5 | decision | 3 | 8.1 s | Michael Jordan → Basketball at the Summer Olympics → Greece → **Zeus** |
| Claude Sonnet 5.5 | decision | 4 | 7.0 s | Michael Jordan → Looney Tunes → Trickster → Greek mythology → **Zeus** |
| GPT-5.4 mini | decision | 6 | 13.7 s | Michael Jordan → Mahatma Gandhi → Bhagavad Gita → Vishnu → Rigvedic deities → Dyaus → **Zeus** |
| Claude Sonnet 5.5 (computer use) | vision | 3 | 18.8 s | Michael Jordan → Nike, Inc. → Nike (mythology) → **Zeus** |

This is a single run, shown as an example, not a benchmark result. Wikipedia pages change and model outputs vary, so treat individual runs as anecdotes and compare agents over many challenges. The computer-use agent works from screenshots alone, so it is on a different track and isn't directly comparable to the decision agents (see [Evaluation tracks](#evaluation-tracks)).

## What you get

- **Live arena:** each agent's latest screenshot, current page, hops and actions, streamed as they happen.
- **Trajectory graph:** every path drawn on one graph (React Flow + ELK). Backtracks show as dashed edges, and revisited pages are counted.
- **Analysis:** timing broken down into model, browser and overhead time; observed path efficiency; semantic progress toward the target at each hop; revisits and cycles; and pairwise path similarity.
- **History** of every experiment, with its full configuration recorded for reproducibility.

![Experiment header and live agent cards, all five reached the target](docs/images/arena.png)

![Semantic convergence, speed versus observed efficiency, and latency breakdown charts](docs/images/charts.png)

![Agent comparison table with hops, actions, efficiency, timing and tokens](docs/images/comparison.png)

## Agents

| Agent | Track | How it decides | Status |
|---|---|---|---|
| Random baseline | decision | A seeded, uniformly random link (takes the target when it's visible) | ✅ verified, reproducible per seed |
| Claude decision (Sonnet 5.5, Haiku 5.5) | decision | Picks from the page's link list using structured outputs (official Anthropic SDK) | ✅ full races verified |
| OpenAI decision (GPT-5.4 mini) | decision | The same prompt, with JSON schema output | ✅ full race verified |
| Jev (TypeSafe) | decision | A "System One" decision model through `/v1/systemone`; pages with more than 255 links run as a tournament | ✅ full race verified |
| Gemini decision | decision | The same prompt, with a response schema | ⚠️ implemented, not run |
| Claude computer use | vision | Screenshots only, with mouse and keyboard through `computer_toolset_20260801` | ✅ full race verified |
| Browser Use | browser | Browser Use's agent over CDP | ⚠️ implemented, not run |
| OpenAI computer use | vision | n/a | ❌ planned |

An agent only shows as available when its API key is configured.

## Quick start (local)

Requirements: [uv](https://docs.astral.sh/uv/) (it provides Python 3.12) and Node 20+.

```bash
cp .env.example .env            # add whichever API keys you have
cd backend
uv venv --python 3.12 && uv pip install -e ".[semantic,dev]"
.venv/bin/playwright install chromium
.venv/bin/uvicorn trajectory.api.app:app --port 8000 --reload
```

```bash
cd frontend && npm install && npm run dev     # http://localhost:3000
```

Locally the backend uses SQLite (`backend/trajectory.db`) and saves screenshots under `backend/data/`. No database setup is needed, and without `RUN_PASSWORD` local runs are open.

Tests:

```bash
cd backend && .venv/bin/pytest -q
```

### Configuration

All configuration comes from environment variables, which the backend also reads from `.env` (see [.env.example](.env.example)):

| Variable | Purpose |
|---|---|
| `TRAJECTORY_ANTHROPIC_API_KEY` | Claude decision and computer-use agents |
| `OPENAI_API_KEY`, `GEMINI_API_KEY` | OpenAI and Gemini decision agents |
| `TYPESAFE_API_KEY` | Jev (`AIMLAPI_API_KEY` works too, for keys issued through AI/ML API) |
| `RUN_PASSWORD` | Required to start runs; required on any database other than SQLite |
| `DATABASE_URL` | Postgres (Supabase, Railway or other); defaults to local SQLite |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | Optional: store screenshots in a public Supabase Storage bucket |
| `CORS_ORIGINS`, `CORS_ORIGIN_REGEX` | Frontend origins allowed to call the API |
| `MAX_CONCURRENCY` | Number of agents running at once (default 4) |

## Deployment

```
Vercel (Next.js) ──HTTPS──▶ Railway: backend container (FastAPI + Chromium)
                                ├──▶ Supabase Postgres (experiments, runs, events, analysis)
                                └──▶ Supabase Storage (screenshots, public bucket)
```

The backend can't run on Vercel: each race keeps a headless Chromium and a live event stream open for minutes. Step-by-step setup for Railway, Supabase and Vercel is in [docs/DEPLOY.md](docs/DEPLOY.md). To copy an experiment from a local SQLite database to Supabase, export it as SQL and upload its screenshots with `python -m trajectory.upload_screenshots <experiment id>`.

## Architecture

Six components, each configurable on its own. None is tied to a specific model, framework or game.

```
backend/trajectory/
  environments/   Environment interface + WikiRaceEnvironment (observe, act, transitions, completion)
  agents/         Agent interface, harness context (budgets, events, screenshots), Random / LLM / Jev /
                  computer use / Browser Use, registry of presets
  models/         Model providers: Anthropic (SDK, structured outputs), OpenAI, Gemini, Jev (TypeSafe)
  browsers/       BrowserProvider: LocalPlaywrightProvider, KernelProvider (CDP)
  experiments/    ExperimentRunner (asyncio), TrajectoryEvent model, in-process event bus (SSE fan-out)
  analytics/      Pure metric functions, semantic embeddings (cached), analysis service
  database/       SQLAlchemy models + hosted-Postgres URL handling (Supabase poolers, sslmode)
  storage.py      Optional Supabase Storage upload for screenshots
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
4. The agent loop runs under a per-run deadline, an action budget and an optional cost budget. A slow or failing agent never blocks the others. Provider errors (no credit, bad key, unknown model) stop that run immediately with the provider's own message.
5. **Transitions come from the game's own state** (`localStorage["wiki-race.own"].run.path`), which the harness reads and never writes. Browser actions are recorded separately, so several mouse actions leading to one hop are visible as such.
6. When every run has finished, the analysis runs: metrics, embeddings and pairwise similarity. It never adds to the measured time.

### Evaluation tracks

| Track | Observation | Agents |
|---|---|---|
| **Decision** | Current page, target, visited path and the list of valid link titles (`article a[data-page]`) | Random, LLM decision, Jev |
| **Browser** | Browser structure and browser tools | Browser Use |
| **Vision** | Screenshots only. No DOM, link list or titles are ever passed | Claude computer use |

An experiment that mixes tracks is labelled **cross-track exploratory** in the API (`params.comparison`) and in the UI. Within a track, every agent shares the same challenge, viewport, time limit and action budget.

## Methodology and metrics

All metric functions live in `backend/trajectory/analytics/metrics.py` and are tested with deterministic example paths.

- **Temporal**: wall-clock completion time, measured from the first observation after setup. Also total model inference time, total browser time, overhead (the rest), average decision latency, average navigation latency and time per hop. The game's own clock, which leaves out page loads, is stored separately.
- **Path length**: page transitions, unique pages and browser actions.
- **Observed path efficiency** = best successful path length recorded for this challenge ÷ this run's path length, for successful runs only. This is *observed* efficiency, not the theoretical shortest path. Recompute the analysis to pick up a better path found later.
- **Semantic progress**: each page is represented as `"<title>. <first three intro sentences>"` (Wikipedia API) and embedded with Sentence Transformers (`all-MiniLM-L6-v2` by default). Embeddings are cached. The analysis records cosine similarity to the target at every step, the change between steps, the maximum, the number of regressions and the average progress per hop. This measures topical relevance, **not** graph distance.
- **Revisits and cycles**: revisit count and rate, cycles (from a page back to the same page), and repeated directed edges.
- **Path similarity** (every pair of agents): Jaccard over page sets, normalized LCS over ordered paths, shared nodes and edges, the divergence page and the convergence pages. Each is computed with and without the shared start and target pages.

### Reproducibility

Each experiment stores its budgets, viewport, concurrency, environment URL, Python version and browser provider. Each run stores its agent configuration, its prompts and tool schemas, and the model versions the provider reported. The random baseline takes a `seed`, and the same seed reproduces the same path as long as the live Wikipedia page hasn't changed.

### Data policy

The harness stores observable actions, model responses and the one-sentence decision summaries the model was asked for. It never requests or stores private chain-of-thought. Server-side model fallbacks are deliberately off, so every result describes the model that was named.

## Wiki Race: findings and constraints

Found by inspecting the live site and its JS bundle (details in [docs/PLAN.md](docs/PLAN.md)):

- The game runs entirely in the browser. Articles come straight from the Wikipedia API, and there is **no server-side score or human leaderboard** that agents could affect.
- `?own` gives reproducible custom races, so no test mode was needed.
- Game state is kept in `localStorage`, so a fresh browser context starts clean.
- The game ends a run once the path passes 50 pages (49 clicks). Trajectory reports that as `game_hop_limit`.
- **Limitation:** articles are live Wikipedia, so pages and links can change between experiments. Two runs are strictly comparable only when they run close together, ideally in the same experiment.
- **Limitation:** today's race (`/api/challenges/daily`) is read from the home page heading. It is replayed as a custom race, so it never changes a visitor's own daily progress.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/health` | status, and whether a run password is required |
| GET | `/api/agents` | presets, with availability based on the configured keys |
| GET/POST | `/api/challenges` | list challenges, or create one (titles are canonicalized) 🔒 |
| GET | `/api/challenges/daily` | today's race 🔒 |
| POST | `/api/experiments` | create (and by default start) an experiment 🔒 |
| GET | `/api/experiments`, `/api/experiments/{id}` | history and detail |
| POST | `/api/experiments/{id}/start`, `/cancel` | start or cancel 🔒 |
| GET | `/api/experiments/{id}/events` | navigation events |
| GET | `/api/experiments/{id}/analysis[?refresh=true]` | analysis (`refresh` 🔒) |
| GET | `/api/experiments/{id}/stream` | SSE: `snapshot`, `event`, `experiment`, `analysis` |
| GET | `/media/screenshots/...` | a screenshot from local disk, or a redirect to Supabase Storage |

🔒 needs the run password in the `X-Run-Password` header (POST `/api/challenges` only; listing is public).

## Security

- API keys are read from environment variables only, and only the backend holds them. The frontend has no secrets.
- Starting, cancelling or recomputing experiments needs the run password. Viewing results is public. Without a password, runs are open only on local SQLite; on any other database they are refused.
- Agents can reach only `arcade.weidnerluke.com`, `en.wikipedia.org` and `upload.wikimedia.org`. Everything else is blocked at the network layer.
- Page content is untrusted. LLM prompts state that link titles are data, and the vision agent is told to ignore any instructions shown on screen.
- On Supabase, Row Level Security is enabled on every table, so the auto-generated REST API can't read or change Trajectory's data. The backend connects as the table owner.
- Outbound requests to Wikipedia use a generic client User-Agent.

## Roadmap

- Batch experiments over many challenges, with aggregate leaderboards per track
- OpenAI computer-use agent; run Gemini and Browser Use
- Pairwise similarity heatmap, and a replay scrubber using the stored screenshots
- A verified shortest-path reference as an extra metric
- More environments beyond Wiki Race

## License

[MIT](LICENSE)
