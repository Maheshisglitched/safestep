# SafeStep 2.1

A local community safety demo for eight Indian cities. Citizens see modelled weather and role-specific action cards. Coordinators review proposed warnings and match practice requests to volunteers. Volunteers can accept, decline and resolve an assignment.

**Training use only.** Use fictional contact details. SafeStep has no staffed dispatch centre or connection to emergency services. It does not send public alerts. For a real emergency in India, call 112 directly. See [India's ERSS](https://www.mha.gov.in/scheme/dial-112-emergency-response-support-system-erss) and [NDMA Sachet](https://sachet.ndma.gov.in/).

## New controls

Close the previous server before starting this copy. Reload with Ctrl+F5 once if the older layout is still visible. The new folder starts with a fresh database and PIN. Earlier registrations and private links remain with the older copy.

- **Volunteer** opens registration or lets a verified volunteer paste their private link. A volunteer sees the supplied phone and map actions only after accepting the assignment. Both actions ask for confirmation.
- **Coordinator** opens PIN sign-in for volunteer verification, request assignment and alert review.
- **Watch Agent** shows a countdown. The first check starts about 15 seconds after launch, then the server waits 15 minutes after each run. Choose Run now to start one manually. Live weather needs internet.
- **Offline alarm** plays a local sound or sets a one-time reminder. Try 10 seconds with the network disconnected. Optional device notifications depend on browser permission. In Live mode, opt in to sound for new coordinator-approved High or Severe alerts in the selected city. The timer itself detects no hazards.
- **OFFLINE_ALARM.html** can be opened directly in a browser without installation, even on first use. It has an immediate alarm and timer only. Keep the page open, the sound on and the device awake. Closing or reloading the standalone page cancels the timer. Neither alarm contacts anyone.

## Start on Windows

1. Extract the entire ZIP into a new writable folder. Keep your original project separate.
2. Install Python 3.11 or later with the Windows Python launcher. Python 3.12 is the tested version.
3. Double-click **START_SAFESTEP.bat** in the extracted SafeStep folder. The first start needs internet access to install Python packages. No Node, Gemini key or Antigravity account is needed.
4. Save the randomly generated **coordinator PIN** shown in the terminal on first start. You can find it later in the local .env file under COORDINATOR_PIN. Keep the terminal open.
5. The browser opens Mumbai in **Demo**. Select **Live** to fetch weather. If the browser does not open, click a link below. Press Ctrl+C in the terminal to stop.

| Screen | Local URL |
| --- | --- |
| Rain demo | [Mumbai demo](http://127.0.0.1:8001/?mode=simulated&location=mumbai) |
| Weather | [Citizen](http://127.0.0.1:8001/) |
| Coordinator | [Sign in using your PIN](http://127.0.0.1:8001/coordinator) |
| Volunteer | [Registration](http://127.0.0.1:8001/volunteer) |
| API | [Docs](http://127.0.0.1:8001/docs) · [Health](http://127.0.0.1:8001/health) |

## Manual start in PowerShell

Open the extracted folder containing launch.py and requirements.txt. Type powershell in File Explorer's address bar and press Enter. Run each line in that window.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe launch.py
```

If the py launcher is unavailable, use python instead of py -3 on the first line. These commands need no activation script. On Linux or macOS use python3 -m venv .venv followed by .venv/bin/python -m pip install -r requirements.txt and .venv/bin/python launch.py.

## Five-minute presentation

1. Start on Mumbai in Demo. Show the rain and bridge, then select **Why this risk level**. Explain that precipitation is a forecast and the risk is a rule-based estimate. Switch your role between Resident and Commuter, then try Hindi and Marathi. The risk should stay the same.
2. In another tab, open Coordinator and enter the saved PIN. Select **Alert review**. Inspect Mumbai's English, Hindi and Marathi content and the role cards. Approve the sample. Refresh the citizen view. The review label should change.
3. From Citizen, mark yourself safe. Submit a waterlogging report. Under Coordinator → Community, verify it. Refresh Citizen to see it. Reports submitted in Demo are excluded from live risk calculations.
4. Open Volunteer. Register a fictional person in Mumbai using 0000000000, select Water and check the consent box. In Coordinator → Volunteers → Pending, verify that profile. Open its private link under Available. Keep the task tab open.
5. On Citizen, choose **I need help → Water**. Optionally add a fictional landmark. Go to Coordinator → Help requests and select the newly registered volunteer. Choose **Confirm assignment**. Avoid the static demo roster for this step. Only a registered volunteer has a private task page.
6. Accept the task in the private tab. The sample details appear after acceptance. Mark it resolved. Refresh Citizen or wait up to 15 seconds for the status. All requests stay in the local database.
7. For another scenario, use Coordinator → Simulation, choose a city and scenario, run it and select **Open simulation**. For an example resource, add a fictional listing under Coordinator → Resources, then open Resources on the same city's Demo screen.
8. Show Settings → **Play test chime**. Use the pause button or reduced motion for a static scene. After loading a plan, try your browser's offline mode and reload. An offline request stays unsent until the app retries successfully.

## Weather presets

| City | Starting demo |
| --- | --- |
| Mumbai | Rain and flash flood potential |
| Delhi | Fog and elevated PM2.5 |
| Dhule | Dry season and water scarcity indicator |
| Pune | Sunny |
| Nashik | Clear night |
| Nagpur | Heatwave |
| Jalgaon | Thunderstorm |
| Chhatrapati Sambhajinagar | Cloudy |

Strong wind is available in the simulation menu. Opening the app does not reset active reviews. Run a new simulation for a fresh alert. Demo plans expire after one hour. The launcher fills missing and expired sample slots on the next start.

## If something goes wrong

- **Port in use** — Close the older server you started or run `.\.venv\Scripts\python.exe launch.py --port 8011`. Use the displayed links. Do not terminate an unfamiliar process.
- **Wrong PIN** — Check the .env file in the same extracted directory as launch.py. A system environment variable takes precedence. Restart after changes. After eight incorrect guesses, wait one minute.
- **Missing .venv** — Start from the folder containing launch.py. Run the manual commands in order. If an institution manages your device and blocks installation, ask the administrator for an approved Python environment.
- **No weather** — Choose Live and refresh. Both forecast and air quality services must return complete values. A cached plan may be shown with its age. Choose Demo for an internet-independent presentation after installation.
- **Missing simulation** — Run another one under Coordinator → Simulation. An expired, rejected or cancelled plan is inactive. Its absence is not an all-clear.
- **Volunteer tab is empty** — Use the private link from the registered volunteer row. Reopen it after a page reload. The volunteer has three minutes to accept a practice task before it returns to the queue.
- **Mobile coordinator navigation** — Swipe the top navigation sideways for additional sections.

## Developer notes

See [HANDOFF.md](HANDOFF.md) for data and safety boundaries, [VERIFICATION.md](VERIFICATION.md) for checks and [SECURITY.md](SECURITY.md) for local privacy. Keep .env, .venv and the SQLite database out of shared archives.

## Cloud deployment (Vercel / Render)

- **Vercel:** Both root [main.py](main.py) and `[tool.vercel] entrypoint = "backend.main:app"` in [pyproject.toml](pyproject.toml) expose the FastAPI app. Set **`COORDINATOR_PIN`** and **`CRON_SECRET`** in Vercel Environment Variables. Note two Vercel Hobby limitations:
  1. The default serverless filesystem is read-only, so SafeStep uses `/tmp/safestep.db` (**ephemeral**, reported honestly as `database_persistence: "ephemeral-tmp"` on `/health`). For persistent production data, provision a managed PostgreSQL database (Neon/Supabase), apply [docs/postgres_schema.sql](docs/postgres_schema.sql), and set `DATABASE_URL`.
  2. Vercel Hobby limits crons to **once daily**, so [vercel.json](vercel.json) schedules `/api/cron/watch` at `0 6 * * *`. For continuous 15-minute Watch Agent monitoring and persistent SQLite out of the box, deploy with [render.yaml](render.yaml) on Render.
