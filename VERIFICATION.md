# Verification record

The supplied baseline passed 51 tests in isolation. The upgraded suite passed 84 tests in a clean Python 3.12 virtual environment installed from requirements.txt. Tests use temporary SQLite databases and mocked provider responses. Ruff passed and Node parsed all first-party browser scripts.

## Browser checks

Chromium 158 ran the included regression script against a temporary server. It checked three citizen languages, four roles, eight cities, a ninth wind scenario, report and check-in submission, review, volunteer registration and verification, request assignment, acceptance, contact visibility, resolution, an example resource, offline reload, queue retry and cancellation. Offline immediate and delayed alarms were checked via Web Audio. Notification permission and display were simulated. Actual OS delivery remains unverified. An automatic run was exercised separately with mocked weather. Desktop and 375-pixel layouts were inspected separately.

One live Mumbai request returned forecast, modelled air quality and a complete seasonal comparison. That check confirms data flow for that request only. No independent accuracy study was performed. Gemini responses were exercised with test doubles. No paid API call or real emergency communication was made.

The test host ran Linux. The Python launcher ran locally. Windows batch and PowerShell files were reviewed only. Physical phones, hardware-specific speech and sound, real GPS, map tile delivery, long-running uptime and production deployment remain unverified.

## Repeat the checks from the extracted directory

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pip install ruff playwright
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts\browser_smoke.py
```

The last two commands require a browser download on first setup. Set CHROMIUM_PATH to use an existing compatible Chromium binary. The browser script uses an isolated database and disables the background watcher and Gemini.
