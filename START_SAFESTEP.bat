@echo off
setlocal
cd /d "%~dp0"
title SafeStep - Local training server
if exist ".venv\Scripts\python.exe" goto check
echo Creating the local Python environment...
py -3 -m venv .venv
if errorlevel 1 python -m venv .venv
if errorlevel 1 goto failed
:check
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys,fastapi,uvicorn,httpx,dotenv,google.genai,pytest; assert sys.version_info[:2] >= (3,11)" >nul 2>&1
if not errorlevel 1 goto start
echo Installing dependencies. First run needs internet access...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
:start
"%PY%" launch.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo SafeStep could not start. Check that Python 3.11 or newer is installed.
echo See README.md for manual setup and port troubleshooting.
pause
exit /b 1
