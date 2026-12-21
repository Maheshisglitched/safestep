# SafeStep 2.1 engineering handoff

This version builds on the submitted FastAPI, SQLite and plain JavaScript application. Keep the server bound to loopback. The three interfaces share a single local SQLite database. Use the launcher documented in README.md.

## File map

| Component | Files |
| --- | --- |
| Startup and settings | launch.py, START_SAFESTEP.bat, .env.example, backend/config.py |
| API, PIN checks, approvals and assignments | backend/main.py, backend/schemas.py |
| Database creation and upgrades | backend/db.py |
| Weather clients and nine simulation presets | backend/pipeline/sense.py |
| Risk rules, action selection, Gemini fallback | backend/pipeline/risk.py, planner.py, communicator.py |
| Local monitoring and volunteers | backend/pipeline/watch_agent.py, volunteers.py |
| Coordinates, trilingual actions and example roster | data/locations.json, playbook.json, volunteers.json |
| Citizen | frontend/index.html, css/home.css, js/citizen.js, js/labels.js, js/sky.js, js/alerts.js, sw.js |
| Operations | frontend/coordinator.html, volunteer.html, css/operations.css, js/operations.js, js/coordinator.js, js/volunteer.js |

## Data and decision workflow

1. The selected city maps to one coordinate in data/locations.json. The citizen client explicitly requests mode=live or mode=simulated. The server stores separate plans. The coordinator map shows the most recent active plan at each city, with simulations marked. Use Alert review to see both streams.
2. [Open-Meteo Forecast](https://open-meteo.com/en/docs) supplies modelled current conditions and hourly precipitation. The sky uses the weather code, day flag, wind and temperature. Animation is illustrative. It cannot confirm flooding on any road. The first six and 24 precipitation intervals following the start of the local hour feed the rules.
3. [Open-Meteo Air Quality](https://open-meteo.com/en/docs/air-quality-api) supplies modelled PM2.5 from CAMS. SafeStep averages the latest 24 hourly values through the current local hour in µg/m³. This is a concentration, not the Indian AQI. Missing required samples invalidate the fetch. The last sufficiently fresh live snapshot can supply a labelled fallback.
4. [Open-Meteo Historical Weather](https://open-meteo.com/en/docs/historical-weather-api) supplies daily precipitation. The optional seasonal indicator compares a complete June through September period with ten previous complete seasons. The year switches on 8 October. Missing samples omit the comparison. Verified live water reports from the preceding day can affect this indicator. The reports have no independent field validation.
5. The four rules rank flood potential, heat, PM2.5 and water scarcity and select one primary hazard. See risk.py for the thresholds. Wind and thunderstorms can affect the illustration without receiving a separate hazard classification. The thresholds are inherited project heuristics with no measured field accuracy. No street-level forecast or trained flood probability is supplied.
6. The planner selects three existing playbook actions. Gemini is optional. The server validates IDs and format. Template fallback covers missing credentials, provider failure and invalid responses. Unreviewed text is kept separate. Coordinator approval locks role-specific actions. High and Severe plans require review. Lower levels use automatic estimates. An in-app approval has no government authority.
7. Plans expire 60 minutes after the observation. Coordinator rejection and withdrawal hide that version. A new observation can produce a new version. The Watch Agent checks all cities every 900 seconds by default. Change WATCH_INTERVAL_SECONDS or set WATCH_AGENT_ENABLED=false. The first automatic check starts after 15 seconds or sooner for shorter configured intervals. GET /api/watch/status exposes aggregate progress. Manual runs reset the interval. Overlapping runs are refused. Manual checks use Coordinator → Watch agent.

## Interface and API notes

- The API documentation at /docs lists request schemas and paths. Coordinator requests use X-Coordinator-Pin. Volunteer links transfer a revocable bearer token via a URL fragment. The volunteer page clears it from the visible URL and sends X-Volunteer-Token on task API calls.
- The browser checks for plan and report changes every 30 seconds. The optional local alarm or device notification applies to newly encountered, approved live High or Severe plans. Browsers can suppress audio. There is no closed-tab push, automatic SMS, call, or public broadcast. The Live help dialog includes a user-initiated phone link. Demo disables that link and GPS.
- Community check-ins and practice requests are separate actions. Pressing Need help on a check-in opens the category dialog. Selecting a category submits a request. The request queue is local training data in both weather modes. Escalation flags require a coordinator's attention. They do not contact a dispatcher.
- The service worker caches the citizen shell. Saved plans are separated by city, language, role and mode. An offline page cannot learn about a cancellation while disconnected. Unsent categories, reports and check-ins retry every 15 seconds while the page is open, including after connectivity returns. Items older than 30 minutes are discarded on retry. Optional contact and GPS fields require a successful online follow-up.
- The citizen UI supports English, Hindi and Marathi. Technical reasons, some status details, city names and operational screens retain English. Speech synthesis depends on device language support. Local maps and the city list work without tile downloads. Street tiles and embedded maps need internet.
- The practice directory is empty by default. Coordinator-created examples disappear after an hour or on withdrawal. Official links are provided separately. No official alert ingestion, confirmed shelter capacities or route safety validation is included.

## Configuration and attribution

The sample launcher starts in Demo and opens a browser. Use --no-browser for terminal-only startup or --no-samples to skip sample generation and start on Live. Launching directly with Uvicorn requires separately configuring COORDINATOR_PIN. Prefer one server process to avoid duplicate monitoring. Never share credential values.

## Recent stability & performance fixes (SafeStep 2.1 polish)

- **Parallel Open-Meteo fetching (`backend/pipeline/sense.py`)**: Forecast, Air Quality, and optional Historical Archive requests now run concurrently via a bounded `ThreadPoolExecutor`, with a short archive timeout so slow/failing archive queries never stall current weather.
- **Per-location refresh deduplication (`backend/main.py`)**: Simultaneous live refreshes for the same city serialize behind a per-city lock instead of stampeding Open-Meteo.
- **Cache consistency (`frontend/sw.js`, `backend/main.py`)**: Bumped service worker cache to `safestep-shell-v10`, switched static shell assets from cache-first to network-first with cache fallback (preserving offline mode while preventing stale HTML/CSS/JS skew), and added `Cache-Control: no-cache` on `/` and `/static/*`.
- **Responsive UI & loading resilience (`frontend/js/citizen.js`, `frontend/css/home.css`)**: Reduced GET timeouts from 45s to 15s, deduplicated in-flight `loadPlan()` requests, kept valid temperature/weather visible during same-city refreshes, added an inline Retry button on offline/error banners, reinforced horizontal desktop flex layout for `header nav` and `.deskbar`, and kept `.weather` transparent directly over the animated sky canvas.
- **Coordinator & ops timeouts (`backend/main.py`, `frontend/js/operations.js`, `frontend/js/coordinator.js`)**: Trimmed accidental whitespace around `X-Coordinator-Pin` before constant-time `secrets.compare_digest` (no weakening of auth, fail-closed 503, or 8-attempt/60s rate limiting), added a 15s timeout to `jsonRequest`, and surfaced distinct error messages for 401/429/503 responses.
- **Regression tests (`tests/test_regressions_21.py`, `tests/test_phase4_offline.py`)**: Added tests for `Cache-Control: no-cache`, network-first service worker strategy, whitespace-trimmed coordinator PIN auth, archive timeout resilience, and the All-India regions endpoint.
- **All-India interactive map & district explorer (`data/india_regions.json`, `backend/main.py`, `frontend/js/india_map.js`)**: Added all 28 States + 8 UTs (36 total) and 725 districts with `GET /api/india/regions` and read-only live Open-Meteo district lookup `GET /api/india/weather` (cached 10 min in memory, never altering the 8 monitored cities or Watch Agent). Updated the Citizen **Map** dialog to render an interactive local Leaflet map of India using Esri World Street Map tiles (avoiding OSM `no-referrer` 403 blocks), added all 725 districts to the Home tab `#locationSelect` dropdown, added NDRF emergency options, upgraded the offline siren to a loud military-base klaxon synthesizer, added an offline 12-disaster safety guide (`frontend/js/disasters.js`), and added a **Location-based emergency broadcast system** (`emergency_broadcasts` table, `/api/coordinator/broadcast`, `/api/citizen/broadcasts`, `/api/coordinator/broadcasts/{id}/cancel`) with 5-second citizen polling; bumped service worker cache to `safestep-shell-v15`.
- **Automated nearby volunteer allocation (`backend/pipeline/volunteers.py`, `backend/main.py`, `frontend/coordinator.html`, `frontend/js/coordinator.js`)**: Added Haversine proximity + skill matching (`find_best_nearby_volunteer`, strict skill check for medical/rescue, verified real volunteers prioritized, 150 km nearby-city fallback), one-click `POST /api/coordinator/help-requests/auto-assign`, and coordinator toggle `GET/POST /api/coordinator/auto-assign/{status,toggle}` (default OFF) to automatically assign incoming help requests with a 3-minute acceptance window and full audit trail.

To enable the optional Gemini integration set GEMINI_API_KEY in the local .env file and select a GEMINI_MODEL available for your account. The template suggests gemini-3.1-flash-lite. Check the [Google model catalogue](https://ai.google.dev/gemini-api/docs/models) for eligibility. Restart. Use Coordinator → Simulation to inspect the planner label or fallback reason. Initial seeded examples use templates. Review generated text and the supplied playbook before using either outside training.

Manrope, Lucide icons and Leaflet ship locally with licence texts in frontend/vendor. Maps use © OpenStreetMap contributors. Weather and air quality data are attributed to Open-Meteo and CAMS. Review provider terms before redistributing data or operating a public service.
