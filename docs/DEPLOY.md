# Deploying Trajectory

The backend runs on **Railway** and the frontend on **Vercel**. The backend can't run on Vercel: each race keeps a headless Chromium, a background runner and a live event stream open for minutes, and Vercel functions don't stay running that long.

```
Vercel (Next.js) ──HTTPS──▶ Railway: backend container ──▶ Railway Postgres
                                       └─ volume at /app/data (screenshots, model cache)
```

Anyone can view experiments and results. Starting or cancelling experiments, loading today's race and recomputing analysis need the **run password** (`RUN_PASSWORD`). The setup page asks for it once and keeps it in that browser. If `RUN_PASSWORD` is missing on a server that uses Postgres, those endpoints refuse every request, so a misconfigured deploy can't spend your API credit.

## 1. Railway: backend and database

1. In Railway, create a project and choose **Deploy from GitHub repo**, then pick this repository.
2. Open the new service's **Settings** and set **Root Directory** to `backend`. Railway then finds `backend/railway.json`, builds `backend/Dockerfile` and health-checks `/api/health`.
3. In the project, add a database with **New → Database → PostgreSQL**.
4. In the backend service, add a **Volume** mounted at `/app/data`.
5. Under the backend service's **Variables**, set:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (a reference to the database's URL; the code converts it for the async driver) |
   | `RUN_PASSWORD` | your run password |
   | `CORS_ORIGINS` | your Vercel URL, e.g. `https://trajectory.vercel.app` (comma-separated if more than one) |
   | `CORS_ORIGIN_REGEX` | optional, to allow Vercel preview deploys: `https://trajectory-.*\.vercel\.app` |
   | `TRAJECTORY_ANTHROPIC_API_KEY` | Claude agents |
   | `TYPESAFE_API_KEY` | Jev |
   | `OPENAI_API_KEY`, `GEMINI_API_KEY` | optional; agents with no key show as unavailable |
   | `MAX_CONCURRENCY` | optional, default `4` |

6. Under **Settings → Networking**, choose **Generate Domain**. The result is the backend URL, e.g. `https://trajectory-backend.up.railway.app`.
7. Give the service at least **2 GB of memory**. Chromium and the embedding model need it.

Each deploy runs `alembic upgrade head` before starting, so the database schema stays current.

## 2. Vercel: frontend

1. Import the repository in Vercel and set **Root Directory** to `frontend`. Vercel detects Next.js.
2. Add an environment variable: `NEXT_PUBLIC_API_BASE` = the Railway backend URL from step 1.6, with no trailing slash.
3. Deploy, then copy the Vercel URL into the backend's `CORS_ORIGINS` (step 1.5). Railway redeploys automatically.

`NEXT_PUBLIC_API_BASE` is baked in at build time, so if the backend URL changes, redeploy the frontend.

## 3. Check it

- Open `<backend>/api/health`. It should report `"run_password_required": true`.
- Open the Vercel site. The setup page should list your agents and ask for the run password.
- Run a cheap race first, such as the random baseline on Honey bee → Pollination.

## Notes

- **Costs:** every experiment calls the model providers on your keys. Use the setup page's per-agent cost limit for expensive models.
- **Changing the password:** update `RUN_PASSWORD` in Railway. Browsers holding the old one get "Wrong or missing run password" and can enter the new one.
- **The password protects runs, not the data.** Everything stored, including agent paths, screenshots and model summaries, is publicly readable through the API.
