# SafeStep — Watch Agent Activation & Scheduling Audit

## Executive Summary
The deployed dashboard showing **`Automatic checks off` · `First check pending` · `0 fresh weather results in 0 checks`** is **not a broken Watch Agent** — it is **honestly reporting that Vercel serverless cannot run the continuous 15-minute background loop**. Locally (and on a persistent server like Render), the exact same codebase runs the real backend 15-minute Watch Agent automatically.

## Answers to All 10 Audit Questions

| # | Question | Verified Answer (from Source Code) |
| :- | :--- | :--- |
| **1** | How is the Watch Agent activated/deactivated? | Automatically via FastAPI `lifespan()` in `backend/main.py` when `not config.IS_VERCEL` and `WATCH_AGENT_ENABLED != "false"`. On Vercel (`VERCEL=1` / `VERCEL_ENV`), the in-process loop is intentionally disabled. |
| **2** | Does the blue **Watch Agent** button activate monitoring? | **No.** In `frontend/coordinator.html`, the blue button uses `data-page="watch"` — it **navigates to the Watch Agent tab**. To execute a check manually, click **`Run now`** (`#runWatchBtn`) inside the Watch Agent tab (`POST /api/coordinator/watch/run`). |
| **3** | Is the interval actually configured to 15 minutes? | **Yes.** `WATCH_INTERVAL_SECONDS` defaults to `900` seconds (`15` minutes) in `backend/config.py` and `.env.example`. |
| **4** | Does the first check run immediately after activation? | Locally/on persistent servers: **15 seconds after startup** (`first = min(config.WATCH_INTERVAL_SECONDS, 15)` in `watch_agent.py`), then every 900 seconds after each run. |
| **5** | Is monitoring frontend-based or backend-based? | **Backend-based** (`_watch_loop` in `backend/main.py` calling `run_watch_cycle()` in `backend/pipeline/watch_agent.py`). The frontend only polls status every 5 seconds. |
| **6** | Does monitoring continue when the browser is closed? | **Yes** on local `launch.py` and persistent hosts (e.g. Render). **No** on Vercel serverless without an external/cron trigger. |
| **7** | Is the continuous loop compatible with Vercel serverless? | **No.** Serverless functions freeze/exit after returning an HTTP response, so `asyncio.create_task(_watch_loop())` cannot keep running. |
| **8** | Do monitoring state and history persist across serverless invocations? | **No on default Vercel.** `_state` in `watch_agent.py` is in-memory and `/tmp/safestep.db` is ephemeral per serverless instance. Persistent history requires a cloud database (Neon/Supabase Postgres) or a persistent server host. |
| **9** | Is fresh weather fetched during each check? | **Yes.** Each cycle calls `_execute_pipeline(loc_id, None, gemini_only_on_change=True)` across all 8 cities in `data/locations.json`, fetching Open-Meteo Forecast, Air Quality (PM2.5), and cached/archive monsoon data. |
| **10** | Are disaster risk indicators evaluated correctly? | **Yes.** `evaluate_risk()` in `backend/pipeline/risk.py` runs deterministic rules on each fetch (flash flood, heatwave, PM2.5, water scarcity), never treats missing data as `Low`, deduplicates pending drafts, and holds `High`/`Severe` plans for human coordinator approval. |

## Fix Applied in This Audit
- Updated `renderCountdown()` in `frontend/js/coordinator.js` so that on Vercel it clearly distinguishes:
  - **`Scheduled daily (Vercel Cron)`** when `CRON_SECRET` is configured.
  - **`Manual only (serverless — set CRON_SECRET for cron)`** when `CRON_SECRET` is unset (instead of a vague `"Automatic checks off"`).
- Added explicit background-continuity text in `#agentLast`: *"Continues in background when browser is closed"* when active, or *"Use Run now for manual check (no background loop on this host)"* when inactive.

## Reliable Free Scheduling Options (No Paid Plan Required)
1. **Stay on Vercel + Free External 15-min Cron (e.g. cron-job.org / GitHub Actions):**
   - Set `CRON_SECRET` in Vercel Environment Variables.
   - Schedule a `POST` request every 15 minutes to `https://<your-vercel-url>/api/cron/watch` with header `Authorization: Bearer <CRON_SECRET>`.
   - Note: Built-in **Vercel Hobby Cron** (`vercel.json`) allows **at most 1 run per day** (`0 6 * * *`), not every 15 minutes.
2. **Use Render (`render.yaml`, already in repo):**
   - Runs a real persistent Python/Uvicorn process with the built-in 15-minute Watch Agent loop and SQLite database. *(Free tier sleeps after ~15 min of no HTTP traffic.)*

## Verification
- `node --check frontend/js/coordinator.js` passed.
- `pytest tests/test_watch_agent.py tests/test_vercel_deploy.py -q` passed.
- **Not deployed yet** — pending your approval to commit and push.
