# Deploying Trajectory

The backend runs on **Railway** and the frontend on **Vercel**. The backend can't run on Vercel: each race keeps a headless Chromium, a background runner and a live event stream open for minutes, and Vercel functions don't stay running that long.

```
Vercel (Next.js) ──HTTPS──▶ Railway: backend container ──▶ Postgres (Supabase or Railway)
                                       ├─ Supabase Storage bucket "screenshots" (optional)
                                       └─ volume at /app/data (local screenshot copies, model cache)
```

Anyone can view experiments and results. Starting or cancelling experiments, loading today's race and recomputing analysis need the **run password** (`RUN_PASSWORD`). The setup page asks for it once and keeps it in that browser. If `RUN_PASSWORD` is missing on a server that uses Postgres, those endpoints refuse every request, so a misconfigured deploy can't spend your API credit.

## 1. Railway: backend and database

1. In Railway, create a project and choose **Deploy from GitHub repo**, then pick this repository.
2. Open the new service's **Settings** and set **Root Directory** to `backend`. Railway then finds `backend/railway.json`, builds `backend/Dockerfile` and health-checks `/api/health`.
3. Set up the database: either use **Supabase** (see [Using Supabase](#using-supabase-for-the-database)), or add a Railway database with **New → Database → PostgreSQL**.
4. In the backend service, add a **Volume** mounted at `/app/data`.
5. Under the backend service's **Variables**, set:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | Supabase: the Session pooler string (below). Railway Postgres: `${{Postgres.DATABASE_URL}}`. The code converts either for the async driver. |
   | `RUN_PASSWORD` | your run password |
   | `CORS_ORIGINS` | your Vercel URL, e.g. `https://trajectory.vercel.app` (comma-separated if more than one) |
   | `CORS_ORIGIN_REGEX` | optional, to allow Vercel preview deploys: `https://trajectory-.*\.vercel\.app` |
   | `TRAJECTORY_ANTHROPIC_API_KEY` | Claude agents |
   | `TYPESAFE_API_KEY` | Jev |
   | `OPENAI_API_KEY`, `GEMINI_API_KEY` | optional; agents with no key show as unavailable |
   | `SUPABASE_URL` | optional: `https://<project-ref>.supabase.co`, for storing screenshots in Supabase |
   | `SUPABASE_SECRET_KEY` | optional: Supabase **Project Settings → API Keys → Secret key** (`sb_secret_…`; a legacy `service_role` key also works). Railway only, never Vercel. |
   | `MAX_CONCURRENCY` | optional, default `4` |

6. Under **Settings → Networking**, choose **Generate Domain**. The result is the backend URL, e.g. `https://trajectory-backend.up.railway.app`.
7. Give the service at least **2 GB of memory**. Chromium and the embedding model need it.

Each deploy runs `alembic upgrade head` before starting, so the database schema stays current.

## Using Supabase for the database

Supabase replaces only the database. The backend container and the `/app/data` volume for screenshots stay on Railway.

1. In the Supabase project, click **Connect** (top of the dashboard) and choose the **Session pooler** connection string. It looks like:
   `postgresql://postgres.<project-ref>:[YOUR-PASSWORD]@aws-0-<region>.pooler.supabase.com:5432/postgres`
2. Replace `[YOUR-PASSWORD]` with the database password from project creation. If the password contains characters such as `@`, `:`, `/` or `%`, percent-encode them (`@` → `%40`), or reset it in **Project Settings → Database** to letters and digits.
3. Paste the result into Railway as `DATABASE_URL`.

Which connection string to use:

| Supabase option | Use it? |
|---|---|
| **Session pooler** (`…pooler.supabase.com:5432`) | ✅ Yes. Works over IPv4 and supports everything the app does. |
| Transaction pooler (`…pooler.supabase.com:6543`) | Works too: the app detects it and turns off asyncpg's prepared-statement cache. The session pooler is still the simpler choice. |
| Direct connection (`db.<ref>.supabase.co:5432`) | ❌ No. It is IPv6-only unless you buy Supabase's IPv4 add-on, so Railway can't reach it. |

SSL is turned on automatically for Supabase hosts. On the first deploy, `alembic upgrade head` creates the tables; you can browse them under **Table Editor** in Supabase.

The migrations also turn on **Row Level Security** for every table, with no policies. Supabase's auto-generated REST API, which anyone holding the project's anon key can call, therefore can't read or change Trajectory's data. The backend connects as the table owner, which RLS doesn't restrict, so it keeps working normally.

Note: free Supabase projects pause after about a week without activity. Restore the project from the Supabase dashboard if the backend starts failing its health checks with connection errors.

## Screenshots in Supabase Storage

With `SUPABASE_URL` and `SUPABASE_SECRET_KEY` set, the backend:

- creates a **public** bucket named `screenshots` on startup, if it doesn't exist (set `SCREENSHOT_BUCKET` to use another name). If your key can't create buckets, create it yourself under **Storage → New bucket** and tick **Public bucket**.
- uploads each screenshot in the background as it's taken, so a slow or failed upload never holds up a race
- serves `/media/screenshots/…` from local disk when the file is there, and otherwise redirects to the bucket. Screenshots therefore survive redeploys, and the Railway volume becomes optional.

The bucket is public, like the results. Anyone with an image's address can view it, but only the backend can upload.

**Old experiments** (run before storage was set up, or imported with SQL): add the same two variables to your local `.env`, then upload the local screenshots once:

```bash
cd backend
uv run python -m trajectory.upload_screenshots                # all local experiments
uv run python -m trajectory.upload_screenshots 69e2d60fbe60   # or only some
```

It's safe to re-run, since existing files are simply overwritten.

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
